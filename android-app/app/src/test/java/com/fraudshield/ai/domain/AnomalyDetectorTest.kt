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

class AnomalyEnhancementTest {
    private fun txn(
        amount: Long,
        merchant: String,
        ts: Long,
        category: String = "Other",
        status: String = "SUCCESS",
    ) = AnomalyDetector.Txn(
        amountPaise = amount,
        status = status,
        merchant = merchant,
        timestampMillis = ts,
        category = category,
        direction = "debit",
    )

    @Test fun firstTimePayeeFlagsUnseenMerchantAboveThreshold() {
        val alerts = AnomalyDetector.detect(
            listOf(
                txn(100_000, "KnownShop", 1_000, "Shopping"),
                txn(250_000, "NewShop", 2_000, "Shopping"),
            ),
        )
        assertTrue(alerts.any { it.startsWith("FIRST_TIME_PAYEE:NewShop") })
    }

    @Test fun probeThenDrainDetectsSmallThenLargeSameMerchant() {
        val alerts = AnomalyDetector.detect(
            listOf(
                txn(500, "QuickPay", 1_000),
                txn(150_000, "QuickPay", 1_000 + 10 * 60 * 1000L),
            ),
        )
        assertTrue(alerts.any { it.startsWith("PROBE_THEN_DRAIN:QuickPay") })
    }

    @Test fun categorySpikeUsesThirtyDayMedian() {
        val alerts = AnomalyDetector.detect(
            listOf(
                txn(10_000, "Cafe", 1_000, "Food"),
                txn(10_000, "Cafe", 2_000, "Food"),
                txn(10_000, "Cafe", 3_000, "Food"),
                txn(40_000, "Cafe", 4_000, "Food"),
            ),
        )
        assertTrue(alerts.any { it.startsWith("CATEGORY_SPIKE:Food") })
    }

    @Test fun structuringDetectsDebitsJustBelowRoundLimit() {
        val alerts = AnomalyDetector.detect(
            listOf(
                txn(999_900, "Shop", 1_000),
                txn(999_900, "Shop", 2_000),
                txn(999_900, "Shop", 3_000),
            ),
        )
        assertTrue(alerts.any { it.startsWith("STRUCTURING") })
    }

    @Test fun recurringCreepDetectsIncreaseAboveTwentyPercent() {
        val alerts = AnomalyDetector.detect(
            listOf(
                txn(100_000, "Netflix", 1_000, "Entertainment"),
                txn(125_000, "Netflix", 2_000, "Entertainment"),
            ),
        )
        assertTrue(alerts.any { it.startsWith("RECURRING_CREEP:Netflix") })
    }

    @Test fun statisticalOutlierRequiresTwentyTransactions() {
        val base = (1..19).map { txn(10_000, "Shop$it", it * 1_000L) }
        val alerts = AnomalyDetector.detect(base + txn(500_000, "BigShop", 20_000))
        assertTrue(alerts.any { it.startsWith("STATISTICAL_OUTLIER") })
    }

    @Test fun failedAndCreditTransactionsDoNotTriggerEnhancedRules() {
        val probe = txn(500, "QuickPay", 1_000)
        val drainFailed = txn(150_000, "QuickPay", 2_000, status = "FAILED")
        val alerts = AnomalyDetector.detect(listOf(probe, drainFailed))
        assertFalse(alerts.any { it.startsWith("PROBE_THEN_DRAIN") })
    }
}
