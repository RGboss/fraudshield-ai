package com.fraudshield.ai.data

import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.data.remote.BackendTransactionDto
import com.fraudshield.ai.data.remote.DeleteResponse
import com.fraudshield.ai.data.remote.FraudShieldApi
import com.fraudshield.ai.data.remote.SyncRequest
import com.fraudshield.ai.data.remote.SyncTransactionDto
import com.fraudshield.ai.domain.extractor.CategoryClassifier
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.time.LocalDate
import kotlin.math.abs

class SyncRepository(
    private val db: FraudShieldDatabase,
    private val api: FraudShieldApi,
) {
    data class SyncSummary(
        val received: Int,
        val inserted: Int,
        val duplicates: Int,
        val fetched: Int = 0,
    )

    data class UploadSummary(
        val filename: String?,
        val fileType: String?,
        val transactionCount: Int,
        val syncedCount: Int = 0,
    )

    data class DeleteSummary(
        val transactionsDeleted: Int,
        val uploadsDeleted: Int,
        val reportsDeleted: Int,
    )

    suspend fun syncTransactions(userId: String): Result<SyncSummary> = runCatching {
        val pending = db.transactionDao().getPendingSync()
        var received = 0
        var inserted = 0
        var duplicates = 0
        if (pending.isNotEmpty()) {
            val today = LocalDate.now().toString()
            val payload = SyncRequest(
                userId = userId,
                transactions = pending.map { entity ->
                    SyncTransactionDto(
                        id = entity.id,
                        idempotencyKey = entity.idempotencyKey,
                        date = today,
                        description = "Android ${entity.lifecycle.lowercase()} transaction ${entity.status}",
                        reference = entity.transactionId,
                        amountPaise = entity.amountPaise,
                        direction = entity.direction,
                    )
                },
            )
            val response = api.syncTransactions(payload)
            if (!response.isSuccessful) {
                db.transactionDao().updateSyncStatus(
                    pending.map { it.id },
                    TransactionEntity.SyncStatus.FAILED,
                )
                error("Sync failed (HTTP ${response.code()}): ${_errorBody(response.errorBody()?.string())}")
            }
            val body = response.body() ?: error("Empty sync response")
            db.transactionDao().updateSyncStatus(
                pending.map { it.id },
                TransactionEntity.SyncStatus.SYNCED,
            )
            received = body.received
            inserted = body.inserted
            duplicates = body.duplicates
        }
        val fetched = refreshTransactions(userId).getOrThrow()
        SyncSummary(
            received = received,
            inserted = inserted,
            duplicates = duplicates,
            fetched = fetched,
        )
    }

    suspend fun refreshTransactions(userId: String): Result<Int> = runCatching {
        val response = api.getTransactions(userId)
        if (!response.isSuccessful) {
            error(
                "Fetch transactions failed (HTTP ${response.code()}): " +
                    _errorBody(response.errorBody()?.string()),
            )
        }
        val body = response.body() ?: error("Empty transactions response")
        val entities = body.transactions.map { it.toEntity() }
        db.transactionDao().deleteSynced()
        if (entities.isNotEmpty()) {
            db.transactionDao().insertAll(entities)
        }
        entities.size
    }

    suspend fun uploadStatement(
        userId: String,
        fileName: String,
        mimeType: String,
        bytes: ByteArray,
        password: String?,
    ): Result<UploadSummary> = runCatching {
        if (bytes.isEmpty()) error("Selected file is empty")
        val lower = fileName.lowercase()
        if (!lower.endsWith(".csv") && !lower.endsWith(".pdf") && !lower.endsWith(".xlsx")) {
            error("Only CSV, XLSX and PDF statements are supported")
        }
        val fallbackMime = when {
            lower.endsWith(".pdf") -> "application/pdf"
            lower.endsWith(".xlsx") -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            else -> "text/csv"
        }
        val mediaType = (
            mimeType.takeIf { it.isNotBlank() && it != "application/octet-stream" }
                ?: fallbackMime
        ).toMediaTypeOrNull()
        val filePart = MultipartBody.Part.createFormData(
            "file",
            fileName,
            bytes.toRequestBody(mediaType),
        )
        val response = api.uploadStatement(
            file = filePart,
            userId = userId.toRequestBody("text/plain".toMediaTypeOrNull()),
            password = password?.takeIf { it.isNotBlank() }
                ?.toRequestBody("text/plain".toMediaTypeOrNull()),
        )
        if (!response.isSuccessful) {
            error("Upload failed (HTTP ${response.code()}): ${_errorBody(response.errorBody()?.string())}")
        }
        val body = response.body() ?: error("Empty upload response")
        val syncedCount = refreshTransactions(userId).getOrThrow()
        UploadSummary(
            filename = body.filename ?: fileName,
            fileType = body.fileType,
            transactionCount = body.transactionCount,
            syncedCount = syncedCount,
        )
    }

    suspend fun deleteCloudData(userId: String): Result<DeleteSummary> = runCatching {
        val response = api.deleteUserData(userId)
        if (!response.isSuccessful) {
            error("Delete failed (HTTP ${response.code()}): ${_errorBody(response.errorBody()?.string())}")
        }
        val body: DeleteResponse = response.body() ?: error("Empty delete response")
        db.transactionDao().deleteSynced()
        DeleteSummary(
            transactionsDeleted = body.transactionsDeleted,
            uploadsDeleted = body.uploadsDeleted,
            reportsDeleted = body.reportsDeleted,
        )
    }

    private fun BackendTransactionDto.toEntity(): TransactionEntity {
        val fallbackId = listOfNotNull(
            source,
            date,
            reference,
            description,
            amountPaise.toString(),
        ).joinToString("_").ifBlank { amountPaise.toString() }
        val entityId = id.takeIf { it.isNotBlank() } ?: fallbackId
        val isCredit = direction.equals("credit", ignoreCase = true) ||
            (direction.isNullOrBlank() && amountPaise > 0)
        val resolvedStatus = transactionStatus
            ?.takeIf { it.isNotBlank() }
            ?.uppercase()
            ?: status?.uppercase()?.takeIf {
                it == "SUCCESS" || it == "FAILED" || it == "PENDING"
            }
            ?: "SUCCESS"
        val resolvedLifecycle = lifecycle
            ?.takeIf { it.isNotBlank() }
            ?.uppercase()
            ?: if (resolvedStatus == "FAILED") "FAILED" else "COMPLETED"
        val anomalyTokens = mutableListOf<String>()
        anomalyStatus
            ?.split(',', ';', '|')
            ?.map { it.trim() }
            ?.filter { it.isNotEmpty() && !it.equals("NONE", ignoreCase = true) }
            ?.forEach { anomalyTokens.add(it) }
        anomalyFlags
            ?.map { it.trim() }
            ?.filter { it.isNotEmpty() && !it.equals("NONE", ignoreCase = true) }
            ?.forEach { anomalyTokens.add(it) }
        val resolvedAnomaly = if (anomalyTokens.isEmpty()) {
            "NONE"
        } else {
            anomalyTokens.distinct().joinToString(",")
        }
        val resolvedDirection = if (isCredit) "credit" else "debit"
        val resolvedMerchant = merchant?.trim()?.takeIf { it.isNotEmpty() }
        val resolvedCategory = CategoryClassifier.classify(
            merchant = resolvedMerchant,
            description = description,
            direction = resolvedDirection,
        )
        val resolvedTimestamp = runCatching {
            date?.takeIf { it.isNotBlank() }?.let {
                LocalDate.parse(it.take(10)).atStartOfDay()
                    .atZone(java.time.ZoneId.systemDefault())
                    .toInstant()
                    .toEpochMilli()
            }
        }.getOrNull() ?: System.currentTimeMillis()
        return TransactionEntity(
            id = entityId,
            sourceRecordId = sourceFileId?.takeIf { it.isNotBlank() } ?: entityId,
            transactionId = reference?.takeIf { it.isNotBlank() } ?: entityId,
            reconciliationGroupId = sourceFileId?.takeIf { it.isNotBlank() } ?: entityId,
            idempotencyKey = entityId,
            amountPaise = abs(amountPaise),
            status = resolvedStatus,
            lifecycle = resolvedLifecycle,
            anomalyStatus = resolvedAnomaly,
            direction = resolvedDirection,
            syncStatus = TransactionEntity.SyncStatus.SYNCED,
            merchant = resolvedMerchant,
            category = resolvedCategory,
            transactionAt = resolvedTimestamp,
        )
    }

    private fun _errorBody(raw: String?): String =
        raw?.take(200)?.replace('\n', ' ')?.trim().orEmpty().ifBlank { "request rejected" }
}
