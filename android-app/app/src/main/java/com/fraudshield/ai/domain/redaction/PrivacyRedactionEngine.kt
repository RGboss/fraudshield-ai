package com.fraudshield.ai.domain.redaction

object PrivacyRedactionEngine {
    private val patterns = listOf(
        Regex("\\b\\d{4}[\\s-]?\\d{4}[\\s-]?\\d{4}[\\s-]?\\d{4}\\b"),
        Regex("(?i)(otp|pin|cvv|password|token)[:\\s]*[\\w-]{3,}"),
        Regex("\\b\\d{6,}\\b"),
    )
    fun redact(input: String): String {
        if (input.contains("password", true) || input.contains("otp", true) || input.contains("token", true)) {
            return "[REDACTED]"
        }
        var out = input
        patterns.forEach { out = it.replace(out, "[REDACTED]") }
        return out
    }
    fun isSafe(input: String): Boolean = !input.contains(Regex("\\d{10,}"))
}