package com.fraudshield.ai.domain.extractor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TransactionExtractorTest {
    @Test fun parsesRsAmount() {
        val t = TransactionExtractor.extract("Paid Rs. 1,234.50 to merchant", "src1")!!
        assertEquals(123450L, t.amountPaise)
    }

    @Test fun parsesInrAmount() {
        val t = TransactionExtractor.extract("INR 500 debited", "src2")!!
        assertEquals(50000L, t.amountPaise)
    }

    @Test fun parsesRupeeSymbolAmount() {
        val t = TransactionExtractor.extract("₹ 99.99 debited", "src3")!!
        assertEquals(9999L, t.amountPaise)
    }

    @Test fun parsesWholeRupeeAmount() {
        val t = TransactionExtractor.extract("Rs. 10", "src4")!!
        assertEquals(1000L, t.amountPaise)
    }

    @Test fun parsesCommaSeparatedAmount() {
        val t = TransactionExtractor.extract("INR 12,345 paid", "src5")!!
        assertEquals(1_234_500L, t.amountPaise)
    }

    @Test fun parsesSingleDecimalDigit() {
        val t = TransactionExtractor.extract("Rs. 1.5", "src6")!!
        assertEquals(150L, t.amountPaise)
    }

    @Test fun returnsNullWhenNoAmountFound() {
        assertNull(TransactionExtractor.extract("Hello there", "src7"))
    }

    @Test fun failedStatus() {
        val t = TransactionExtractor.extract("Rs. 100 failed", "src8")!!
        assertEquals("FAILED", t.status)
    }

    @Test fun declinedStatusIsFailed() {
        val t = TransactionExtractor.extract("Rs. 100 declined", "src9")!!
        assertEquals("FAILED", t.status)
    }

    @Test fun successStatusByDefault() {
        val t = TransactionExtractor.extract("Rs. 100 debited", "src10")!!
        assertEquals("SUCCESS", t.status)
    }

    @Test fun idempotencyKeyIncludesRecordAndAmount() {
        val t = TransactionExtractor.extract("Rs. 10", "src11")!!
        assertEquals("idem_src11_1000", t.idempotencyKey)
    }

    @Test fun separateIdsAreDerivedFromSource() {
        val t = TransactionExtractor.extract("Rs. 10", "src12")!!
        assertEquals("src12", t.sourceRecordId)
        assertEquals("txn_src12", t.transactionId)
        assertEquals("grp_src12", t.reconciliationGroupId)
        assertNotEquals(t.sourceRecordId, t.transactionId)
        assertNotEquals(t.transactionId, t.reconciliationGroupId)
    }

    @Test fun currencyDefaultsToInr() {
        val t = TransactionExtractor.extract("Rs. 10", "src13")!!
        assertEquals("INR", t.currency)
    }

    @Test fun lifecycleCompletedByDefault() {
        val t = TransactionExtractor.extract("Rs. 10 paid", "src14")!!
        assertEquals("COMPLETED", t.lifecycle)
    }

    @Test fun lifecycleFailedForFailedPayment() {
        val t = TransactionExtractor.extract("Rs. 10 failed", "src15")!!
        assertEquals("FAILED", t.lifecycle)
    }

    @Test fun lifecyclePendingForProcessingPayment() {
        val t = TransactionExtractor.extract("Rs. 10 processing", "src16")!!
        assertEquals("PENDING", t.lifecycle)
        assertNotNull(t)
    }

    @Test fun lifecyclePendingForPendingPayment() {
        val t = TransactionExtractor.extract("Payment of Rs. 10 pending", "src17")!!
        assertEquals("PENDING", t.lifecycle)
    }

    @Test fun lifecycleRefundedForRefund() {
        val t = TransactionExtractor.extract("Rs. 10 refunded", "src18")!!
        assertEquals("REFUNDED", t.lifecycle)
        assertEquals("SUCCESS", t.status)
    }

    @Test fun lifecycleReversedForReversal() {
        val t = TransactionExtractor.extract("Rs. 10 reversed", "src19")!!
        assertEquals("REVERSED", t.lifecycle)
    }

    @Test fun failedTakesPrecedenceOverPending() {
        val t = TransactionExtractor.extract("Rs. 10 pending then failed", "src20")!!
        assertEquals("FAILED", t.lifecycle)
    }

    @Test fun anomalyStatusStartsNone() {
        val t = TransactionExtractor.extract("Rs. 10", "src21")!!
        assertTrue(t.anomalyStatus == "NONE")
    }
}
