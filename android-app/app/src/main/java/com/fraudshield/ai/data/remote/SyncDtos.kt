package com.fraudshield.ai.data.remote

import com.google.gson.annotations.SerializedName

data class SyncRequest(
    @SerializedName("user_id") val userId: String,
    val transactions: List<SyncTransactionDto>,
)

data class SyncTransactionDto(
    val id: String,
    @SerializedName("idempotency_key") val idempotencyKey: String,
    val date: String,
    val description: String,
    val reference: String,
    @SerializedName("amount_paise") val amountPaise: Long,
    val direction: String,
)

data class SyncResponse(
    val status: String? = null,
    @SerializedName("user_id") val userId: String? = null,
    val received: Int = 0,
    val inserted: Int = 0,
    val duplicates: Int = 0,
)

data class UploadResponse(
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("upload_id") val uploadId: String? = null,
    val filename: String? = null,
    @SerializedName("file_type") val fileType: String? = null,
    @SerializedName("transaction_count") val transactionCount: Int = 0,
)

data class DeleteResponse(
    val status: String? = null,
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("transactions_deleted") val transactionsDeleted: Int = 0,
    @SerializedName("uploads_deleted") val uploadsDeleted: Int = 0,
    @SerializedName("reports_deleted") val reportsDeleted: Int = 0,
)
