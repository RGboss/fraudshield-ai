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
    val merchant: String? = null,
    val category: String? = null,
)

object TransactionExtractor {
    private val amountRegex = Regex("(?:Rs\\.?|INR|₹)\\s*([\\d,]+(?:\\.\\d{1,2})?)", RegexOption.IGNORE_CASE)
    private val merchantRegex = Regex(
        "(?i)\\b(?:at|to|towards|from)\\s+([A-Za-z0-9][A-Za-z0-9&._' -]{1,40}?)" +
            "(?=\\s+(?:on|for|via|using|with|ref|reference|upi|card|a/c|acct|account|txn|transaction|id)\\b|[.,;:!?]|$)",
    )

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
        val merchant = extractMerchant(text)
        val category = CategoryClassifier.classify(merchant, text, "debit")
        return ExtractedTransaction(
            sourceRecordId = sourceRecordId,
            transactionId = txnId,
            reconciliationGroupId = groupId,
            idempotencyKey = idem,
            amountPaise = paise,
            currency = "INR",
            status = status,
            lifecycle = lifecycle,
            anomalyStatus = anomaly,
            merchant = merchant,
            category = category,
        )
    }

    private fun extractMerchant(text: String): String? {
        val match = merchantRegex.find(text) ?: return null
        val candidate = match.groupValues[1]
            .replace(Regex("\\s+"), " ")
            .trim()
            .trim('.', ',', ';', ':', '!', '?')
        if (candidate.length < 2) return null
        val lower = candidate.lowercase()
        if (lower in setOf("the", "a", "an", "your", "my", "account", "bank", "card", "merchant")) {
            return candidate
        }
        return candidate.take(40)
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
