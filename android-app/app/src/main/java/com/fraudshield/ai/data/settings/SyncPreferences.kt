package com.fraudshield.ai.data.settings

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.fraudshield.ai.security.KeystoreAesGcmEncryptionService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking

private val Context.syncDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "sync_preferences",
)

interface SessionTokenStore {
    fun readSessionToken(): String?
    fun writeSessionToken(token: String?)
}

data class SyncSettings(
    val cloudSyncEnabled: Boolean = false,
    val userId: String = SyncPreferences.DEFAULT_USER_ID,
    val signedInEmail: String? = null,
    val isSignedIn: Boolean = false,
)

class SyncPreferences(
    context: Context,
    private val encryptionService: KeystoreAesGcmEncryptionService =
        KeystoreAesGcmEncryptionService(),
) : SessionTokenStore {
    private val appContext = context.applicationContext

    val settings: Flow<SyncSettings> = appContext.syncDataStore.data.map { prefs ->
        SyncSettings(
            cloudSyncEnabled = prefs[CLOUD_SYNC_ENABLED] ?: false,
            userId = prefs[USER_ID]?.takeIf { it.isNotBlank() } ?: DEFAULT_USER_ID,
            signedInEmail = prefs[SIGNED_IN_EMAIL]?.takeIf { it.isNotBlank() },
            isSignedIn = prefs[SESSION_TOKEN]?.isNotBlank() == true,
        )
    }

    suspend fun getSettings(): SyncSettings = settings.first()

    suspend fun setCloudSyncEnabled(enabled: Boolean) {
        appContext.syncDataStore.edit { prefs ->
            prefs[CLOUD_SYNC_ENABLED] = enabled
        }
    }

    suspend fun saveSignedInAccount(userId: String, email: String) {
        appContext.syncDataStore.edit { prefs ->
            prefs[USER_ID] = userId
            prefs[SIGNED_IN_EMAIL] = email
        }
    }

    suspend fun clearSession() {
        appContext.syncDataStore.edit { prefs ->
            prefs.remove(SESSION_TOKEN)
            prefs.remove(SIGNED_IN_EMAIL)
            prefs.remove(USER_ID)
        }
    }

    override fun readSessionToken(): String? {
        val encrypted = runBlocking(Dispatchers.IO) {
            appContext.syncDataStore.data.first()[SESSION_TOKEN]
        } ?: return null
        return runCatching { encryptionService.decrypt(encrypted) }.getOrNull()
    }

    override fun writeSessionToken(token: String?) {
        runBlocking(Dispatchers.IO) {
            appContext.syncDataStore.edit { prefs ->
                if (token.isNullOrBlank()) {
                    prefs.remove(SESSION_TOKEN)
                } else {
                    val encrypted = runCatching { encryptionService.encrypt(token) }.getOrNull()
                    if (encrypted != null) {
                        prefs[SESSION_TOKEN] = encrypted
                    }
                }
            }
        }
    }

    companion object {
        const val DEFAULT_USER_ID = "android-local-user"
        private val CLOUD_SYNC_ENABLED = booleanPreferencesKey("cloudSyncEnabled")
        private val USER_ID = stringPreferencesKey("userId")
        private val SIGNED_IN_EMAIL = stringPreferencesKey("signedInEmail")
        private val SESSION_TOKEN = stringPreferencesKey("sessionToken")
    }
}
