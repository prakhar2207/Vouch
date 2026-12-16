import csv
import datetime
import hashlib
import io
import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
import pymupdf
from django.conf import settings

from apps.accounting.services.upload_security import (
    MAX_IMPORT_FILE_SIZE,
    MAX_IMPORT_ROWS,
    UploadValidationError,
    read_validated_upload_bytes,
    validate_csv_bytes,
    validate_xlsx_zip_bytes,
)

ALLOWED_STATEMENT_EXTENSIONS = (".pdf", ".xlsx", ".csv")
CLIENT_PARSED_STATEMENT_EXTENSIONS = (".pdf", ".xlsx", ".csv", ".png", ".jpg", ".jpeg", ".webp")
PARSER_VERSION = "1.0.0"

HEADER_ALIASES = {
    "date": ["date", "txn date", "transaction date", "vch date", "voucher date", "doc date", "posting date", "bill date"],
    "reference": ["vch no", "vch no.", "voucher no", "invoice no", "inv no", "ref", "ref no", "reference", "reference no", "doc no", "document no", "bill no", "cheque no", "utr"],
    "description": ["particulars", "description", "narration", "details", "remarks", "memo", "account", "party", "transaction details"],
    "document_type": ["vch type", "voucher type", "type", "doc type", "document type", "txn type"],
    "debit": ["debit", "dr", "debit amount", "withdrawal", "withdrawals", "charges", "dr amount"],
    "credit": ["credit", "cr", "credit amount", "deposit", "deposits", "receipts", "cr amount"],
    "amount": ["amount", "net amount", "total", "value", "txn amount"],
    "dr_cr": ["dr/cr", "drcr", "cr/dr", "sign", "type (dr/cr)"],
    "balance": ["balance", "running balance", "closing balance", "bal", "net balance"],
    "tax": ["gst", "tax", "tax amount", "gst amount"],
    "tds": ["tds", "tds amount", "withholding"],
}

_DATE_FORMATS = [
    ("%d/%m/%Y", "DD/MM/YYYY"),
    ("%d-%m-%Y", "DD-MM-YYYY"),
    ("%Y-%m-%d", "YYYY-MM-DD"),
    ("%d.%m.%Y", "DD.MM.YYYY"),
    ("%d-%b-%Y", "DD-MMM-YYYY"),
    ("%d %b %Y", "DD MMM YYYY"),
    ("%d/%m/%y", "DD/MM/YY"),
    ("%d-%m-%y", "DD-MM-YY"),
    ("%m/%d/%Y", "MM/DD/YYYY"),
]


def normalize_reference(ref: Optional[str]) -> str:
    """Normalize invoice/payment references for matching while preserving raw value separately."""
    if not ref:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(ref).strip().upper())
    return cleaned[:120]


def parse_decimal_amount(value: Any) -> Tuple[Decimal, str]:
    """
    Parse Indian and international currency formats strictly into Decimal.
    Returns (Decimal amount, optional 'DR'|'CR'|'' indicator).
    """
    if value is None:
        return Decimal("0.00"), ""
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01")), ""
    if isinstance(value, (int,)):
        return Decimal(value).quantize(Decimal("0.01")), ""
    if isinstance(value, float):
        return Decimal(str(value)).quantize(Decimal("0.01")), ""

    raw = str(value).strip()
    if not raw or raw in {"-", "--", "nil", "NIL", "N/A", "na", "NULL"}:
        return Decimal("0.00"), ""

    dr_cr = ""
    upper = raw.upper()
    if re.search(r"\bDR\b\.?$", upper):
        dr_cr = "DR"
        raw = re.sub(r"\s*\bDR\b\.?$", "", raw, flags=re.IGNORECASE).strip()
    elif re.search(r"\bCR\b\.?$", upper):
        dr_cr = "CR"
        raw = re.sub(r"\s*\bCR\b\.?$", "", raw, flags=re.IGNORECASE).strip()

    negative = False
    if raw.startswith("(") and raw.endswith(")"):
        negative = True
        raw = raw[1:-1].strip()
    if raw.startswith("-"):
        negative = True
        raw = raw[1:].strip()
    elif raw.startswith("+"):
        raw = raw[1:].strip()

    # Strip currency symbols, spaces, and thousands/Indian-lakh commas
    raw = re.sub(r"[₹$€£,\s]|INR|RS\.?", "", raw, flags=re.IGNORECASE)
    if not raw:
        return Decimal("0.00"), dr_cr

    try:
        dec = Decimal(raw).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return Decimal("0.00"), dr_cr

    if negative:
        dec = -abs(dec)
    return dec, dr_cr


def parse_statement_date(value: Any, format_hint: str = "") -> Tuple[Optional[datetime.date], bool]:
    """
    Parse dates from strings, datetime/date objects, or Excel serial numbers.
    Returns (date_or_None, is_ambiguous).
    """
    if value is None or value == "":
        return None, False
    if isinstance(value, datetime.datetime):
        return value.date(), False
    if isinstance(value, datetime.date):
        return value, False
    if isinstance(value, (int, float)):
        # Excel serial date (1900 epoch with leap-year offset)
        if 20000 <= float(value) <= 80000:
            base = datetime.date(1899, 12, 30)
            return base + datetime.timedelta(days=int(value)), False
        return None, False

    raw = str(value).strip()
    if not raw:
        return None, False
    # Strip trailing time component if present (e.g., "2026-04-12 00:00:00")
    raw_date_part = raw.split(" ")[0].split("T")[0] if (" " in raw or "T" in raw) and not re.search(r"[A-Za-z]{3}", raw) else raw

    if format_hint:
        for fmt, label in _DATE_FORMATS:
            if label == format_hint:
                try:
                    return datetime.datetime.strptime(raw_date_part, fmt).date(), False
                except ValueError:
                    pass

    # Check numeric slash/dash ambiguity (e.g. 05/06/2026)
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$", raw_date_part)
    ambiguous = False
    if m:
        p1, p2 = int(m.group(1)), int(m.group(2))
        if p1 <= 12 and p2 <= 12 and p1 != p2 and not format_hint:
            ambiguous = True

    for fmt, _ in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(raw_date_part, fmt).date(), ambiguous
        except ValueError:
            continue
    return None, False


def classify_document_type(doc_type_raw: str, description: str, ref: str = "") -> str:
    text = f"{doc_type_raw} {description} {ref}".lower()
    if "opening" in text or "op. bal" in text or "b/f" in text:
        return "OPENING"
    if "credit note" in text or "c/n" in text or re.search(r"\bcn[-/\s]?\d", text):
        return "CREDIT_NOTE"
    if "debit note" in text or "d/n" in text or re.search(r"\bdn[-/\s]?\d", text):
        return "DEBIT_NOTE"
    if any(k in text for k in ["payment", "paid", "neft", "rtgs", "imps", "upi", "cheque", "chq", "utr"]):
        return "PAYMENT"
    if any(k in text for k in ["receipt", "received", "rcpt"]):
        return "RECEIPT"
    if any(k in text for k in ["journal", "jv", "tds", "adjustment", "write off", "round"]):
        return "JOURNAL"
    if any(k in text for k in ["sales", "purchase", "invoice", "bill", "inv", "pur", "tax inv"]):
        return "INVOICE"
    return "OTHER"


def detect_column_mapping(headers: List[str]) -> Dict[str, Optional[int]]:
    """Auto-detect standard accounting statement columns by header aliases."""
    mapping: Dict[str, Optional[int]] = {k: None for k in HEADER_ALIASES}
    normalized_headers = [re.sub(r"\s+", " ", str(h or "").strip().lower()) for h in headers]

    for field, aliases in HEADER_ALIASES.items():
        for idx, h in enumerate(normalized_headers):
            if not h:
                continue
            if h in aliases:
                mapping[field] = idx
                break
        if mapping[field] is None:
            for idx, h in enumerate(normalized_headers):
                if any(alias in h for alias in aliases):
                    if field == "amount" and idx in (mapping.get("debit"), mapping.get("credit")):
                        continue
                    mapping[field] = idx
                    break
    return mapping


def _is_header_or_footer_row(cells: List[str]) -> bool:
    joined = " ".join(str(c or "").strip().lower() for c in cells if str(c or "").strip())
    if not joined:
        return True
    footer_markers = (
        "total", "sub total", "subtotal", "grand total", "closing balance",
        "carried forward", "c/f", "page ", "generated on", "continued", "computer generated"
    )
    if any(joined.startswith(m) for m in footer_markers):
        return True
    return False


class StatementParserService:
    """Secure, deterministic parser for Counterparty Statements (PDF, XLSX, CSV)."""

    @staticmethod
    def validate_and_store_upload(uploaded_file, company_id, batch_id) -> Dict[str, Any]:
        filename = getattr(uploaded_file, "name", "") or ""
        _, ext = os.path.splitext(filename.lower())
        if ext == ".xls":
            raise UploadValidationError(
                "Legacy .xls format is not supported in this environment. Please save the statement as .xlsx or .csv."
            )

        raw_bytes = read_validated_upload_bytes(
            uploaded_file,
            allowed_extensions=ALLOWED_STATEMENT_EXTENSIONS,
            max_bytes=MAX_IMPORT_FILE_SIZE,
        )
        if ext == ".xlsx":
            validate_xlsx_zip_bytes(raw_bytes)
            file_type = "XLSX"
        elif ext == ".csv":
            validate_csv_bytes(raw_bytes)
            file_type = "CSV"
        elif ext == ".pdf":
            if not raw_bytes.startswith(b"%PDF-"):
                raise UploadValidationError("Invalid PDF file signature.")
            file_type = "PDF"
        else:
            raise UploadValidationError(f"Unsupported file format '{ext}'.")

        from apps.accounting.services.statement_storage_service import StatementStorageService

        stored_meta = StatementStorageService.save_statement_bytes(
            company_id=company_id,
            batch_id=batch_id,
            filename=filename,
            raw_bytes=raw_bytes,
        )
        content_type = (getattr(uploaded_file, "content_type", "") or "").split(";")[0].strip()[:120]

        return {
            "original_filename": os.path.basename(filename)[:255],
            "file_type": file_type,
            "content_type": content_type,
            "file_size": stored_meta["file_size"],
            "file_hash": stored_meta["file_hash"],
            "storage_backend": stored_meta["storage_backend"],
            "storage_key": stored_meta["storage_key"],
            "storage_path": stored_meta["storage_path"],
            "raw_bytes": raw_bytes,
        }

    @classmethod
    def extract_tabular_data(
        cls,
        raw_bytes: bytes,
        file_type: str,
        worksheet_name: str = "",
        page_selection: str = "",
    ) -> Dict[str, Any]:
        """Extract raw headers and rows from CSV, XLSX, or text-based PDF."""
        warnings: List[str] = []
        available_worksheets: List[str] = []

        if file_type == "CSV":
            text = None
            for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1252", "latin-1"):
                try:
                    text = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                raise UploadValidationError("Unable to decode CSV file text encoding.")
            sample = text[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            rows = [list(r) for r in csv.reader(io.StringIO(text), dialect=dialect)]
            rows = [r for r in rows if any(str(c).strip() for c in r)]

        elif file_type == "XLSX":
            try:
                wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
            except Exception as exc:
                raise UploadValidationError(f"Corrupted or unreadable .xlsx file: {exc}") from exc
            try:
                available_worksheets = list(wb.sheetnames)
                if not available_worksheets:
                    raise UploadValidationError("The workbook contains no worksheets.")
                target_sheet = worksheet_name if worksheet_name in available_worksheets else available_worksheets[0]
                ws = wb[target_sheet]
                rows = []
                for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if idx > MAX_IMPORT_ROWS:
                        warnings.append(f"Row limit ({MAX_IMPORT_ROWS}) reached; remaining rows truncated.")
                        break
                    row_vals = ["" if v is None else v for v in row]
                    if any(str(v).strip() for v in row_vals):
                        rows.append(row_vals)
                worksheet_name = target_sheet
            finally:
                wb.close()

        elif file_type == "PDF":
            rows, pdf_warnings = cls._extract_pdf_rows(raw_bytes, page_selection=page_selection)
            warnings.extend(pdf_warnings)
        else:
            raise UploadValidationError(f"Unsupported file type: {file_type}")

        if not rows:
            return {
                "headers": [],
                "rows": [],
                "available_worksheets": available_worksheets,
                "worksheet_name": worksheet_name,
                "column_mapping": {},
                "warnings": warnings or ["No tabular transaction rows could be extracted from this file."],
                "parsing_status": "NEEDS_MAPPING",
            }

        # Find first likely header row within first 15 rows
        header_idx = 0
        best_score = -1
        for i, r in enumerate(rows[:15]):
            score = sum(
                1 for cell in r
                if any(
                    alias in str(cell or "").strip().lower()
                    for aliases in HEADER_ALIASES.values()
                    for alias in aliases
                )
            )
            if score > best_score:
                best_score = score
                header_idx = i

        headers = [str(c or "").strip() or f"Column {i + 1}" for i, c in enumerate(rows[header_idx])]
        data_rows = rows[header_idx + 1:]
        col_mapping = detect_column_mapping(headers)
        if col_mapping.get("date") is None or (
            col_mapping.get("debit") is None and col_mapping.get("credit") is None and col_mapping.get("amount") is None
        ):
            warnings.append("Could not confidently detect Date and Amount columns. Please review column mapping.")
            parsing_status = "NEEDS_MAPPING"
        else:
            parsing_status = "PARSED"

        return {
            "headers": headers,
            "rows": data_rows[:MAX_IMPORT_ROWS],
            "available_worksheets": available_worksheets,
            "worksheet_name": worksheet_name,
            "column_mapping": col_mapping,
            "warnings": warnings,
            "parsing_status": parsing_status,
        }

    @staticmethod
    def _extract_pdf_rows(raw_bytes: bytes, page_selection: str = "") -> Tuple[List[List[Any]], List[str]]:
        warnings: List[str] = []
        try:
            doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:
            raise UploadValidationError(f"Corrupted or unreadable PDF file: {exc}") from exc

        extracted_rows: List[List[Any]] = []
        total_text_chars = 0
        selected_pages = None
        if page_selection:
            selected_pages = set()
            for part in page_selection.split(","):
                part = part.strip()
                if "-" in part:
                    try:
                        a, b = part.split("-", 1)
                        selected_pages.update(range(int(a), int(b) + 1))
                    except ValueError:
                        pass
                elif part.isdigit():
                    selected_pages.add(int(part))

        try:
            for page_idx in range(len(doc)):
                page_num = page_idx + 1
                if selected_pages and page_num not in selected_pages:
                    continue
                page = doc[page_idx]
                text = page.get_text("text") or ""
                total_text_chars += len(text.strip())

                page_rows_found = False
                if hasattr(page, "find_tables"):
                    try:
                        tabs = page.find_tables()
                        for tab in tabs.tables:
                            for row in tab.extract():
                                if row and any(str(c or "").strip() for c in row):
                                    extracted_rows.append([str(c or "").strip() for c in row] + [f"__PAGE__:{page_num}"])
                                    page_rows_found = True
                    except Exception:
                        page_rows_found = False

                if not page_rows_found and text.strip():
                    for line in text.splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        parts = [p.strip() for p in re.split(r"\s{2,}|\t|\|", line) if p.strip()]
                        if len(parts) >= 2:
                            extracted_rows.append(parts + [f"__PAGE__:{page_num}"])
        finally:
            doc.close()

        if total_text_chars == 0:
            warnings.append(
                "No selectable text found in PDF (likely a scanned image PDF). "
                "Automatic OCR is not enabled for counterparty statements; please add rows manually or upload CSV/XLSX."
            )
        return extracted_rows, warnings

    @classmethod
    def build_normalized_lines(
        cls,
        headers: List[str],
        rows: List[List[Any]],
        column_mapping: Dict[str, Optional[int]],
        date_format_hint: str = "",
    ) -> Tuple[List[Dict[str, Any]], List[str], Optional[Decimal], Optional[Decimal]]:
        """
        Convert raw extracted rows using column_mapping into structured line dicts.
        Returns (lines, warnings, detected_opening_balance, detected_closing_balance).
        """
        warnings: List[str] = []
        lines: List[Dict[str, Any]] = []
        ambiguous_dates = 0
        detected_opening: Optional[Decimal] = None
        detected_closing: Optional[Decimal] = None

        date_idx = column_mapping.get("date")
        ref_idx = column_mapping.get("reference")
        desc_idx = column_mapping.get("description")
        type_idx = column_mapping.get("document_type")
        dr_idx = column_mapping.get("debit")
        cr_idx = column_mapping.get("credit")
        amt_idx = column_mapping.get("amount")
        drcr_idx = column_mapping.get("dr_cr")
        bal_idx = column_mapping.get("balance")
        tax_idx = column_mapping.get("tax")
        tds_idx = column_mapping.get("tds")

        def cell(row: List[Any], idx: Optional[int]) -> Any:
            if idx is None or idx < 0 or idx >= len(row):
                return ""
            val = row[idx]
            if isinstance(val, str) and val.startswith("__PAGE__:"):
                return ""
            return val

        for r_idx, row in enumerate(rows, start=1):
            page_num = None
            clean_row = list(row)
            if clean_row and isinstance(clean_row[-1], str) and clean_row[-1].startswith("__PAGE__:"):
                try:
                    page_num = int(clean_row[-1].split(":", 1)[1])
                except ValueError:
                    pass
                clean_row = clean_row[:-1]

            raw_dict = {
                (headers[i] if i < len(headers) else f"col_{i}"): (
                    v.isoformat() if isinstance(v, (datetime.date, datetime.datetime)) else str(v)
                )
                for i, v in enumerate(clean_row)
            }

            raw_date_val = cell(clean_row, date_idx)
            txn_date, is_amb = parse_statement_date(raw_date_val, format_hint=date_format_hint)
            if is_amb:
                ambiguous_dates += 1

            ref_str = str(cell(clean_row, ref_idx) or "").strip()
            desc_str = str(cell(clean_row, desc_idx) or "").strip()
            doc_type_raw = str(cell(clean_row, type_idx) or "").strip()

            dr_val, dr_marker = parse_decimal_amount(cell(clean_row, dr_idx))
            cr_val, cr_marker = parse_decimal_amount(cell(clean_row, cr_idx))
            amt_val, amt_marker = parse_decimal_amount(cell(clean_row, amt_idx))
            drcr_val = str(cell(clean_row, drcr_idx) or amt_marker or dr_marker or cr_marker or "").strip().upper()
            if drcr_val.startswith("D"):
                drcr_val = "DR"
            elif drcr_val.startswith("C"):
                drcr_val = "CR"
            else:
                drcr_val = ""

            if dr_idx is None and cr_idx is None and amt_idx is not None:
                if drcr_val == "CR":
                    cr_val = abs(amt_val)
                elif drcr_val == "DR":
                    dr_val = abs(amt_val)
                elif amt_val < 0:
                    cr_val = abs(amt_val)
                else:
                    dr_val = abs(amt_val)

            bal_val = None
            if bal_idx is not None and str(cell(clean_row, bal_idx) or "").strip():
                b_dec, b_mark = parse_decimal_amount(cell(clean_row, bal_idx))
                bal_val = -abs(b_dec) if b_mark == "CR" else b_dec

            tax_val = None
            if tax_idx is not None and str(cell(clean_row, tax_idx) or "").strip():
                tax_val, _ = parse_decimal_amount(cell(clean_row, tax_idx))

            tds_val = None
            if tds_idx is not None and str(cell(clean_row, tds_idx) or "").strip():
                tds_val, _ = parse_decimal_amount(cell(clean_row, tds_idx))

            doc_type = classify_document_type(doc_type_raw, desc_str, ref_str)
            joined_text = f"{desc_str} {ref_str} {doc_type_raw}".lower()

            if "opening balance" in joined_text or "balance b/f" in joined_text:
                if bal_val is not None:
                    detected_opening = bal_val
                elif dr_val > 0:
                    detected_opening = dr_val
                elif cr_val > 0:
                    detected_opening = -cr_val
                continue

            if "closing balance" in joined_text or "balance c/f" in joined_text:
                if bal_val is not None:
                    detected_closing = bal_val
                continue

            is_hdr_ftr = _is_header_or_footer_row([str(c or "") for c in clean_row])
            val_status = "HEADER_FOOTER" if is_hdr_ftr else ("NEEDS_REVIEW" if txn_date is None else "VALID")

            lines.append({
                "row_number": r_idx,
                "page_number": page_num,
                "raw_data": raw_dict,
                "transaction_date": txn_date,
                "raw_date_str": str(raw_date_val or "")[:64],
                "external_reference": ref_str[:120],
                "normalized_reference": normalize_reference(ref_str),
                "description": desc_str,
                "document_type": doc_type,
                "raw_debit": dr_val,
                "raw_credit": cr_val,
                "raw_amount": amt_val if amt_idx is not None else (dr_val - cr_val),
                "raw_dr_cr": drcr_val,
                "running_balance": bal_val,
                "tax_amount": tax_val,
                "tds_amount": tds_val,
                "validation_status": val_status,
                "is_excluded": is_hdr_ftr,
                "parsed_metadata": {"doc_type_raw": doc_type_raw},
            })

        if ambiguous_dates > 0 and not date_format_hint:
            warnings.append(
                f"{ambiguous_dates} date(s) could be DD/MM/YYYY or MM/DD/YYYY; defaulted to DD/MM/YYYY. Please confirm."
            )

        return lines, warnings, detected_opening, detected_closing

    @staticmethod
    def extract_statement_table_from_images(images: List[Tuple[bytes, str]]) -> Dict[str, Any]:
        """
        Uses Gemini Vision OCR to extract tabular statement rows from scanned PDF page images
        or uploaded statement photos (for subscribed accounts).
        """
        import json as _json
        api_key = getattr(settings, "GEMINI_API_KEY", None) or os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            raise UploadValidationError("OCR service is not configured on this server.")

        try:
            from google import genai
            from google.genai import types
            from apps.accounting.services.ocr_service import InvoiceOCRService
        except Exception as exc:
            raise UploadValidationError(f"OCR vision runtime unavailable: {exc}")

        client = genai.Client(api_key=api_key)
        models_to_try = InvoiceOCRService.get_candidate_models("printed")

        prompt = (
            "Extract the complete counterparty ledger / account statement table from these page image(s). "
            "Return STRICT JSON only with keys: "
            "{\"headers\": [\"Date\", \"Particulars\", \"Vch No\", \"Debit\", \"Credit\", \"Balance\"], "
            "\"rows\": [[\"...\"]], \"warnings\": []}. "
            "Preserve exact dates, invoice/voucher numbers, debit/credit amounts, and running balances row by row. "
            "Include Opening Balance and Closing Balance rows if present. Do not invent rows."
        )

        contents: List[Any] = [
            types.Part.from_bytes(data=img_bytes, mime_type=mime_type)
            for img_bytes, mime_type in images
        ]
        contents.append(prompt)

        last_err: Optional[Exception] = None
        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                resp_text = (response.text or "").strip()
                if "```json" in resp_text:
                    resp_text = resp_text.split("```json", 1)[1].split("```", 1)[0].strip()
                elif "```" in resp_text:
                    resp_text = resp_text.split("```", 1)[1].split("```", 1)[0].strip()
                parsed = _json.loads(resp_text)
                headers = [str(h or "").strip()[:120] for h in (parsed.get("headers") or [])[:50]]
                rows = [
                    ["" if c is None else str(c).strip()[:500] for c in r[:50]]
                    for r in (parsed.get("rows") or [])
                    if isinstance(r, list)
                ]
                warnings = [str(w)[:300] for w in (parsed.get("warnings") or [])[:10]]
                if rows or headers:
                    return {"headers": headers, "rows": rows, "warnings": warnings, "model_used": model_name}
            except Exception as exc:
                last_err = exc
                continue

        if last_err:
            raise UploadValidationError(f"Could not extract statement table from image(s): {last_err}")
        return {"headers": [], "rows": [], "warnings": ["No tabular statement rows detected in the uploaded image(s)."]}
