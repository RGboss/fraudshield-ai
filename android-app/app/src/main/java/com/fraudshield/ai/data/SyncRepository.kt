package com.fraudshield.ai.data

import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.remote.DeleteResponse
import com.fraudshield.ai.data.remote.FraudShieldApi
import com.fraudshield.ai.data.remote.SyncRequest
import com.fraudshield.ai.data.remote.SyncTransactionDto
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.time.LocalDate

class SyncRepository(
    private val db: FraudShieldDatabase,
    private val api: FraudShieldApi,
) {
    data class SyncSummary(
        val received: Int,
        val inserted: Int,
        val duplicates: Int,
    )

    data class UploadSummary(
        val filename: String?,
        val fileType: String?,
        val transactionCount: Int,
    )

    data class DeleteSummary(
        val transactionsDeleted: Int,
        val uploadsDeleted: Int,
        val reportsDeleted: Int,
    )

    suspend fun syncTransactions(userId: String): Result<SyncSummary> = runCatching {
        val today = LocalDate.now().toString()
        val payload = SyncRequest(
            userId = userId,
            transactions = db.transactionDao().getAll().map { entity ->
                SyncTransactionDto(
                    id = entity.id,
                    idempotencyKey = entity.idempotencyKey,
                    date = today,
                    description = "Android ${entity.lifecycle.lowercase()} transaction ${entity.status}",
                    reference = entity.transactionId,
                    amountPaise = entity.amountPaise,
                    direction = "debit",
                )
            },
        )
        val response = api.syncTransactions(payload)
        if (!response.isSuccessful) {
            error("Sync failed (HTTP ${response.code()}): ${_errorBody(response.errorBody()?.string())}")
        }
        val body = response.body() ?: error("Empty sync response")
        SyncSummary(
            received = body.received,
            inserted = body.inserted,
            duplicates = body.duplicates,
        )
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
        if (!lower.endsWith(".csv") && !lower.endsWith(".pdf")) {
            error("Only CSV and PDF statements are supported")
        }
        val mediaType = (mimeType.takeIf { it.isNotBlank() } ?: if (lower.endsWith(".pdf")) {
            "application/pdf"
        } else {
            "text/csv"
        }).toMediaTypeOrNull()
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
        UploadSummary(
            filename = body.filename ?: fileName,
            fileType = body.fileType,
            transactionCount = body.transactionCount,
        )
    }

    suspend fun deleteCloudData(userId: String): Result<DeleteSummary> = runCatching {
        val response = api.deleteUserData(userId)
        if (!response.isSuccessful) {
            error("Delete failed (HTTP ${response.code()}): ${_errorBody(response.errorBody()?.string())}")
        }
        val body: DeleteResponse = response.body() ?: error("Empty delete response")
        DeleteSummary(
            transactionsDeleted = body.transactionsDeleted,
            uploadsDeleted = body.uploadsDeleted,
            reportsDeleted = body.reportsDeleted,
        )
    }

    private fun _errorBody(raw: String?): String =
        raw?.take(200)?.replace('\n', ' ')?.trim().orEmpty().ifBlank { "request rejected" }
}
