package com.fraudshield.ai.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.CloudUpload
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Sync
import androidx.compose.material.icons.rounded.UploadFile
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationManagerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.fraudshield.ai.data.NotificationRepository
import com.fraudshield.ai.data.SyncRepository
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.remote.BackendClient
import com.fraudshield.ai.data.settings.SyncPreferences
import com.fraudshield.ai.data.settings.SyncSettings
import com.fraudshield.ai.ui.theme.CardElevated
import com.fraudshield.ai.ui.theme.CardSurface
import com.fraudshield.ai.ui.theme.Coral
import com.fraudshield.ai.ui.theme.CyberCyan
import com.fraudshield.ai.ui.theme.ElectricIndigo
import com.fraudshield.ai.ui.theme.Emerald
import com.fraudshield.ai.ui.theme.OutlineDark
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextPrimary
import com.fraudshield.ai.ui.theme.TextSecondary
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val TextFieldShape = RoundedCornerShape(16.dp)

@Composable
fun SyncSettingsScreen(modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val appContext = context.applicationContext
    val scope = rememberCoroutineScope()
    val db = remember(appContext) { FraudShieldDatabase.getInstance(appContext) }
    val preferences = remember(appContext) { SyncPreferences(appContext) }
    val repository = remember(db) {
        SyncRepository(
            db = db,
            api = BackendClient().api,
        )
    }
    val notificationRepository = remember(db) { NotificationRepository(db) }
    val settings by preferences.settings.collectAsState(initial = SyncSettings())
    val hasNotificationAccess = rememberNotificationAccess(context)

    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Local backend: http://127.0.0.1:8005") }
    var pdfPassword by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }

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
                readDocument(appContext, uri)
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
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)
            .padding(top = 20.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        ScreenHeader(
            title = "Sync & Settings",
            subtitle = "Local backend on 127.0.0.1:8005",
            trailing = {
                StatusBadge(
                    text = if (settings.cloudSyncEnabled) "Cloud on" else "Local only",
                    color = if (settings.cloudSyncEnabled) Emerald else CyberCyan,
                )
            },
        )

        GlowCard(
            accent = if (hasNotificationAccess) Emerald else CyberCyan,
            contentPadding = PaddingValues(18.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconOrb(
                    icon = if (hasNotificationAccess) {
                        Icons.Rounded.NotificationsActive
                    } else {
                        Icons.Rounded.Notifications
                    },
                    accent = if (hasNotificationAccess) Emerald else CyberCyan,
                    size = 44.dp,
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Notification Access",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = if (hasNotificationAccess) {
                            "Listener connected. Payment signals are redacted and parsed on-device."
                        } else {
                            "Grant listener access so FraudShield can detect payment notifications."
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                    )
                }
            }
            Spacer(modifier = Modifier.height(12.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                StatusBadge(
                    text = if (hasNotificationAccess) "Listener enabled" else "Access required",
                    color = if (hasNotificationAccess) Emerald else Coral,
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
            PrimaryButton(
                text = if (hasNotificationAccess) {
                    "Manage Notification Access"
                } else {
                    "Enable Notification Access"
                },
                icon = Icons.Rounded.Notifications,
                accent = if (hasNotificationAccess) Emerald else CyberCyan,
                onClick = {
                    context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                },
                modifier = Modifier.fillMaxWidth(),
            )
        }

        GlowCard(
            accent = if (settings.cloudSyncEnabled) Emerald else ElectricIndigo,
            contentPadding = PaddingValues(18.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconOrb(
                    icon = if (settings.cloudSyncEnabled) {
                        Icons.Rounded.CloudUpload
                    } else {
                        Icons.Rounded.CloudOff
                    },
                    accent = if (settings.cloudSyncEnabled) Emerald else ElectricIndigo,
                    size = 44.dp,
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Cloud Sync",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = "Explicit opt-in. Off by default; nothing leaves the device until enabled.",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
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
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = Color.White,
                        checkedTrackColor = Emerald,
                        checkedBorderColor = Emerald,
                        uncheckedThumbColor = TextSecondary,
                        uncheckedTrackColor = CardElevated,
                        uncheckedBorderColor = OutlineDark,
                    ),
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                StatusBadge(
                    text = if (settings.cloudSyncEnabled) "Sync enabled" else "Local only",
                    color = if (settings.cloudSyncEnabled) Emerald else CyberCyan,
                )
                Text(
                    text = "Scope: ${settings.userId}",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }

        GlowCard(
            accent = CyberCyan,
            contentPadding = PaddingValues(18.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconOrb(
                    icon = Icons.Rounded.UploadFile,
                    accent = CyberCyan,
                    size = 44.dp,
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Statement Upload",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = "Upload a CSV or password-protected PDF statement for local parsing.",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                    )
                }
            }
            Spacer(modifier = Modifier.height(12.dp))
            OutlinedTextField(
                value = pdfPassword,
                onValueChange = { pdfPassword = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("PDF password (optional)") },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Rounded.Lock,
                        contentDescription = null,
                    )
                },
                trailingIcon = {
                    IconButton(onClick = { showPassword = !showPassword }) {
                        Icon(
                            imageVector = if (showPassword) {
                                Icons.Rounded.VisibilityOff
                            } else {
                                Icons.Rounded.Visibility
                            },
                            contentDescription = if (showPassword) "Hide password" else "Show password",
                        )
                    }
                },
                singleLine = true,
                enabled = !busy,
                shape = TextFieldShape,
                textStyle = MaterialTheme.typography.bodyMedium,
                visualTransformation = if (showPassword) {
                    VisualTransformation.None
                } else {
                    PasswordVisualTransformation()
                },
                colors = OutlinedTextFieldDefaults.colors(
                    focusedTextColor = TextPrimary,
                    unfocusedTextColor = TextPrimary,
                    disabledTextColor = TextMuted,
                    cursorColor = CyberCyan,
                    focusedContainerColor = CardSurface,
                    unfocusedContainerColor = CardSurface,
                    disabledContainerColor = CardSurface,
                    focusedBorderColor = CyberCyan,
                    unfocusedBorderColor = OutlineDark,
                    disabledBorderColor = OutlineDark,
                    focusedLabelColor = CyberCyan,
                    unfocusedLabelColor = TextMuted,
                    disabledLabelColor = TextMuted,
                    focusedLeadingIconColor = TextMuted,
                    unfocusedLeadingIconColor = TextMuted,
                    disabledLeadingIconColor = TextMuted,
                    focusedTrailingIconColor = TextMuted,
                    unfocusedTrailingIconColor = TextMuted,
                    disabledTrailingIconColor = TextMuted,
                ),
            )
            Spacer(modifier = Modifier.height(10.dp))
            PrimaryButton(
                text = "Upload CSV / PDF Statement",
                icon = Icons.Rounded.CloudUpload,
                accent = CyberCyan,
                enabled = settings.cloudSyncEnabled && !busy,
                onClick = { filePicker.launch(arrayOf("*/*")) },
                modifier = Modifier.fillMaxWidth(),
            )
            if (!settings.cloudSyncEnabled) {
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = "Enable Cloud Sync opt-in to upload statements.",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                )
            }
        }

        GlowCard(
            accent = ElectricIndigo,
            contentPadding = PaddingValues(18.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconOrb(
                    icon = Icons.Rounded.Sync,
                    accent = ElectricIndigo,
                    size = 44.dp,
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Sync & Data Controls",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = "Push local transactions or erase cloud and on-device records.",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                    )
                }
            }
            Spacer(modifier = Modifier.height(12.dp))
            PrimaryButton(
                text = "Sync Now",
                icon = Icons.Rounded.Sync,
                accent = ElectricIndigo,
                enabled = settings.cloudSyncEnabled && !busy,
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
            )
            Spacer(modifier = Modifier.height(10.dp))
            OutlineButton(
                text = "Delete Cloud Data",
                icon = Icons.Rounded.DeleteOutline,
                accent = Coral,
                enabled = !busy,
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
            )
            Spacer(modifier = Modifier.height(10.dp))
            OutlineButton(
                text = "Delete Local Data",
                icon = Icons.Rounded.DeleteOutline,
                accent = Coral,
                enabled = !busy,
                onClick = {
                    runTask {
                        val removed = notificationRepository.deleteAllUserData()
                        "Local data deleted: $removed records removed"
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            )
        }

        GlowCard(
            accent = if (message.startsWith("Error")) Coral else CyberCyan,
            contentPadding = PaddingValues(14.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (busy) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(18.dp),
                        color = ElectricIndigo,
                        strokeWidth = 2.dp,
                    )
                } else {
                    Icon(
                        imageVector = if (message.startsWith("Error")) {
                            Icons.Rounded.ErrorOutline
                        } else {
                            Icons.Rounded.Info
                        },
                        contentDescription = null,
                        tint = if (message.startsWith("Error")) Coral else CyberCyan,
                        modifier = Modifier.size(18.dp),
                    )
                }
                Spacer(modifier = Modifier.width(10.dp))
                Text(
                    text = if (busy) "Working…" else message,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (message.startsWith("Error")) Coral else TextSecondary,
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}

@Composable
private fun rememberNotificationAccess(context: Context): Boolean {
    var granted by remember { mutableStateOf(notificationAccessGranted(context)) }
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner, context) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                granted = notificationAccessGranted(context)
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }
    return granted
}

private fun notificationAccessGranted(context: Context): Boolean =
    NotificationManagerCompat.getEnabledListenerPackages(context).contains(context.packageName)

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
