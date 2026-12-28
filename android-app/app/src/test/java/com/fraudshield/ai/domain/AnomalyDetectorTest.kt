package com.fraudshield.ai.domain.anomaly

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AnomalyDetectorTest {
    @Test fun largeAmount() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(6_000_000, "SUCCESS", "m")))
        assertTrue(a.any { it.startsWith("LARGE_AMOUNT") })
    }

    @Test fun excludesFailedFromLargeAmount() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(6_000_000, "FAILED", "m")))
        assertFalse(a.any { it.startsWith("LARGE_AMOUNT") })
    }

    @Test fun largeAmountThresholdIsStrict() {
        val atThreshold = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(5_000_000, "SUCCESS", "m")))
        val aboveThreshold = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(5_000_001, "SUCCESS", "m")))
        assertFalse(atThreshold.any { it.startsWith("LARGE_AMOUNT") })
        assertTrue(aboveThreshold.any { it.startsWith("LARGE_AMOUNT") })
    }

    @Test fun rapidRepeat() {
        val a = AnomalyDetector.detect(
            listOf(
                AnomalyDetector.Txn(100, "SUCCESS", "m"),
                AnomalyDetector.Txn(100, "SUCCESS", "m"),
                AnomalyDetector.Txn(100, "SUCCESS", "m"),
            ),
        )
        assertTrue(a.any { it.startsWith("RAPID_REPEAT") })
    }

    @Test fun twoRepeatsDoNotTriggerRapidRepeat() {
        val a = AnomalyDetector.detect(
            listOf(
                AnomalyDetector.Txn(100, "SUCCESS", "m"),
                AnomalyDetector.Txn(100, "SUCCESS", "m"),
            ),
        )
        assertFalse(a.any { it.startsWith("RAPID_REPEAT") })
    }

    @Test fun failedTransactionsExcludedFromRapidRepeat() {
        val a = AnomalyDetector.detect(
            listOf(
                AnomalyDetector.Txn(100, "FAILED", "m"),
                AnomalyDetector.Txn(100, "FAILED", "m"),
                AnomalyDetector.Txn(100, "FAILED", "m"),
            ),
        )
        assertFalse(a.any { it.startsWith("RAPID_REPEAT") })
    }

    @Test fun rapidRepeatSeparatedByMerchant() {
        val a = AnomalyDetector.detect(
            listOf(
                AnomalyDetector.Txn(100, "SUCCESS", "m1"),
                AnomalyDetector.Txn(100, "SUCCESS", "m1"),
                AnomalyDetector.Txn(100, "SUCCESS", "m2"),
                AnomalyDetector.Txn(100, "SUCCESS", "m2"),
            ),
        )
        assertFalse(a.any { it.startsWith("RAPID_REPEAT") })
    }

    @Test fun roundAmountRule() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(100_000, "SUCCESS", "m")))
        assertTrue(a.contains("ROUND_AMOUNT:100000"))
    }

    @Test fun roundAmountBelowThresholdIgnored() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(50_000, "SUCCESS", "m")))
        assertFalse(a.any { it.startsWith("ROUND_AMOUNT") })
    }

    @Test fun nonRoundAmountIgnored() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(100_001, "SUCCESS", "m")))
        assertFalse(a.any { it.startsWith("ROUND_AMOUNT") })
    }

    @Test fun failedExcludedFromRoundAmount() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(100_000, "FAILED", "m")))
        assertFalse(a.any { it.startsWith("ROUND_AMOUNT") })
    }

    @Test fun highVelocity() {
        val list = (1..20).map { AnomalyDetector.Txn(1_000_000, "SUCCESS", "m$it") }
        val a = AnomalyDetector.detect(list)
        assertTrue(a.contains("HIGH_VELOCITY"))
    }

    @Test fun highVelocityBoundaryIsStrict() {
        val list = (1..10).map { AnomalyDetector.Txn(1_000_000, "SUCCESS", "m$it") }
        val a = AnomalyDetector.detect(list)
        assertFalse(a.contains("HIGH_VELOCITY"))
    }

    @Test fun failedTransactionsExcludedFromHighVelocity() {
        val list = (1..20).map { AnomalyDetector.Txn(1_000_000, "FAILED", "m$it") }
        val a = AnomalyDetector.detect(list)
        assertFalse(a.contains("HIGH_VELOCITY"))
    }

    @Test fun normalTransactionProducesNoAlerts() {
        val a = AnomalyDetector.detect(listOf(AnomalyDetector.Txn(499_999, "SUCCESS", "shop")))
        assertTrue(a.isEmpty())
    }

    @Test fun emptyListProducesNoAlerts() {
        assertTrue(AnomalyDetector.detect(emptyList()).isEmpty())
    }

    @Test fun multipleRulesCanFireTogether() {
        val list = listOf(
            AnomalyDetector.Txn(6_000_000, "SUCCESS", "m"),
            AnomalyDetector.Txn(6_000_000, "SUCCESS", "m"),
            AnomalyDetector.Txn(6_000_000, "SUCCESS", "m"),
        )
        val a = AnomalyDetector.detect(list)
        assertTrue(a.count { it.startsWith("LARGE_AMOUNT") } == 3)
        assertTrue(a.any { it.startsWith("RAPID_REPEAT") })
        assertTrue(a.any { it.startsWith("ROUND_AMOUNT") })
        assertTrue(a.contains("HIGH_VELOCITY"))
    }
}
