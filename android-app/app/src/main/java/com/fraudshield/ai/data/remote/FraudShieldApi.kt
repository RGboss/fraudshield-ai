package com.fraudshield.ai.data.remote

import okhttp3.MultipartBody
import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Query

interface FraudShieldApi {
    @POST("auth/login")
    suspend fun login(@Body request: AuthCredentialsRequest): Response<AuthResponse>

    @POST("auth/register")
    suspend fun register(@Body request: AuthCredentialsRequest): Response<AuthResponse>

    @POST("auth/logout")
    suspend fun logout(): Response<LogoutResponse>

    @POST("sync/transactions")
    suspend fun syncTransactions(@Body request: SyncRequest): Response<SyncResponse>

    @Multipart
    @POST("statements/upload")
    suspend fun uploadStatement(
        @Part file: MultipartBody.Part,
        @Part("user_id") userId: RequestBody,
        @Part("password") password: RequestBody?,
    ): Response<UploadResponse>

    @GET("transactions")
    suspend fun getTransactions(
        @Query("user_id") userId: String,
    ): Response<TransactionsResponse>

    @DELETE("user/data")
    suspend fun deleteUserData(@Query("user_id") userId: String): Response<DeleteResponse>
}
