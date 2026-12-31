package com.fraudshield.ai.data.remote

import com.fraudshield.ai.data.settings.SessionTokenStore
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.net.URI
import java.util.concurrent.TimeUnit

class BackendClient(
    baseUrl: String = LOCAL_BASE_URL,
    sessionTokenStore: SessionTokenStore? = null,
) {
    init {
        validateBaseUrl(baseUrl)
    }

    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .cookieJar(
            sessionTokenStore?.let { SecureSessionCookieJar(it) } ?: CookieJar.NO_COOKIES,
        )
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

class SecureSessionCookieJar(
    private val tokenStore: SessionTokenStore,
    private val clock: () -> Long = System::currentTimeMillis,
) : CookieJar {
    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        val sessionCookie = cookies.firstOrNull { it.name == SESSION_COOKIE_NAME } ?: return
        val expired = sessionCookie.value.isBlank() || sessionCookie.expiresAt <= clock()
        tokenStore.writeSessionToken(if (expired) null else sessionCookie.value)
    }

    override fun loadForRequest(url: HttpUrl): List<Cookie> {
        val token = tokenStore.readSessionToken()?.takeIf { it.isNotBlank() } ?: return emptyList()
        return runCatching {
            listOf(
                Cookie.Builder()
                    .name(SESSION_COOKIE_NAME)
                    .value(token)
                    .hostOnlyDomain(url.host)
                    .path("/")
                    .build(),
            )
        }.getOrDefault(emptyList())
    }

    companion object {
        const val SESSION_COOKIE_NAME = "fs_session"
    }
}
