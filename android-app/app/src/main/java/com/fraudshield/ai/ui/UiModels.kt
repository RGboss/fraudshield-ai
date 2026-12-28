package com.fraudshield.ai.ui

import com.fraudshield.ai.data.db.TransactionEntity
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.abs

fun TransactionEntity.isCredit(): Boolean =
    lifecycle == "REFUNDED" || lifecycle == "REVERSED"

fun TransactionEntity.isSuspicious(): Boolean =
    anomalyStatus != "NONE" && anomalyStatus != "AUTHORIZED"

fun prettyLabel(raw: String): String =
    raw.lowercase().replace('_', ' ').replaceFirstChar { it.uppercase() }

fun formatPaise(
    paise: Long,
    signed: Boolean = false,
    credit: Boolean = false,
): String {
    val formatter = NumberFormat.getNumberInstance(Locale("en", "IN")).apply {
        minimumFractionDigits = 2
        maximumFractionDigits = 2
    }
    val base = "₹${formatter.format(abs(paise) / 100.0)}"
    return when {
        !signed -> base
        credit -> "+$base"
        else -> "-$base"
    }
}

fun anomalyTitle(raw: String): String {
    val tokens = raw.split(",").map { it.trim() }.filter { it.isNotEmpty() && it != "NONE" }
    if (tokens.isEmpty()) return "Unusual activity"
    return tokens.joinToString(" • ") { token ->
        val parts = token.split(":", limit = 2)
        val code = parts[0]
        val arg = parts.getOrNull(1).orEmpty()
        when (code) {
            "LARGE_AMOUNT" -> arg.toLongOrNull()?.let { "Large amount ${formatPaise(it)}" } ?: "Large amount"
            "ROUND_AMOUNT" -> arg.toLongOrNull()?.let { "Round amount ${formatPaise(it)}" } ?: "Round amount"
            "RAPID_REPEAT" -> if (arg.isNotBlank() && arg != "null") "Repeated at $arg" else "Rapid repeat"
            "HIGH_VELOCITY" -> "High velocity spending"
            "USER_FLAGGED" -> "Flagged unauthorized"
            else -> code.replace('_', ' ').lowercase().replaceFirstChar { it.uppercase() }
        }
    }
}
