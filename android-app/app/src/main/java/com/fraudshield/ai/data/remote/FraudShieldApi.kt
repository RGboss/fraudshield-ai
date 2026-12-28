package com.fraudshield.ai.data.remote

import okhttp3.MultipartBody
import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Query

interface FraudShieldApi {
    @POST("sync/transactions")
    suspend fun syncTransactions(@Body request: SyncRequest): Response<SyncResponse>

    @Multipart
    @POST("statements/upload")
    suspend fun uploadStatement(
        @Part file: MultipartBody.Part,
        @Part("user_id") userId: RequestBody,
        @Part("password") password: RequestBody?,
    ): Response<UploadResponse>

    @DELETE("user/data")
    suspend fun deleteUserData(@Query("user_id") userId: String): Response<DeleteResponse>
}
