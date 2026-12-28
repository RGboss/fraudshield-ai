package com.fraudshield.ai.ui

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.fraudshield.ai.data.SyncRepository
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.remote.BackendClient
import com.fraudshield.ai.data.settings.SyncPreferences
import com.fraudshield.ai.data.settings.SyncSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun SyncScreen() {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    val preferences = remember(context) { SyncPreferences(context) }
    val repository = remember(context) {
        SyncRepository(
            db = FraudShieldDatabase.getInstance(context),
            api = BackendClient().api,
        )
    }
    val settings by preferences.settings.collectAsState(initial = SyncSettings())
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Local backend: http://127.0.0.1:8005") }
    var pdfPassword by remember { mutableStateOf("") }

    fun runTask(task: suspend () -> String) {
        if (busy) return
        busy = true
        scope.launch {
            message = try {
                task()
            } catch (error: Exception) {
                "Error: ${error.message ?: "unknown error"}"
            } finally {
                busy = false
            }
        }
    }

    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri == null) return@rememberLauncherForActivityResult
        runTask {
            val current = preferences.getSettings()
            if (!current.cloudSyncEnabled) {
                return@runTask "Enable the explicit sync opt-in before uploading."
            }
            val (name, mime, bytes) = withContext(Dispatchers.IO) {
                readDocument(context, uri)
            }
            val result = repository.uploadStatement(
                userId = current.userId,
                fileName = name,
                mimeType = mime,
                bytes = bytes,
                password = pdfPassword.ifBlank { null },
            ).getOrThrow()
            pdfPassword = ""
            val label = result.filename ?: name
            val type = result.fileType?.uppercase() ?: "STATEMENT"
            "Uploaded $label ($type): ${result.transactionCount} transactions parsed"
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("FraudShield AI", style = MaterialTheme.typography.headlineMedium)
        Text(
            "Local-only integration with the FastAPI backend on port 8005.",
            style = MaterialTheme.typography.bodyMedium,
        )

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Enable sync (explicit opt-in)")
                Text(
                    "Off by default. Nothing leaves the device until enabled.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Switch(
                checked = settings.cloudSyncEnabled,
                enabled = !busy,
                onCheckedChange = { enabled ->
                    scope.launch {
                        preferences.setCloudSyncEnabled(enabled)
                        message = if (enabled) {
                            "Sync opt-in enabled for user ${settings.userId}"
                        } else {
                            "Sync opt-in disabled"
                        }
                    }
                },
            )
        }

        Text(
            "Sync scope: ${settings.userId}",
            style = MaterialTheme.typography.bodySmall,
        )

        OutlinedTextField(
            value = pdfPassword,
            onValueChange = { pdfPassword = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("PDF password (optional)") },
            singleLine = true,
            enabled = !busy,
        )

        Button(
            onClick = {
                runTask {
                    val current = preferences.getSettings()
                    if (!current.cloudSyncEnabled) {
                        return@runTask "Enable the explicit sync opt-in first."
                    }
                    val result = repository.syncTransactions(current.userId).getOrThrow()
                    "Synced ${result.received} transactions: " +
                        "${result.inserted} inserted, ${result.duplicates} already synced"
                }
            },
            modifier = Modifier.fillMaxWidth(),
            enabled = settings.cloudSyncEnabled && !busy,
        ) {
            Text("Sync Now")
        }

        Button(
            onClick = { filePicker.launch(arrayOf("*/*")) },
            modifier = Modifier.fillMaxWidth(),
            enabled = settings.cloudSyncEnabled && !busy,
        ) {
            Text("Upload CSV/PDF Statement")
        }

        Button(
            onClick = {
                runTask {
                    val current = preferences.getSettings()
                    val result = repository.deleteCloudData(current.userId).getOrThrow()
                    "Cloud data deleted for ${current.userId}: " +
                        "${result.transactionsDeleted} transactions, " +
                        "${result.uploadsDeleted} uploads"
                }
            },
            modifier = Modifier.fillMaxWidth(),
            enabled = !busy,
        ) {
            Text("Delete Cloud Data")
        }

        if (busy) {
            Spacer(modifier = Modifier.height(4.dp))
            CircularProgressIndicator()
        }

        Text(message, style = MaterialTheme.typography.bodyMedium)
    }
}

private fun readDocument(
    context: Context,
    uri: Uri,
): Triple<String, String, ByteArray> {
    var name = "statement"
    context.contentResolver.query(
        uri,
        arrayOf(OpenableColumns.DISPLAY_NAME),
        null,
        null,
        null,
    )?.use { cursor ->
        if (cursor.moveToFirst()) {
            val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (index >= 0) {
                cursor.getString(index)?.takeIf { it.isNotBlank() }?.let { name = it }
            }
        }
    }
    val mime = context.contentResolver.getType(uri) ?: when {
        name.endsWith(".pdf", ignoreCase = true) -> "application/pdf"
        name.endsWith(".csv", ignoreCase = true) -> "text/csv"
        else -> "application/octet-stream"
    }
    val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
        ?: error("Unable to read selected file")
    return Triple(name, mime, bytes)
}
