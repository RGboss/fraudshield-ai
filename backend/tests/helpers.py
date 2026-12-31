from __future__ import annotations

import csv
import io
from typing import Iterable

import pymupdf
from openpyxl import Workbook


def make_csv_bytes(rows: Iterable[Iterable[object]], header: list[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(list(row))
    return buffer.getvalue().encode("utf-8")


def make_pdf_bytes(
    lines: list[str],
    *,
    password: str | None = None,
    pages: int = 1,
    blank: bool = False,
) -> bytes:
    doc = pymupdf.open()
    lines_per_page = 40
    if blank:
        for _ in range(pages):
            doc.new_page()
    else:
        for page_index in range(pages):
            page = doc.new_page()
            y = 50
            for line in lines:
                page.insert_text((36, y), line, fontsize=9)
                y += 18
                if y > 780:
                    break
            if page_index == 0 and not lines:
                page.insert_text((36, 50), "empty", fontsize=9)
    if password:
        return doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw=f"owner-{password}",
            user_pw=password,
            permissions=0,
        )
    return doc.tobytes()


STANDARD_CSV_HEADER = [
    "Txn Date",
    "Value Date",
    "Narration",
    "Withdrawal Amt.",
    "Deposit Amt.",
    "Balance",
    "UTR/RRN",
]

STANDARD_CSV_ROWS = [
    ["01/04/2025", "01/04/2025", "UPI/123456789012/AMAZON PAY/YESB/pay", "1,250.00", "", "10,000.00", "UTR123456789"],
    ["02-Apr-2025", "02-Apr-2025", "NEFT/ACME CORP/SALARY", "", "2.5 lakhs", "2,60,000.00", "RRN998877665"],
    ["03/04/2025", "03/04/2025", "UPI/999/AMAZON PAY REFUND", "500.00", "", "2,59,500.00", "UTR000111222"],
]

STANDARD_PDF_LINES = [
    "FraudShield Bank Statement",
    "Account Number: 999888777666",
    "Date | Narration | Debit | Credit | Balance | UTR/RRN",
    "01/04/2025 | UPI/123456789012/AMAZON PAY/YESB/pay | 1,250.00 | - | 10,000.00 | UTR123456789",
    "02-Apr-2025 | NEFT/ACME CORP/SALARY | - | 2.5 lakhs | 2,60,000.00 | RRN998877665",
    "03/04/2025 | UPI/999/AMAZON PAY REFUND | 500.00 | - | 2,59,500.00 | UTR000111222",
]


def make_xlsx_bytes(
    rows: Iterable[Iterable[object]], *, password: str | None = None
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    plain = buffer.getvalue()
    if not password:
        return plain
    import msoffcrypto

    encrypted = io.BytesIO()
    office_file = msoffcrypto.OfficeFile(io.BytesIO(plain))
    office_file.encrypt(password, encrypted)
    return encrypted.getvalue()
