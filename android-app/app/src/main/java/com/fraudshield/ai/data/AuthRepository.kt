package com.fraudshield.ai.data

import com.fraudshield.ai.data.remote.AuthCredentialsRequest
import com.fraudshield.ai.data.remote.AuthResponse
import com.fraudshield.ai.data.remote.FraudShieldApi
import com.fraudshield.ai.data.settings.SyncPreferences
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import retrofit2.Response

class AuthRepository(
    private val api: FraudShieldApi,
    private val preferences: SyncPreferences,
) {
    data class Account(
        val userId: String,
        val email: String,
    )

    suspend fun signIn(email: String, password: String): Result<Account> =
        authenticate(email) {
            api.login(AuthCredentialsRequest(email = email.trim(), password = password))
        }

    suspend fun createAccount(email: String, password: String): Result<Account> =
        authenticate(email) {
            api.register(AuthCredentialsRequest(email = email.trim(), password = password))
        }

    suspend fun signOut(): Result<Unit> = runCatching {
        runCatching { api.logout() }
        preferences.clearSession()
    }

    private suspend fun authenticate(
        fallbackEmail: String,
        request: suspend () -> Response<AuthResponse>,
    ): Result<Account> = runCatching {
        val response = request()
        if (!response.isSuccessful) {
            error(errorMessage(response))
        }
        val body = response.body() ?: error("Empty authentication response")
        val user = body.user
        val userId = user?.userId?.takeIf { it.isNotBlank() }
            ?: body.userId.takeIf { it.isNotBlank() }
            ?: body.id.takeIf { it.isNotBlank() }
            ?: error("Server did not return a user id")
        val email = user?.email?.takeIf { it.isNotBlank() }
            ?: body.email.takeIf { it.isNotBlank() }
            ?: fallbackEmail.trim()
        preferences.saveSignedInAccount(userId = userId, email = email)
        preferences.setCloudSyncEnabled(true)
        Account(userId = userId, email = email)
    }

    private fun errorMessage(response: Response<*>): String {
        val raw = response.errorBody()?.string()
        val parsed = raw?.let { body ->
            runCatching {
                val element = JsonParser.parseString(body)
                extractErrorMessage(element)
            }.getOrNull()
        }
        return parsed?.takeIf { it.isNotBlank() }
            ?: "Authentication failed (HTTP ${response.code()})"
    }

    private fun extractErrorMessage(element: JsonElement): String? {
        if (element.isJsonNull) return null
        if (element.isJsonPrimitive) return element.asString
        if (element.isJsonArray) {
            val array = element as JsonArray
            return array.mapNotNull { extractErrorMessage(it) }
                .filter { it.isNotBlank() }
                .joinToString("; ")
                .takeIf { it.isNotBlank() }
        }
        if (!element.isJsonObject) return null
        val root = element as JsonObject
        for (key in listOf("detail", "message", "error", "msg")) {
            val value = root.get(key) ?: continue
            if (value.isJsonObject) {
                val obj = value.asJsonObject
                val nested = obj.get("message")?.takeIf { !it.isJsonNull }?.let {
                    extractErrorMessage(it)
                } ?: obj.get("detail")?.takeIf { !it.isJsonNull }?.let {
                    extractErrorMessage(it)
                } ?: obj.get("error")?.takeIf { !it.isJsonNull }?.let {
                    extractErrorMessage(it)
                }
                if (!nested.isNullOrBlank()) return nested
            }
            val direct = extractErrorMessage(value)
            if (!direct.isNullOrBlank()) return direct
        }
        return null
    }
}
