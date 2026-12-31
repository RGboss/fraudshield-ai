package com.fraudshield.ai.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.ui.theme.Coral
import com.fraudshield.ai.ui.theme.Emerald
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextPrimary
import com.fraudshield.ai.ui.theme.TextSecondary

@Composable
fun AlertsScreen(
    transactions: List<TransactionEntity>,
    onAuthorize: (String) -> Unit,
    onUnauthorized: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val alerts = remember(transactions) { transactions.filter { it.isSuspicious() } }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 20.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(key = "header") {
            ScreenHeader(
                title = "Alerts",
                subtitle = if (alerts.isEmpty()) {
                    "Anomaly engine found no suspicious activity"
                } else {
                    "Review flagged transactions and confirm with your bank"
                },
                trailing = {
                    StatusBadge(
                        text = if (alerts.isEmpty()) "Clear" else "${alerts.size} active",
                        color = if (alerts.isEmpty()) Emerald else Coral,
                    )
                },
            )
        }

        if (alerts.isEmpty()) {
            item(key = "empty") {
                EmptyState(
                    title = "No suspicious activity",
                    body = "Transactions flagged by AnomalyDetector will show up here for review.",
                    accent = Emerald,
                    icon = Icons.Rounded.Shield,
                )
            }
        } else {
            items(alerts, key = { it.id }) { transaction ->
                AlertCard(
                    transaction = transaction,
                    onAuthorize = { onAuthorize(transaction.id) },
                    onUnauthorized = { onUnauthorized(transaction.id) },
                )
            }
        }
    }
}

@Composable
private fun AlertCard(
    transaction: TransactionEntity,
    onAuthorize: () -> Unit,
    onUnauthorized: () -> Unit,
) {
    val flagged = transaction.anomalyStatus == "USER_FLAGGED"
    GlowCard(accent = Coral, contentPadding = PaddingValues(18.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            IconOrb(
                icon = Icons.Rounded.WarningAmber,
                accent = Coral,
                size = 44.dp,
            )
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    StatusBadge(
                        text = if (flagged) "Unauthorized" else "Suspicious",
                        color = Coral,
                    )
                    Text(
                        text = prettyLabel(transaction.status),
                        style = MaterialTheme.typography.labelSmall,
                        color = if (transaction.status == "FAILED") Coral else TextMuted,
                    )
                }
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = anomalyTitle(transaction.anomalyStatus),
                    style = MaterialTheme.typography.titleMedium,
                    color = TextPrimary,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = transaction.transactionId,
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                val metadata = listOfNotNull(
                    transaction.merchant?.takeIf { it.isNotBlank() },
                    transaction.category?.takeIf { it.isNotBlank() },
                ).joinToString(" · ")
                if (metadata.isNotBlank()) {
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = metadata,
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                val explanations = anomalyExplanations(transaction.anomalyStatus)
                if (explanations.isNotEmpty()) {
                    Spacer(modifier = Modifier.height(8.dp))
                    explanations.forEach { explanation ->
                        Text(
                            text = "• $explanation",
                            style = MaterialTheme.typography.bodySmall,
                            color = TextSecondary,
                            lineHeight = 17.sp,
                        )
                    }
                }
                Spacer(modifier = Modifier.height(10.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = formatPaise(transaction.amountPaise),
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "· ${if (transaction.isCredit()) "Credit" else "Debit"} · " +
                            prettyLabel(transaction.lifecycle),
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(16.dp))

        Row(
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            PrimaryButton(
                text = "Mark Authorized",
                icon = Icons.Rounded.CheckCircle,
                accent = Emerald,
                onClick = onAuthorize,
                modifier = Modifier.weight(1f),
                compact = true,
            )
            OutlineButton(
                text = "Unauthorized",
                icon = Icons.Rounded.WarningAmber,
                accent = Coral,
                onClick = onUnauthorized,
                modifier = Modifier.weight(1f),
                compact = true,
            )
        }
    }
}
