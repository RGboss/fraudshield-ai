package com.fraudshield.ai.domain.anomaly

object AnomalyDetector {
    data class Txn(val amountPaise: Long, val status: String, val merchant: String?)
    fun detect(txns: List<Txn>): List<String> {
        val alerts = mutableListOf<String>()
        val success = txns.filter { it.status != "FAILED" }
        // Rule 1: large amount > 50000 INR
        success.filter { it.amountPaise > 5_000_000 }.forEach { alerts.add("LARGE_AMOUNT:${it.amountPaise}") }
        // Rule 2: rapid repeated same merchant
        success.groupBy { it.merchant }.forEach { (m, list) -> if (list.size >= 3) alerts.add("RAPID_REPEAT:$m") }
        // Rule 3: round amount suspicious
        success.filter { it.amountPaise % 100000 == 0L && it.amountPaise >= 100000 }.forEach { alerts.add("ROUND_AMOUNT:${it.amountPaise}") }
        // Rule 4: high velocity total
        if (success.sumOf { it.amountPaise } > 10_000_000) alerts.add("HIGH_VELOCITY")
        return alerts
    }
}