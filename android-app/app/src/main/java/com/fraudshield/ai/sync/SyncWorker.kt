package com.fraudshield.ai.sync

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.fraudshield.ai.data.SyncRepository
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.remote.BackendClient
import com.fraudshield.ai.data.settings.SyncPreferences

class SyncWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {
    override suspend fun doWork(): Result {
        val preferences = SyncPreferences(applicationContext)
        val settings = preferences.getSettings()
        if (!settings.isSignedIn || !settings.cloudSyncEnabled) {
            return Result.success(workDataOf(KEY_STATUS to STATUS_SKIPPED))
        }
        val db = FraudShieldDatabase.getInstance(applicationContext)
        val client = BackendClient(sessionTokenStore = preferences)
        val repository = SyncRepository(db = db, api = client.api)
        return repository.syncTransactions(settings.userId).fold(
            onSuccess = { summary ->
                Result.success(
                    workDataOf(
                        KEY_STATUS to STATUS_SYNCED,
                        KEY_SYNCED to summary.received,
                        KEY_FETCHED to summary.fetched,
                    ),
                )
            },
            onFailure = { error ->
                val message = error.message.orEmpty()
                val permanentClientError = Regex("HTTP 4\\d\\d").containsMatchIn(message)
                if (permanentClientError || runAttemptCount >= MAX_ATTEMPTS) {
                    Result.failure(workDataOf(KEY_STATUS to STATUS_FAILED, KEY_ERROR to message))
                } else {
                    Result.retry()
                }
            },
        )
    }

    companion object {
        const val KEY_STATUS = "status"
        const val KEY_SYNCED = "synced"
        const val KEY_FETCHED = "fetched"
        const val KEY_ERROR = "error"
        const val STATUS_SYNCED = "synced"
        const val STATUS_SKIPPED = "skipped"
        const val STATUS_FAILED = "failed"
        private const val MAX_ATTEMPTS = 3
    }
}
