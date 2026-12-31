package com.fraudshield.ai.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ArrowDownward
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.fraudshield.ai.data.db.SanitizedNotificationEntity
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.ui.theme.CardSurface
import com.fraudshield.ai.ui.theme.Coral
import com.fraudshield.ai.ui.theme.CyberCyan
import com.fraudshield.ai.ui.theme.ElectricIndigo
import com.fraudshield.ai.ui.theme.Emerald
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextPrimary
import com.fraudshield.ai.ui.theme.TextSecondary
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.abs

@Composable
fun DashboardScreen(
    transactions: List<TransactionEntity>,
    notifications: List<SanitizedNotificationEntity>,
    onReviewAlerts: () -> Unit,
    onSimulateAlert: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val suspicious = transactions.filter { it.isSuspicious() }
    val debitTotal = transactions.filter { !it.isCredit() }.sumOf { abs(it.amountPaise) }
    val creditTotal = transactions.filter { it.isCredit() }.sumOf { it.amountPaise }
    val accent = if (suspicious.isEmpty()) Emerald else Coral

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)
            .padding(top = 20.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        ScreenHeader(
            title = "FraudShield AI",
            subtitle = "Local-first fraud protection",
            trailing = {
                StatusBadge(
                    text = "On-device",
                    color = CyberCyan,
                )
            },
        )

        GlowCard(accent = accent, contentPadding = PaddingValues(20.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                ShieldPulseIndicator(
                    accent = accent,
                    size = 72.dp,
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    StatusBadge(
                        text = if (suspicious.isEmpty()) "All clear" else "Attention",
                        color = accent,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = if (suspicious.isEmpty()) {
                            "Protected"
                        } else {
                            "${suspicious.size} alert${if (suspicious.size == 1) "" else "s"} need review"
                        },
                        style = MaterialTheme.typography.titleLarge,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = "${notifications.size} notification signals scanned · " +
                            "${transactions.size} transactions extracted",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                    )
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
            HorizontalDivider(color = Color.White.copy(alpha = 0.06f))
            Spacer(modifier = Modifier.height(12.dp))

            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    imageVector = Icons.Rounded.Lock,
                    contentDescription = null,
                    tint = ElectricIndigo,
                    modifier = Modifier.size(14.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "PrivacyRedactionEngine active · data stays on device",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            if (suspicious.isNotEmpty()) {
                Spacer(modifier = Modifier.height(14.dp))
                PrimaryButton(
                    text = "Review alerts",
                    icon = Icons.Rounded.WarningAmber,
                    accent = Coral,
                    onClick = onReviewAlerts,
                    modifier = Modifier.fillMaxWidth(),
                    compact = true,
                )
            }
        }

        OutlineButton(
            text = "Simulate Synthetic Alert",
            icon = Icons.Rounded.Bolt,
            accent = CyberCyan,
            onClick = onSimulateAlert,
            modifier = Modifier.fillMaxWidth(),
            compact = true,
        )

        Text(
            text = "Runs a mock payment notification through PrivacyRedactionEngine and AnomalyDetector to test redaction and flagging live.",
            style = MaterialTheme.typography.bodySmall,
            color = TextMuted,
            modifier = Modifier.padding(horizontal = 4.dp),
        )

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            StatPill(
                label = "Total Debit",
                value = formatPaise(debitTotal),
                accent = ElectricIndigo,
                icon = Icons.Rounded.ArrowUpward,
                modifier = Modifier.weight(1f),
            )
            StatPill(
                label = "Total Credit",
                value = formatPaise(creditTotal),
                accent = Emerald,
                icon = Icons.Rounded.ArrowDownward,
                modifier = Modifier.weight(1f),
            )
            StatPill(
                label = "Suspicious",
                value = suspicious.size.toString(),
                accent = Coral,
                icon = Icons.Rounded.WarningAmber,
                modifier = Modifier.weight(1f),
            )
        }

        SectionHeader(
            title = "Recent activity",
            trailingText = "${transactions.size} total",
        )

        when {
            transactions.isNotEmpty() -> {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    transactions.take(5).forEach { transaction ->
                        TransactionItem(transaction = transaction)
                    }
                }
            }

            notifications.isNotEmpty() -> {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    notifications.take(3).forEach { notification ->
                        NotificationSignalItem(notification = notification)
                    }
                }
            }

            else -> {
                EmptyState(
                    title = "No activity yet",
                    body = "Enable notification access and opt in to sync to start capturing transactions.",
                    accent = CyberCyan,
                    icon = Icons.Rounded.NotificationsActive,
                )
            }
        }
    }
}

@Composable
private fun NotificationSignalItem(
    notification: SanitizedNotificationEntity,
    modifier: Modifier = Modifier,
) {
    val shape = RoundedCornerShape(20.dp)
    Row(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(CardSurface)
            .border(1.dp, Color.White.copy(alpha = 0.06f), shape)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconOrb(
            icon = Icons.Rounded.NotificationsActive,
            accent = CyberCyan,
            size = 40.dp,
        )
        Spacer(modifier = Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = notification.sourcePackage,
                style = MaterialTheme.typography.titleSmall,
                color = TextPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = notification.redactedText,
                style = MaterialTheme.typography.bodySmall,
                color = TextSecondary,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(modifier = Modifier.width(8.dp))
        Text(
            text = formatSignalTime(notification.receivedAt),
            style = MaterialTheme.typography.labelSmall,
            color = TextMuted,
        )
    }
}

private fun formatSignalTime(timestamp: Long): String =
    SimpleDateFormat("MMM d, HH:mm", Locale.getDefault()).format(Date(timestamp))
