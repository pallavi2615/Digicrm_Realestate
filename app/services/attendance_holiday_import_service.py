"""Parsing and validation helpers for annual attendance holiday imports.

This module does not write to the database. It converts pasted text, TXT files,
or text-based PDFs into a preview that an Admin can review before creating and
publishing a holiday batch.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ENTRIES = 500
MAX_LINE_LENGTH = 500
DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
)


def _parse_date(value: str) -> Optional[date]:
    value = value.strip().strip("[]()")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _split_line(line: str) -> Optional[Tuple[str, str]]:
    """Return (date_text, holiday_name) for common pasted and PDF table formats."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None

    # Remove simple list numbering/bullets and normalize PDF table spacing.
    line = re.sub(r"^\s*(?:[-*•▪]|\d+[.)])\s*", "", line)
    line = re.sub(r"[\u00a0\u2007\u202f]", " ", line)
    line = re.sub(r"\s+", " ", line).strip()

    date_pattern = (
        r"(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|"
        r"\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4})"
    )

    # Date first with a delimiter: 26-01-2027, Republic Day.
    match = re.match(rf"^({date_pattern})\s*[,;|\t]\s*(.+)$", line)
    if match:
        return match.group(1), match.group(2).strip()

    # Name first with a delimiter: Republic Day - 26 January 2027.
    match = re.match(rf"^(.+?)\s*(?:\s+-\s+|\s*:\s*)\s*({date_pattern})$", line)
    if match:
        return match.group(2).strip(), match.group(1).strip()

    # Date first in a PDF/text table with spaces instead of delimiters.
    match = re.match(rf"^({date_pattern})\s+(.+)$", line)
    if match:
        return match.group(1), match.group(2).strip()

    # Name first in a PDF/text table: Republic Day 26 January 2027.
    match = re.match(rf"^(.+?)\s+({date_pattern})$", line)
    if match:
        return match.group(2).strip(), match.group(1).strip()

    return None


def parse_holiday_text(
    text: str,
    *,
    expected_year: Optional[int] = None,
) -> Dict[str, Any]:
    """Parse a plain-text holiday list into valid rows and line-level errors.

    Accepted examples:
      26-01-2027, Republic Day
      2027-01-26 | Republic Day
      Republic Day - 26-01-2027
      15 August 2027, Independence Day
      January 26 2027 Republic Day
      Republic Day 26 January 2027
    """
    if not isinstance(text, str) or not text.strip():
        return {
            "total_lines": 0,
            "valid_count": 0,
            "error_count": 0,
            "holidays": [],
            "errors": [{"line": 0, "value": "", "error": "No holiday text was supplied."}],
        }

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    holidays: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    seen_dates: Dict[str, int] = {}

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if len(line) > MAX_LINE_LENGTH:
            errors.append({
                "line": line_number,
                "value": line[:MAX_LINE_LENGTH],
                "error": f"Line exceeds {MAX_LINE_LENGTH} characters.",
            })
            continue

        parts = _split_line(line)
        if not parts:
            errors.append({
                "line": line_number,
                "value": line,
                "error": "Could not identify both a holiday date and name. Use 'DD-MM-YYYY, Holiday name'.",
            })
            continue

        date_text, name = parts
        holiday_date = _parse_date(date_text)
        if holiday_date is None:
            errors.append({
                "line": line_number,
                "value": line,
                "error": f"Unsupported or invalid date: {date_text}.",
            })
            continue

        name = name.strip(" \t,;|")
        if not name:
            errors.append({
                "line": line_number,
                "value": line,
                "error": "Holiday name is missing.",
            })
            continue
        if len(name) > 150:
            errors.append({
                "line": line_number,
                "value": line,
                "error": "Holiday name cannot exceed 150 characters.",
            })
            continue
        if expected_year is not None and holiday_date.year != expected_year:
            errors.append({
                "line": line_number,
                "value": line,
                "error": f"Date is outside the selected year {expected_year}.",
            })
            continue

        date_key = holiday_date.isoformat()
        if date_key in seen_dates:
            errors.append({
                "line": line_number,
                "value": line,
                "error": f"Duplicate date; it already appears on line {seen_dates[date_key]}.",
            })
            continue

        seen_dates[date_key] = line_number
        holidays.append({
            "name": name,
            "holiday_date": date_key,
            "scope": "tenant",
            "branch_reference": None,
            "is_optional": False,
            "source_line": line_number,
        })

        if len(holidays) > MAX_IMPORT_ENTRIES:
            holidays.pop()
            errors.append({
                "line": line_number,
                "value": line,
                "error": f"A single import cannot exceed {MAX_IMPORT_ENTRIES} holidays.",
            })
            break

    return {
        "total_lines": sum(1 for line in lines if line.strip() and not line.strip().startswith("#")),
        "valid_count": len(holidays),
        "error_count": len(errors),
        "holidays": holidays,
        "errors": errors,
    }


def extract_text_file(
    filename: str,
    content: bytes,
) -> str:
    """Decode TXT or extract text from a text-based PDF upload."""
    if not isinstance(content, bytes) or not content:
        raise ValueError("The uploaded file is empty.")
    if len(content) > MAX_IMPORT_BYTES:
        raise ValueError("The uploaded file exceeds the 5 MB size limit.")

    extension = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()

    if extension in ("txt", "csv"):
        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                return content.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise ValueError("The text file encoding is not supported. Save it as UTF-8.") from exc

    if extension == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError(
                "PDF import requires the 'pypdf' package. Install it in the backend environment before using PDF uploads."
            ) from exc

        try:
            reader = PdfReader(io.BytesIO(content))
            if getattr(reader, "is_encrypted", False):
                raise ValueError("Password-protected PDFs are not supported.")
            pages = []
            for page in reader.pages[:100]:
                pages.append(page.extract_text() or "")
            extracted = "\n".join(pages).strip()
            if not extracted:
                raise ValueError(
                    "No selectable text was found in this PDF. Scanned/image-only PDFs need OCR and are not supported by this import."
                )
            return extracted
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The PDF could not be read. Check that it is a valid, text-based PDF.") from exc

    raise ValueError("Only TXT, CSV, and PDF files are supported.")
