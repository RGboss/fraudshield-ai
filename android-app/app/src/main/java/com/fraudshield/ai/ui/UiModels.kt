package com.fraudshield.ai.ui

import com.fraudshield.ai.data.db.TransactionEntity
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.abs

fun TransactionEntity.isCredit(): Boolean =
    direction.equals("credit", ignoreCase = true) ||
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

private fun anomalyTokens(raw: String): List<Pair<String, String>> =
    raw.split(",")
        .map { it.trim() }
        .filter { it.isNotEmpty() && it != "NONE" }
        .map { token ->
            val parts = token.split(":", limit = 2)
            parts[0] to parts.getOrNull(1).orEmpty()
        }

fun anomalyTitle(raw: String): String {
    val tokens = anomalyTokens(raw)
    if (tokens.isEmpty()) return "Unusual activity"
    return tokens.joinToString(" • ") { (code, arg) ->
        when (code) {
            "LARGE_AMOUNT" -> arg.toLongOrNull()?.let { "Large amount ${formatPaise(it)}" } ?: "Large amount"
            "ROUND_AMOUNT" -> arg.toLongOrNull()?.let { "Round amount ${formatPaise(it)}" } ?: "Round amount"
            "RAPID_REPEAT" -> if (arg.isNotBlank() && arg != "null") "Repeated at $arg" else "Rapid repeat"
            "HIGH_VELOCITY" -> "High velocity spending"
            "USER_FLAGGED" -> "Flagged unauthorized"
            "FIRST_TIME_PAYEE" -> "First-time payee"
            "PROBE_THEN_DRAIN" -> "Probe-then-drain pattern"
            "CATEGORY_SPIKE" -> "Category spending spike"
            "STRUCTURING" -> "Possible structuring"
            "RECURRING_CREEP" -> "Recurring debit increased"
            "STATISTICAL_OUTLIER" -> "Statistical outlier"
            else -> code.replace('_', ' ').lowercase().replaceFirstChar { it.uppercase() }
        }
    }
}

fun anomalyExplanations(raw: String): List<String> {
    val tokens = anomalyTokens(raw)
    return tokens.map { (code, arg) ->
        val fields = arg.split("|")
        when (code) {
            "LARGE_AMOUNT" ->
                arg.toLongOrNull()?.let { "Amount ${formatPaise(it)} exceeds the ₹50,000 large-amount threshold." }
                    ?: "Amount exceeds the large-amount threshold."
            "ROUND_AMOUNT" ->
                arg.toLongOrNull()?.let { "Amount ${formatPaise(it)} is a large round figure that is commonly targeted." }
                    ?: "Amount is a large round figure."
            "RAPID_REPEAT" ->
                if (arg.isNotBlank() && arg != "null") {
                    "Three or more successful transactions were made at $arg."
                } else {
                    "Merchant appears in three or more successful transactions."
                }
            "HIGH_VELOCITY" -> "Total successful transaction value exceeds ₹1,00,000."
            "USER_FLAGGED" -> "You marked this transaction as unauthorized."
            "FIRST_TIME_PAYEE" -> {
                val merchant = fields.firstOrNull()?.takeIf { it.isNotBlank() } ?: "a new merchant"
                "First-time debit over ₹2,000 at $merchant — this payee has not appeared in your history."
            }
            "PROBE_THEN_DRAIN" -> {
                val merchant = fields.getOrNull(0)?.takeIf { it.isNotBlank() } ?: "the same merchant"
                val probe = fields.getOrNull(1)?.toLongOrNull()
                if (probe != null) {
                    "A small ${formatPaise(probe)} probe debit to $merchant was followed within 30 minutes by this large debit."
                } else {
                    "A small probe debit to $merchant was followed within 30 minutes by this large debit."
                }
            }
            "CATEGORY_SPIKE" -> {
                val category = fields.getOrNull(0)?.takeIf { it.isNotBlank() } ?: "this category"
                val ratio = fields.getOrNull(1)?.takeIf { it.isNotBlank() }
                if (ratio != null) {
                    "Spending in $category is ${ratio}x your 30-day category median."
                } else {
                    "Spending in $category is more than 3x your 30-day category median."
                }
            }
            "STRUCTURING" -> {
                val count = fields.getOrNull(0)?.toIntOrNull()
                val limit = fields.getOrNull(1)?.toLongOrNull()
                val countText = count?.let { "$it debits" } ?: "Multiple debits"
                val limitText = limit?.let { " just below ${formatPaise(it)}" }.orEmpty()
                "$countText$limitText were made within 24 hours, a possible split-transaction pattern."
            }
            "RECURRING_CREEP" -> {
                val merchant = fields.getOrNull(0)?.takeIf { it.isNotBlank() } ?: "this merchant"
                val percent = fields.getOrNull(1)?.takeIf { it.isNotBlank() }
                if (percent != null) {
                    "Recurring debit to $merchant increased by $percent% versus its usual amount."
                } else {
                    "Recurring debit to $merchant increased by more than 20% versus its usual amount."
                }
            }
            "STATISTICAL_OUTLIER" -> {
                val score = arg.takeIf { it.isNotBlank() }
                if (score != null) {
                    "Amount is a statistical outlier (score $score) compared with at least 20 transactions."
                } else {
                    "Amount is a statistical outlier compared with your transaction history."
                }
            }
            else -> code.replace('_', ' ').lowercase().replaceFirstChar { it.uppercase() }
        }
    }
}
