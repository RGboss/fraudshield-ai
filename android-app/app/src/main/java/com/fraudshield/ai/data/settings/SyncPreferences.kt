package com.fraudshield.ai.data.settings

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.syncDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "sync_preferences",
)

data class SyncSettings(
    val cloudSyncEnabled: Boolean = false,
    val userId: String = SyncPreferences.DEFAULT_USER_ID,
)

class SyncPreferences(context: Context) {
    private val appContext = context.applicationContext

    val settings: Flow<SyncSettings> = appContext.syncDataStore.data.map { prefs ->
        SyncSettings(
            cloudSyncEnabled = prefs[CLOUD_SYNC_ENABLED] ?: false,
            userId = prefs[USER_ID]?.takeIf { it.isNotBlank() } ?: DEFAULT_USER_ID,
        )
    }

    suspend fun getSettings(): SyncSettings = settings.first()

    suspend fun setCloudSyncEnabled(enabled: Boolean) {
        appContext.syncDataStore.edit { prefs ->
            prefs[CLOUD_SYNC_ENABLED] = enabled
        }
    }

    companion object {
        const val DEFAULT_USER_ID = "android-local-user"
        private val CLOUD_SYNC_ENABLED = booleanPreferencesKey("cloudSyncEnabled")
        private val USER_ID = stringPreferencesKey("userId")
    }
}
