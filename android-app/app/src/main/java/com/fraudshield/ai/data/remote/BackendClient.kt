package com.fraudshield.ai.data.remote

import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.net.URI
import java.util.concurrent.TimeUnit

class BackendClient(
    baseUrl: String = LOCAL_BASE_URL,
    tokenProvider: () -> String? = { null },
) {
    init {
        validateBaseUrl(baseUrl)
    }

    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .addInterceptor { chain ->
            val token = tokenProvider()?.trim().orEmpty()
            val request = if (token.isNotEmpty()) {
                chain.request().newBuilder()
                    .header("Authorization", "Bearer $token")
                    .build()
            } else {
                chain.request()
            }
            chain.proceed(request)
        }
        .build()

    val api: FraudShieldApi = Retrofit.Builder()
        .baseUrl(baseUrl)
        .client(httpClient)
        .addConverterFactory(GsonConverterFactory.create())
        .build()
        .create(FraudShieldApi::class.java)

    companion object {
        const val LOCAL_BASE_URL = "http://127.0.0.1:8005/"
        private val LOCAL_HOSTS = setOf("127.0.0.1", "localhost", "::1", "[::1]")

        fun isLocalHost(host: String?): Boolean =
            host?.trim()?.lowercase() in LOCAL_HOSTS

        fun validateBaseUrl(baseUrl: String) {
            val uri = try {
                URI(baseUrl)
            } catch (error: Exception) {
                throw IllegalArgumentException("Invalid backend URL: $baseUrl", error)
            }
            val scheme = uri.scheme?.lowercase()
            val host = uri.host
            require(!host.isNullOrBlank()) {
                "Backend URL must include a host: $baseUrl"
            }
            if (scheme == "https") return
            require(scheme == "http" && isLocalHost(host)) {
                "HTTPS is required for non-local backend URLs: $baseUrl"
            }
        }
    }
}
