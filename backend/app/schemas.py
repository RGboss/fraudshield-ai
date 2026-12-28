from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .parsing import parse_amount_paise, parse_date, parse_signed_amount_paise
from .privacy import redact_text


def _first_present(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


class InternalTransactionInput(BaseModel):
    """Flexible internal/ledger transaction payload used by POST /reconcile."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str | None = None
    external_id: str | None = None
    date: str
    value_date: str | None = None
    description: str = ""
    merchant: str | None = None
    reference: str | None = None
    amount_paise: int
    direction: Literal["debit", "credit"]
    balance_paise: int | None = None
    account: str | None = None
    category: str | None = None
    transaction_status: str | None = None
    lifecycle: str | None = None
    anomaly_status: Any = None
    anomaly_flags: list[str] | None = None

    @model_validator(mode="before")
    @classmethod
    def _coalesce_aliases(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        aliases = {
            "id": ("id", "transaction_id", "source_id"),
            "external_id": ("external_id", "external_ref", "txn_id"),
            "date": ("date", "transaction_date", "txn_date", "posting_date"),
            "value_date": ("value_date", "val_date"),
            "description": ("description", "narration", "particulars", "details", "remarks"),
            "merchant": ("merchant", "merchant_name", "payee", "vendor"),
            "reference": ("reference", "utr", "rrn", "utr_rrn", "ref", "reference_no"),
            "amount_paise": ("amount_paise", "paise"),
            "amount": ("amount", "transaction_amount", "amt"),
            "direction": ("direction", "type", "dr_cr", "debit_credit"),
            "category": ("category", "merchant_category", "txn_category"),
            "transaction_status": (
                "transaction_status",
                "payment_status",
                "txn_status",
                "status",
            ),
            "lifecycle": ("lifecycle", "transaction_lifecycle"),
            "anomaly_status": (
                "anomaly_status",
                "anomalyStatus",
                "anomaly",
            ),
            "anomaly_flags": ("anomaly_flags", "anomalyFlags"),
        }
        for target, names in aliases.items():
            found = _first_present(data, *names)
            if found is not None and target not in data:
                data[target] = found
        raw_amount = data.get("amount")
        direction_missing = data.get("direction") in (None, "") and data.get("dr_cr") in (
            None,
            "",
        )
        if data.get("amount_paise") in (None, "") and raw_amount not in (None, ""):
            try:
                signed = parse_signed_amount_paise(
                    raw_amount,
                    direction=data.get("direction") or data.get("dr_cr"),
                )
                data["amount_paise"] = signed
                if direction_missing:
                    data["direction"] = "credit" if signed >= 0 else "debit"
            except Exception:
                # Let the field validator below raise a validation error.
                pass
        elif direction_missing:
            amount_paise = data.get("amount_paise")
            if isinstance(amount_paise, int) and not isinstance(amount_paise, bool):
                data["direction"] = "credit" if amount_paise >= 0 else "debit"
            else:
                try:
                    numeric = int(str(amount_paise).strip())
                    data["direction"] = "credit" if numeric >= 0 else "debit"
                except Exception:
                    data["direction"] = "debit"
        if isinstance(data.get("amount"), (int, float, str)):
            data.pop("amount", None)
        return data

    @field_validator("date", "value_date", mode="before")
    @classmethod
    def _validate_date(cls, value: Any) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        return parse_date(value).isoformat()

    @field_validator("description", "merchant", "category", "reference", mode="before")
    @classmethod
    def _redact_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        return redact_text(value).text

    @field_validator("transaction_status", "lifecycle", mode="before")
    @classmethod
    def _normalize_status_field(cls, value: Any) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        normalized = str(value).strip().upper()
        if normalized in {
            "FAIL",
            "DECLINED",
            "DECLINE",
            "ERROR",
            "CANCELLED",
            "CANCELED",
            "REJECTED",
        }:
            return "FAILED"
        return normalized

    @field_validator("anomaly_status", mode="before")
    @classmethod
    def _normalize_anomaly(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            return redact_text(value).text
        if isinstance(value, (list, tuple)):
            return [
                redact_text(item).text if isinstance(item, str) else item
                for item in value
            ]
        return redact_text(str(value)).text

    @field_validator("anomaly_flags", mode="before")
    @classmethod
    def _normalize_anomaly_flags(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            return [redact_text(value).text]
        if isinstance(value, (list, tuple)):
            return [
                redact_text(item).text if isinstance(item, str) else str(item)
                for item in value
            ]
        return None

    @field_validator("amount_paise", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> int:
        if value is None or value == "":
            raise ValueError("amount is required")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        return parse_amount_paise(value)

    @field_validator("direction", mode="before")
    @classmethod
    def _validate_direction(cls, value: Any) -> str:
        if value is None:
            return "debit"
        normalized = str(value).strip().lower()
        if normalized in {"credit", "cr", "deposit", "in", "receipt"}:
            return "credit"
        if normalized in {"debit", "dr", "withdrawal", "withdrawl", "out", "payment"}:
            return "debit"
        raise ValueError("direction must be debit or credit")

    @model_validator(mode="after")
    def _normalize_signed_amount(self) -> "InternalTransactionInput":
        # Align signed representation with direction.
        if self.direction == "debit":
            self.amount_paise = -abs(self.amount_paise)
        else:
            self.amount_paise = abs(self.amount_paise)
        if not self.description:
            if self.merchant:
                self.description = self.merchant
            elif self.reference:
                self.description = self.reference
            else:
                self.description = "Internal transaction"
        return self


class ReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    user_id: str = "default"
    internal_transactions: list[InternalTransactionInput] = Field(default_factory=list)
    statement_transactions: list[InternalTransactionInput] = Field(default_factory=list)
    date_tolerance_days: int | None = None
    amount_tolerance_paise: int | None = None
    merchant_threshold: float | None = None
    reversal_window_days: int | None = None

    @model_validator(mode="before")
    @classmethod
    def _coalesce_aliases(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        internal = _first_present(
            data,
            "internal_transactions",
            "ledger_transactions",
            "app_transactions",
            "transactions",
        )
        if internal is not None and "internal_transactions" not in data:
            data["internal_transactions"] = internal
        statements = _first_present(
            data, "statement_transactions", "bank_transactions"
        )
        if statements is not None and "statement_transactions" not in data:
            data["statement_transactions"] = statements
        return data


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    user_id: str = "default"
    statement_transaction_id: str
    ledger_transaction_id: str | None = None
    decision: Literal["confirm", "reject"] = "confirm"

    @model_validator(mode="before")
    @classmethod
    def _coalesce_aliases(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        statement_id = _first_present(
            data, "statement_transaction_id", "bank_transaction_id", "statement_id"
        )
        ledger_id = _first_present(
            data,
            "ledger_transaction_id",
            "internal_transaction_id",
            "app_transaction_id",
            "ledger_id",
        )
        if statement_id is not None and "statement_transaction_id" not in data:
            data["statement_transaction_id"] = statement_id
        if ledger_id is not None and "ledger_transaction_id" not in data:
            data["ledger_transaction_id"] = ledger_id
        decision = _first_present(data, "decision", "action")
        if isinstance(decision, str):
            normalized = decision.strip().lower()
            if normalized in {"reject", "rejected", "deny", "not_match", "unmatch"}:
                data["decision"] = "reject"
            elif normalized in {"confirm", "confirmed", "match", "accept", "approve"}:
                data["decision"] = "confirm"
        return data
