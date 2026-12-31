package com.fraudshield.ai.data.db

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "sanitized_notifications")
data class SanitizedNotificationEntity(
    @PrimaryKey val id: String,
    val sourcePackage: String,
    val redactedText: String,
    val receivedAt: Long,
)

@Entity(tableName = "transactions")
data class TransactionEntity(
    @PrimaryKey val id: String,
    val sourceRecordId: String,
    val transactionId: String,
    val reconciliationGroupId: String,
    val idempotencyKey: String,
    val amountPaise: Long,
    val status: String,
    val lifecycle: String,
    val anomalyStatus: String,
    val direction: String = "debit",
    val syncStatus: String = SyncStatus.PENDING,
    val merchant: String? = null,
    val category: String? = null,
    val transactionAt: Long = 0L,
) {
    object SyncStatus {
        const val PENDING = "PENDING"
        const val SYNCED = "SYNCED"
        const val FAILED = "FAILED"
    }
}

@Entity(tableName = "reconciliation_groups")
data class ReconciliationGroupEntity(
    @PrimaryKey val id: String,
    val transactionCount: Int,
    val totalPaise: Long,
)