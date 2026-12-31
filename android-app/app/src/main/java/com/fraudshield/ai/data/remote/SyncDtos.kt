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


data class TransactionsResponse(
    @SerializedName("user_id") val userId: String? = null,
    val count: Int = 0,
    val transactions: List<BackendTransactionDto> = emptyList(),
)

data class AuthCredentialsRequest(
    val email: String,
    val password: String,
)

data class AuthUserDto(
    val id: String = "",
    @SerializedName("user_id") val userId: String = "",
    val email: String = "",
)

data class AuthResponse(
    val id: String = "",
    @SerializedName("user_id") val userId: String = "",
    val email: String = "",
    val user: AuthUserDto? = null,
)

data class LogoutResponse(
    val status: String? = null,
)

data class BackendTransactionDto(
    val id: String = "",
    val source: String? = null,
    val date: String? = null,
    val description: String? = null,
    val merchant: String? = null,
    val reference: String? = null,
    @SerializedName("amount_paise") val amountPaise: Long = 0,
    val direction: String? = null,
    @SerializedName("transaction_status") val transactionStatus: String? = null,
    val status: String? = null,
    val lifecycle: String? = null,
    @SerializedName("anomaly_status") val anomalyStatus: String? = null,
    @SerializedName("anomaly_flags") val anomalyFlags: List<String>? = null,
    @SerializedName("source_file_id") val sourceFileId: String? = null,
    @SerializedName("source_filename") val sourceFilename: String? = null,
)
