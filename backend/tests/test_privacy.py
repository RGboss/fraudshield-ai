from __future__ import annotations

from app.privacy import redact_mapping, redact_text


def test_redacts_otp_pin_cvv_variants():
    cases = [
        ("Your OTP is 123456 for this transaction", "123456", "[REDACTED_OTP]", "otp"),
        ("123456 is your OTP. Do not share.", "123456", "[REDACTED_OTP]", "otp"),
        ("UPI PIN: 4321", "4321", "[REDACTED_PIN]", "pin"),
        ("Your ATM PIN is 987654", "987654", "[REDACTED_PIN]", "pin"),
        ("CVV 987", "987", "[REDACTED_CVV]", "cvv"),
        ("Card security code: 1234", "1234", "[REDACTED_CVV]", "cvv"),
    ]
    for raw, secret, marker, kind in cases:
        result = redact_text(raw)
        assert secret not in result.text
        assert marker in result.text
        assert result.counts.get(kind, 0) >= 1


def test_redacts_luhn_card_without_context_and_context_card():
    raw = "Payment made using 4111 1111 1111 1111 and card 1234-5678-9012-3456"
    result = redact_text(raw)
    assert "4111 1111 1111 1111" not in result.text
    assert "1234-5678-9012-3456" not in result.text
    assert "[REDACTED_CARD_1111]" in result.text
    assert "[REDACTED_CARD_3456]" in result.text
    assert result.counts["card"] == 2


def test_redacts_contextual_account_numbers_but_preserves_references_and_dates():
    raw = (
        "Statement for Account Number: 123456789012 dated 01/04/2025 "
        "A/c No. 987654321012 UTR HDFC123456789 RRN998877665 "
        "amount Rs. 1,23,456.78 PIN CODE 560001"
    )
    result = redact_text(raw)
    for secret in ("123456789012", "987654321012"):
        assert secret not in result.text
    assert "[REDACTED_ACCOUNT_9012]" in result.text
    assert "[REDACTED_ACCOUNT_1012]" in result.text
    assert "01/04/2025" in result.text
    assert "HDFC123456789" in result.text
    assert "RRN998877665" in result.text
    assert "Rs. 1,23,456.78" in result.text
    assert "560001" in result.text
    assert result.counts["account"] == 2

    account_is = redact_text("My account is 112233445566 for salary")
    assert "112233445566" not in account_is.text
    assert "[REDACTED_ACCOUNT_5566]" in account_is.text


def test_redaction_fail_closed_handles_none_and_non_strings():
    assert redact_text(None).text == ""
    assert redact_text(None).total == 0
    assert isinstance(redact_text(123456789012).text, str)


def test_redact_mapping_recursively_redacts_and_counts():
    payload = {
        "note": "OTP 123456 CVV 987",
        "nested": ["card 4111 1111 1111 1111", {"acct": "Account No: 123456789012"}],
        "amount": 5000,
    }
    cleaned, counts = redact_mapping(payload)
    assert "123456" not in cleaned["note"]
    assert "987" not in cleaned["note"]
    assert "4111 1111 1111 1111" not in cleaned["nested"][0]
    assert "123456789012" not in cleaned["nested"][1]["acct"]
    assert cleaned["amount"] == 5000
    assert counts["otp"] == 1
    assert counts["cvv"] == 1
    assert counts["card"] == 1
    assert counts["account"] == 1
