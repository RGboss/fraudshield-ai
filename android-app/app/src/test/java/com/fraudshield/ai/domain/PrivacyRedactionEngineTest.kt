package com.fraudshield.ai.domain.redaction

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PrivacyRedactionEngineTest {
    @Test fun redactsOtp() {
        assertTrue(PrivacyRedactionEngine.redact("Your OTP is 123456").contains("REDACTED"))
    }

    @Test fun redactsCardWithSpaces() {
        assertTrue(PrivacyRedactionEngine.redact("Card 4111 1111 1111 1111").contains("REDACTED"))
    }

    @Test fun redactsCardWithoutSpaces() {
        assertEquals("Card [REDACTED]", PrivacyRedactionEngine.redact("Card 4111111111111111"))
    }

    @Test fun redactsCardWithDashes() {
        assertEquals("Card [REDACTED]", PrivacyRedactionEngine.redact("Card 4111-1111-1111-1111"))
    }

    @Test fun redactsBareLongNumber() {
        assertEquals("Number [REDACTED]", PrivacyRedactionEngine.redact("Number 12345678"))
    }

    @Test fun failClosedOnPassword() {
        assertEquals("[REDACTED]", PrivacyRedactionEngine.redact("password=secret"))
    }

    @Test fun failClosedOnUppercasePassword() {
        assertEquals("[REDACTED]", PrivacyRedactionEngine.redact("PASSWORD reset requested"))
    }

    @Test fun failClosedOnOtpWord() {
        assertEquals("[REDACTED]", PrivacyRedactionEngine.redact("Enter otp now"))
    }

    @Test fun redactsPinValue() {
        assertEquals("Your [REDACTED]", PrivacyRedactionEngine.redact("Your PIN: 9876"))
    }

    @Test fun redactsCvvValue() {
        assertEquals("[REDACTED]", PrivacyRedactionEngine.redact("CVV 321"))
    }

    @Test fun redactsTokenValue() {
        assertEquals("[REDACTED]", PrivacyRedactionEngine.redact("Token abcd1234"))
    }

    @Test fun preservesSafeText() {
        assertEquals("Payment received from Amazon", PrivacyRedactionEngine.redact("Payment received from Amazon"))
    }

    @Test fun redactsMultipleLongNumbers() {
        assertEquals("Codes [REDACTED] and [REDACTED]", PrivacyRedactionEngine.redact("Codes 123456 and 654321"))
    }

    @Test fun emptyInputIsSafeAndUnchanged() {
        assertTrue(PrivacyRedactionEngine.isSafe(""))
        assertEquals("", PrivacyRedactionEngine.redact(""))
    }

    @Test fun safeNoDigits() {
        assertTrue(PrivacyRedactionEngine.isSafe("hello"))
    }

    @Test fun unsafeDigits() {
        assertFalse(PrivacyRedactionEngine.isSafe("1234567890123"))
    }

    @Test fun nineDigitNumberIsSafe() {
        assertTrue(PrivacyRedactionEngine.isSafe("123456789"))
    }

    @Test fun tenDigitNumberIsUnsafe() {
        assertFalse(PrivacyRedactionEngine.isSafe("1234567890"))
    }
}
