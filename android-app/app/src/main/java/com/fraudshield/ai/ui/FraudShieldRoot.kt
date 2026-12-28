package com.fraudshield.ai.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.SizeTransform
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fraudshield.ai.data.NotificationRepository
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.ui.theme.CardSurface
import com.fraudshield.ai.ui.theme.CyberCyan
import com.fraudshield.ai.ui.theme.ElectricIndigo
import com.fraudshield.ai.ui.theme.Obsidian
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextSecondary
import kotlinx.coroutines.launch

private data class NavItem(
    val label: String,
    val icon: ImageVector,
)

private val navItems = listOf(
    NavItem("Dashboard", Icons.Rounded.Shield),
    NavItem("Transactions", Icons.Rounded.ReceiptLong),
    NavItem("Alerts", Icons.Rounded.WarningAmber),
    NavItem("Sync & Settings", Icons.Rounded.Settings),
)

@Composable
fun FraudShieldRoot() {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    val db = remember(context) { FraudShieldDatabase.getInstance(context) }
    val repository = remember(db) { NotificationRepository(db) }
    val transactions by remember(db) {
        db.transactionDao().observeAll()
    }.collectAsState(initial = emptyList())
    val notifications by remember(db) {
        db.sanitizedNotificationDao().observeAll()
    }.collectAsState(initial = emptyList())
    var selectedTab by rememberSaveable { mutableStateOf(0) }

    val simulateSyntheticAlert: () -> Unit = {
        val now = System.currentTimeMillis()
        val sourceId = "sim_$now"
        scope.launch {
            repository.ingestNotification(
                id = sourceId,
                sourcePackage = "com.fraudshield.ai.demo",
                rawText = "HDFC Bank: Rs 75,000 debited at QuickPay. " +
                    "Card 4111 1111 1111 1111 OTP 482913.",
                receivedAt = now,
            )
        }
    }

    Scaffold(
        containerColor = Obsidian,
        bottomBar = {
            PillBottomBar(
                selectedIndex = selectedTab,
                onSelect = { selectedTab = it },
            )
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .background(
                    Brush.verticalGradient(
                        listOf(
                            Obsidian,
                            Color(0xFF0C0C11),
                            Obsidian,
                        )
                    )
                ),
        ) {
            AnimatedContent(
                targetState = selectedTab,
                modifier = Modifier.fillMaxSize(),
                transitionSpec = {
                    val forward = targetState > initialState
                    (
                        slideInHorizontally(
                            animationSpec = tween(durationMillis = 260),
                            initialOffsetX = { width -> if (forward) width / 3 else -width / 3 },
                        ) + fadeIn(animationSpec = tween(durationMillis = 220))
                        ) togetherWith (
                        slideOutHorizontally(
                            animationSpec = tween(durationMillis = 220),
                            targetOffsetX = { width -> if (forward) -width / 3 else width / 3 },
                        ) + fadeOut(animationSpec = tween(durationMillis = 160))
                        ) using SizeTransform(clip = false)
                },
                label = "tabTransition",
            ) { tab ->
                when (tab) {
                    0 -> DashboardScreen(
                        transactions = transactions,
                        notifications = notifications,
                        onReviewAlerts = { selectedTab = 2 },
                        onSimulateAlert = simulateSyntheticAlert,
                    )

                    1 -> TransactionsScreen(transactions = transactions)

                    2 -> AlertsScreen(
                        transactions = transactions,
                        onAuthorize = { id ->
                            scope.launch {
                                db.transactionDao().updateAnomalyStatus(id, "AUTHORIZED")
                            }
                        },
                        onUnauthorized = { id ->
                            scope.launch {
                                db.transactionDao().updateAnomalyStatus(id, "USER_FLAGGED")
                            }
                        },
                    )

                    else -> SyncSettingsScreen()
                }
            }
        }
    }
}

@Composable
private fun PillBottomBar(
    selectedIndex: Int,
    onSelect: (Int) -> Unit,
) {
    val barShape = RoundedCornerShape(30.dp)
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(barShape)
                .background(
                    Brush.verticalGradient(
                        listOf(
                            Color(0xFF1D1D23),
                            CardSurface,
                        )
                    )
                )
                .border(
                    width = 1.dp,
                    brush = Brush.linearGradient(
                        listOf(
                            ElectricIndigo.copy(alpha = 0.4f),
                            Color.White.copy(alpha = 0.08f),
                            CyberCyan.copy(alpha = 0.22f),
                        )
                    ),
                    shape = barShape,
                )
                .padding(6.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            navItems.forEachIndexed { index, item ->
                val selected = index == selectedIndex
                val itemShape = RoundedCornerShape(24.dp)
                val itemModifier = Modifier
                    .weight(1f)
                    .height(52.dp)
                    .clip(itemShape)
                    .then(
                        if (selected) {
                            Modifier.background(
                                Brush.horizontalGradient(
                                    listOf(
                                        ElectricIndigo,
                                        Color(0xFF4F46E5),
                                    )
                                )
                            )
                        } else {
                            Modifier
                        }
                    )
                    .clickable { onSelect(index) }
                Column(
                    modifier = itemModifier,
                    verticalArrangement = Arrangement.Center,
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(
                        imageVector = item.icon,
                        contentDescription = item.label,
                        tint = if (selected) Color.White else TextMuted,
                        modifier = Modifier.size(19.dp),
                    )
                    Spacer(modifier = Modifier.height(3.dp))
                    Text(
                        text = item.label,
                        style = MaterialTheme.typography.labelSmall,
                        fontSize = if (item.label.length > 12) 8.5.sp else 10.sp,
                        lineHeight = 11.sp,
                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                        color = if (selected) Color.White else TextSecondary,
                        maxLines = 1,
                        softWrap = false,
                        overflow = TextOverflow.Ellipsis,
                        textAlign = TextAlign.Center,
                    )
                }
            }
        }
    }
}
