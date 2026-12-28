package com.fraudshield.ai.domain.extractor

data class ExtractedTransaction(
    val sourceRecordId: String,
    val transactionId: String,
    val reconciliationGroupId: String,
    val idempotencyKey: String,
    val amountPaise: Long,
    val currency: String = "INR",
    val status: String,
    val lifecycle: String,
    val anomalyStatus: String,
)

object TransactionExtractor {
    private val amountRegex = Regex("(?:Rs\\.?|INR|₹)\\s*([\\d,]+(?:\\.\\d{1,2})?)", RegexOption.IGNORE_CASE)
    fun extract(text: String, sourceRecordId: String): ExtractedTransaction? {
        val m = amountRegex.find(text) ?: return null
        val raw = m.groupValues[1].replace(",", "")
        val paise = if (raw.contains(".")) {
            val parts = raw.split(".")
            parts[0].toLong() * 100 + parts.getOrElse(1) { "0" }.padEnd(2, '0').take(2).toLong()
        } else raw.toLong() * 100
        val status = if (text.contains("failed", true) || text.contains("declined", true)) "FAILED" else "SUCCESS"
        val lifecycle = detectLifecycle(text, status)
        val anomaly = "NONE"
        val txnId = "txn_$sourceRecordId"
        val groupId = "grp_$sourceRecordId"
        val idem = "idem_${sourceRecordId}_$paise"
        return ExtractedTransaction(sourceRecordId, txnId, groupId, idem, paise, "INR", status, lifecycle, anomaly)
    }

    private fun detectLifecycle(text: String, status: String): String = when {
        status == "FAILED" -> "FAILED"
        REFUND_REGEX.containsMatchIn(text) -> "REFUNDED"
        REVERSAL_REGEX.containsMatchIn(text) -> "REVERSED"
        PENDING_REGEX.containsMatchIn(text) -> "PENDING"
        else -> "COMPLETED"
    }

    private val REFUND_REGEX = Regex("\\brefund(?:ed)?\\b", RegexOption.IGNORE_CASE)
    private val REVERSAL_REGEX = Regex("\\brevers(?:ed|al)\\b", RegexOption.IGNORE_CASE)
    private val PENDING_REGEX = Regex("\\b(?:pending|processing|initiated|scheduled)\\b", RegexOption.IGNORE_CASE)
}