package com.fraudshield.ai.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.ui.theme.CardSurface
import com.fraudshield.ai.ui.theme.CyberCyan
import com.fraudshield.ai.ui.theme.ElectricIndigo
import com.fraudshield.ai.ui.theme.Emerald
import com.fraudshield.ai.ui.theme.OutlineDark
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextPrimary

private const val FILTER_ALL = "ALL"
private const val FILTER_DEBIT = "DEBIT"
private const val FILTER_CREDIT = "CREDIT"

@Composable
fun TransactionsScreen(
    transactions: List<TransactionEntity>,
    modifier: Modifier = Modifier,
) {
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf(FILTER_ALL) }

    val searchMatched = remember(transactions, query) {
        val needle = query.trim().lowercase()
        if (needle.isEmpty()) {
            transactions
        } else {
            transactions.filter { txn ->
                listOfNotNull(
                    txn.transactionId,
                    txn.idempotencyKey,
                    txn.status,
                    txn.lifecycle,
                    txn.anomalyStatus,
                    txn.reconciliationGroupId,
                    txn.merchant,
                    txn.category,
                    anomalyTitle(txn.anomalyStatus),
                    anomalyExplanations(txn.anomalyStatus).joinToString(" "),
                ).any { it.lowercase().contains(needle) }
            }
        }
    }
    val debitCount = searchMatched.count { !it.isCredit() }
    val creditCount = searchMatched.count { it.isCredit() }
    val visible = remember(searchMatched, filter) {
        when (filter) {
            FILTER_DEBIT -> searchMatched.filter { !it.isCredit() }
            FILTER_CREDIT -> searchMatched.filter { it.isCredit() }
            else -> searchMatched
        }
    }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 20.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item(key = "header") {
            ScreenHeader(
                title = "Transactions",
                subtitle = "${transactions.size} monitored on-device",
                trailing = {
                    StatusBadge(text = "Room DB", color = CyberCyan)
                },
            )
        }

        item(key = "search") {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                placeholder = {
                    Text(
                        text = "Search transactions",
                        color = TextMuted,
                        style = MaterialTheme.typography.bodyMedium,
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Rounded.Search,
                        contentDescription = null,
                        tint = TextMuted,
                    )
                },
                trailingIcon = if (query.isNotEmpty()) {
                    {
                        IconButton(onClick = { query = "" }) {
                            Icon(
                                imageVector = Icons.Rounded.Close,
                                contentDescription = "Clear search",
                                tint = TextMuted,
                            )
                        }
                    }
                } else {
                    null
                },
                singleLine = true,
                shape = RoundedCornerShape(18.dp),
                textStyle = MaterialTheme.typography.bodyMedium,
                colors = OutlinedTextFieldDefaults.colors(
                    focusedTextColor = TextPrimary,
                    unfocusedTextColor = TextPrimary,
                    cursorColor = ElectricIndigo,
                    focusedContainerColor = CardSurface,
                    unfocusedContainerColor = CardSurface,
                    focusedBorderColor = ElectricIndigo,
                    unfocusedBorderColor = OutlineDark,
                ),
            )
        }

        item(key = "filters") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterPill(
                    label = "All",
                    count = searchMatched.size,
                    selected = filter == FILTER_ALL,
                    accent = ElectricIndigo,
                    onClick = { filter = FILTER_ALL },
                    modifier = Modifier.weight(1f),
                )
                FilterPill(
                    label = "Debit",
                    count = debitCount,
                    selected = filter == FILTER_DEBIT,
                    accent = CyberCyan,
                    onClick = { filter = FILTER_DEBIT },
                    modifier = Modifier.weight(1f),
                )
                FilterPill(
                    label = "Credit",
                    count = creditCount,
                    selected = filter == FILTER_CREDIT,
                    accent = Emerald,
                    onClick = { filter = FILTER_CREDIT },
                    modifier = Modifier.weight(1f),
                )
            }
        }

        if (visible.isEmpty()) {
            item(key = "empty") {
                EmptyState(
                    title = if (transactions.isEmpty()) "No transactions yet" else "No matches",
                    body = if (transactions.isEmpty()) {
                        "Captured payment notifications will appear here once Notification Access is enabled."
                    } else {
                        "Try a different search term or switch the debit/credit filter."
                    },
                    accent = ElectricIndigo,
                    icon = Icons.Rounded.ReceiptLong,
                )
            }
        } else {
            items(visible, key = { it.id }) { transaction ->
                TransactionItem(transaction = transaction)
            }
        }
    }
}
