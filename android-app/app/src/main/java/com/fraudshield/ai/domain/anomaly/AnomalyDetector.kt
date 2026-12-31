package com.fraudshield.ai.domain.anomaly

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sqrt

object AnomalyDetector {
    data class Txn(
        val amountPaise: Long,
        val status: String,
        val merchant: String?,
        val timestampMillis: Long = 0L,
        val category: String? = null,
        val direction: String = "debit",
        val id: String = "",
    )

    private const val LARGE_AMOUNT_PAISE = 5_000_000L
    private const val ROUND_AMOUNT_MIN_PAISE = 100_000L
    private const val ROUND_AMOUNT_MODULO = 100_000L
    private const val HIGH_VELOCITY_PAISE = 10_000_000L
    private const val RAPID_REPEAT_COUNT = 3

    private const val FIRST_TIME_PAYEE_THRESHOLD_PAISE = 200_000L
    private const val PROBE_MIN_PAISE = 100L
    private const val PROBE_MAX_PAISE = 1_000L
    private const val DRAIN_MIN_PAISE = 100_000L
    private const val PROBE_WINDOW_MILLIS = 30 * 60 * 1000L
    private const val CATEGORY_LOOKBACK_MILLIS = 30L * 24 * 60 * 60 * 1000
    private const val CATEGORY_SPIKE_MULTIPLIER = 3.0
    private const val STRUCTURING_WINDOW_MILLIS = 24L * 60 * 60 * 1000
    private const val RECURRING_CREEP_MULTIPLIER = 1.2
    private const val OUTLIER_MIN_SAMPLES = 20
    private const val Z_SCORE_THRESHOLD = 3.0

    private val STRUCTURING_LIMITS_PAISE = listOf(
        100_000L,
        500_000L,
        1_000_000L,
        5_000_000L,
        10_000_000L,
    )

    private val FAILED_STATUSES = setOf(
        "FAILED",
        "FAIL",
        "DECLINED",
        "DECLINE",
        "ERROR",
        "CANCELLED",
        "CANCELED",
        "REJECTED",
    )

    fun detect(txns: List<Txn>): List<String> {
        val alerts = mutableListOf<String>()
        val success = txns.filter { !isFailed(it) }

        success.filter { abs(it.amountPaise) > LARGE_AMOUNT_PAISE }.forEach {
            alerts.add("LARGE_AMOUNT:${abs(it.amountPaise)}")
        }

        success.groupBy { it.merchant }.forEach { (merchant, list) ->
            if (list.size >= RAPID_REPEAT_COUNT) alerts.add("RAPID_REPEAT:$merchant")
        }

        success
            .filter { abs(it.amountPaise) >= ROUND_AMOUNT_MIN_PAISE && abs(it.amountPaise) % ROUND_AMOUNT_MODULO == 0L }
            .forEach { alerts.add("ROUND_AMOUNT:${abs(it.amountPaise)}") }

        if (success.sumOf { abs(it.amountPaise) } > HIGH_VELOCITY_PAISE) {
            alerts.add("HIGH_VELOCITY")
        }

        val ordered = txns.sortedBy { it.timestampMillis }
        val enhanced = LinkedHashSet<String>()
        ordered.forEachIndexed { index, target ->
            val prior = ordered.subList(0, index)
            enhanced.addAll(evaluateEnhanced(target, prior, ordered))
        }
        alerts.addAll(enhanced)
        return alerts
    }

    fun analyze(target: Txn, history: List<Txn>): List<String> {
        val prior = history.filter { candidate ->
            candidate.id.isBlank() || candidate.id != target.id
        }.filter { candidate ->
            val targetTs = target.timestampMillis
            val candidateTs = candidate.timestampMillis
            targetTs <= 0L || candidateTs <= 0L || candidateTs <= targetTs
        }
        val sample = prior + target
        val alerts = mutableListOf<String>()
        alerts.addAll(baseFlags(target))
        alerts.addAll(evaluateEnhanced(target, prior, sample))
        return alerts.distinct()
    }

    private fun baseFlags(target: Txn): List<String> {
        if (isFailed(target)) return emptyList()
        val amount = abs(target.amountPaise)
        val flags = mutableListOf<String>()
        if (amount > LARGE_AMOUNT_PAISE) flags.add("LARGE_AMOUNT:$amount")
        if (amount >= ROUND_AMOUNT_MIN_PAISE && amount % ROUND_AMOUNT_MODULO == 0L) {
            flags.add("ROUND_AMOUNT:$amount")
        }
        return flags
    }

    private fun evaluateEnhanced(
        target: Txn,
        prior: List<Txn>,
        sample: List<Txn>,
    ): List<String> {
        if (isFailed(target) || isCredit(target)) return emptyList()
        val amount = abs(target.amountPaise)
        val merchant = target.merchant?.trim()?.takeIf { it.isNotEmpty() }
        val flags = mutableListOf<String>()
        val priorSuccessDebits = prior.filter { !isFailed(it) && !isCredit(it) }

        if (merchant != null && amount > FIRST_TIME_PAYEE_THRESHOLD_PAISE) {
            val hasHistoryContext = target.timestampMillis > 0L || prior.isNotEmpty()
            val seenBefore = priorSuccessDebits.any { it.merchant?.trim().equals(merchant, ignoreCase = true) }
            if (hasHistoryContext && !seenBefore) {
                flags.add("FIRST_TIME_PAYEE:$merchant")
            }
        }

        if (merchant != null && amount >= DRAIN_MIN_PAISE) {
            val probe = priorSuccessDebits
                .filter { it.merchant?.trim().equals(merchant, ignoreCase = true) }
                .filter { abs(it.amountPaise) in PROBE_MIN_PAISE..PROBE_MAX_PAISE }
                .lastOrNull { withinWindow(it.timestampMillis, target.timestampMillis, PROBE_WINDOW_MILLIS) }
            if (probe != null) {
                flags.add("PROBE_THEN_DRAIN:$merchant|${abs(probe.amountPaise)}")
            }
        }

        val category = target.category?.trim()?.takeIf { it.isNotEmpty() } ?: "Other"
        val categoryHistory = priorSuccessDebits.filter { candidate ->
            val candidateCategory = candidate.category?.trim()?.takeIf { it.isNotEmpty() } ?: "Other"
            if (!candidateCategory.equals(category, ignoreCase = true)) return@filter false
            inLookback(candidate.timestampMillis, target.timestampMillis)
        }.map { abs(it.amountPaise) }
        if (categoryHistory.isNotEmpty()) {
            val baseline = median(categoryHistory)
            if (baseline > 0.0 && amount > baseline * CATEGORY_SPIKE_MULTIPLIER) {
                val ratio = amount / baseline
                flags.add("CATEGORY_SPIKE:$category|${formatRatio(ratio)}")
            }
        }

        STRUCTURING_LIMITS_PAISE.forEach { limit ->
            if (isJustBelow(amount, limit)) {
                val related = priorSuccessDebits.count { candidate ->
                    val candidateAmount = abs(candidate.amountPaise)
                    isJustBelow(candidateAmount, limit) &&
                        withinWindow(candidate.timestampMillis, target.timestampMillis, STRUCTURING_WINDOW_MILLIS)
                }
                val total = related + 1
                if (total >= 2) {
                    flags.add("STRUCTURING:$total|$limit")
                }
            }
        }

        if (merchant != null) {
            val merchantHistory = priorSuccessDebits
                .filter { it.merchant?.trim().equals(merchant, ignoreCase = true) }
                .map { abs(it.amountPaise) }
            if (merchantHistory.isNotEmpty()) {
                val baseline = median(merchantHistory)
                if (baseline > 0.0 && amount > baseline * RECURRING_CREEP_MULTIPLIER) {
                    val percent = ((amount - baseline) / baseline * 100.0).toInt()
                    flags.add("RECURRING_CREEP:$merchant|$percent")
                }
            }
        }

        val outlierScore = statisticalOutlierScore(amount, sample)
        if (outlierScore != null) {
            flags.add("STATISTICAL_OUTLIER:${formatRatio(outlierScore)}")
        }

        return flags
    }

    private fun statisticalOutlierScore(amount: Long, sample: List<Txn>): Double? {
        val amounts = sample
            .filter { !isFailed(it) && !isCredit(it) }
            .map { abs(it.amountPaise) }
        if (amounts.size < OUTLIER_MIN_SAMPLES) return null
        if (amount !in amounts) return null

        val sorted = amounts.sorted()
        val q1 = percentile(sorted, 0.25)
        val q3 = percentile(sorted, 0.75)
        val med = medianSorted(sorted)
        val iqr = q3 - q1
        if (iqr > 0.0) {
            val upperFence = q3 + 1.5 * iqr
            if (amount.toDouble() > upperFence) {
                return max(0.0, (amount - med) / iqr)
            }
            return null
        }

        val mean = amounts.average()
        if (amount.toDouble() <= mean) return null
        val variance = amounts.sumOf { value ->
            val diff = value.toDouble() - mean
            diff * diff
        } / amounts.size
        val stdDev = sqrt(variance)
        if (stdDev <= 0.0) return null
        val zScore = (amount - mean) / stdDev
        return if (zScore > Z_SCORE_THRESHOLD) zScore else null
    }

    private fun isJustBelow(amount: Long, limit: Long): Boolean {
        if (amount <= 0L || amount >= limit) return false
        val margin = max(limit / 20, 10_000L)
        return amount >= limit - margin
    }

    private fun withinWindow(a: Long, b: Long, windowMillis: Long): Boolean {
        if (a <= 0L || b <= 0L) return true
        return abs(a - b) <= windowMillis
    }

    private fun inLookback(candidateTimestamp: Long, targetTimestamp: Long): Boolean {
        if (targetTimestamp <= 0L || candidateTimestamp <= 0L) return true
        val diff = targetTimestamp - candidateTimestamp
        return diff in 0..CATEGORY_LOOKBACK_MILLIS
    }

    private fun isFailed(txn: Txn): Boolean =
        txn.status.trim().uppercase() in FAILED_STATUSES

    private fun isCredit(txn: Txn): Boolean =
        txn.direction.trim().equals("credit", ignoreCase = true)

    private fun median(values: List<Long>): Double = medianSorted(values.sorted())

    private fun medianSorted(sorted: List<Long>): Double {
        if (sorted.isEmpty()) return 0.0
        val mid = sorted.size / 2
        return if (sorted.size % 2 == 1) {
            sorted[mid].toDouble()
        } else {
            (sorted[mid - 1].toDouble() + sorted[mid].toDouble()) / 2.0
        }
    }

    private fun percentile(sorted: List<Long>, fraction: Double): Double {
        if (sorted.isEmpty()) return 0.0
        val position = (sorted.size - 1) * fraction
        val lower = position.toInt()
        val upper = kotlin.math.ceil(position).toInt().coerceAtMost(sorted.lastIndex)
        if (lower == upper) return sorted[lower].toDouble()
        val weight = position - lower
        return sorted[lower] * (1.0 - weight) + sorted[upper] * weight
    }

    private fun formatRatio(value: Double): String =
        String.format(java.util.Locale.US, "%.1f", value)
}
