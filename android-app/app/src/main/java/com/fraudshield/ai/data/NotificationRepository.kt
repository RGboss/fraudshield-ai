package com.fraudshield.ai.data

import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.db.SanitizedNotificationEntity
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.domain.anomaly.AnomalyDetector
import com.fraudshield.ai.domain.extractor.TransactionExtractor
import com.fraudshield.ai.domain.redaction.PrivacyRedactionEngine

class NotificationRepository(
    private val db: FraudShieldDatabase,
    private val onLocalTransactionIngested: (() -> Unit)? = null,
) {
    data class IngestResult(
        val notification: SanitizedNotificationEntity,
        val transaction: TransactionEntity?,
    )

    suspend fun ingestNotification(
        id: String,
        sourcePackage: String,
        rawText: String,
        receivedAt: Long,
    ): IngestResult {
        val notification = SanitizedNotificationEntity(
            id = id,
            sourcePackage = sourcePackage,
            redactedText = PrivacyRedactionEngine.redact(rawText),
            receivedAt = receivedAt,
        )
        db.sanitizedNotificationDao().insert(notification)

        val extracted = TransactionExtractor.extract(rawText, id)
        val transaction = extracted?.let {
            val direction = if (it.lifecycle == "REFUNDED" || it.lifecycle == "REVERSED") {
                "credit"
            } else {
                "debit"
            }
            val target = AnomalyDetector.Txn(
                amountPaise = it.amountPaise,
                status = it.status,
                merchant = it.merchant,
                timestampMillis = receivedAt,
                category = it.category,
                direction = direction,
                id = it.transactionId,
            )
            val history = db.transactionDao().getAll()
                .filter { existing -> existing.id != it.transactionId }
                .map { existing ->
                    AnomalyDetector.Txn(
                        amountPaise = existing.amountPaise,
                        status = existing.status,
                        merchant = existing.merchant,
                        timestampMillis = existing.transactionAt,
                        category = existing.category,
                        direction = existing.direction,
                        id = existing.id,
                    )
                }
            val alerts = AnomalyDetector.analyze(target, history)
            val anomalyStatus = if (alerts.isEmpty()) "NONE" else alerts.joinToString(",")
            TransactionEntity(
                id = it.transactionId,
                sourceRecordId = it.sourceRecordId,
                transactionId = it.transactionId,
                reconciliationGroupId = it.reconciliationGroupId,
                idempotencyKey = it.idempotencyKey,
                amountPaise = it.amountPaise,
                status = it.status,
                lifecycle = it.lifecycle,
                anomalyStatus = anomalyStatus,
                direction = direction,
                syncStatus = TransactionEntity.SyncStatus.PENDING,
                merchant = it.merchant,
                category = it.category,
                transactionAt = receivedAt,
            )
        }
        if (transaction != null) {
            db.transactionDao().insert(transaction)
            onLocalTransactionIngested?.invoke()
        }
        return IngestResult(notification, transaction)
    }

    suspend fun deleteNotification(id: String): Boolean =
        db.sanitizedNotificationDao().deleteById(id) > 0

    suspend fun deleteTransaction(id: String): Boolean =
        db.transactionDao().deleteById(id) > 0

    suspend fun deleteTransactionsByLifecycle(lifecycle: String): Int =
        db.transactionDao().deleteByLifecycle(lifecycle)

    suspend fun purgeNotificationsBefore(cutoff: Long): Int =
        db.sanitizedNotificationDao().deleteOlderThan(cutoff)

    suspend fun deleteAllUserData(): Int =
        db.transactionDao().deleteAll() +
            db.reconciliationGroupDao().deleteAll() +
            db.sanitizedNotificationDao().deleteAll()
}
