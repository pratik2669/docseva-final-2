from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from django.conf import settings


DATE_PATTERNS = [
    re.compile(r"\b(20\d{2}|19\d{2})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])\b"),
    re.compile(r"\b(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|1[0-2])[-/.]((?:20|19)\d{2})\b"),
]

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def extract_document_metadata(uploaded_file) -> dict:
    name = Path(uploaded_file.name).name
    ext = Path(name).suffix.lower()
    text = _extract_text(uploaded_file, ext)
    combined = f"{name}\n{text}"

    dates = _find_dates(combined)
    category = _guess_category(combined, ext)
    source = _guess_source(combined)

    return {
        "title": _guess_title(name, text),
        "category": category,
        "source": source,
        "date": dates[0].isoformat() if dates else "",
        "expiry_date": _guess_expiry_date(combined, dates),
        "extracted_text_preview": _preview(text),
        "confidence_note": _confidence_note(ext, text),
    }


def _extract_text(uploaded_file, ext: str) -> str:
    if not getattr(settings, "ENABLE_DOCUMENT_TEXT_EXTRACTION", False):
        return ""
    uploaded_file.seek(0)
    data = uploaded_file.read()
    uploaded_file.seek(0)

    if ext == ".txt":
        return _decode_text(data)
    if ext == ".docx":
        return _extract_docx_text(data)
    if ext == ".pdf":
        return _extract_pdf_text(data) or _decode_text(data)
    if ext in {".jpg", ".jpeg", ".png"}:
        return _extract_image_text(data, ext)
    return ""


def _decode_text(data: bytes) -> str:
    text = data.decode("utf-8", errors="ignore")
    return re.sub(r"\s+", " ", text).strip()


def _extract_docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            xml = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile):
        return ""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return ""
    parts = [node.text for node in root.iter() if node.text]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def _extract_pdf_text(data: bytes) -> str:
    if not shutil.which("pdftotext"):
        return ""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as source:
        source.write(data)
        source.flush()
        try:
            result = subprocess.run(
                ["pdftotext", "-layout", source.name, "-"],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ""
    if result.returncode != 0:
        return ""
    return re.sub(r"\s+", " ", result.stdout.decode("utf-8", errors="ignore")).strip()


def _extract_image_text(data: bytes, ext: str) -> str:
    if not shutil.which("tesseract"):
        return ""
    with tempfile.NamedTemporaryFile(suffix=ext) as source:
        source.write(data)
        source.flush()
        try:
            result = subprocess.run(
                ["tesseract", source.name, "stdout"],
                capture_output=True,
                check=False,
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            return ""
    if result.returncode != 0:
        return ""
    return re.sub(r"\s+", " ", result.stdout.decode("utf-8", errors="ignore")).strip()


def _guess_title(filename: str, text: str) -> str:
    for line in re.split(r"[\r\n.]", text):
        cleaned = re.sub(r"\s+", " ", line).strip(" -_:")
        if 3 <= len(cleaned) <= 80 and not re.fullmatch(r"[\W\d_]+", cleaned):
            return cleaned[:80]
    stem = Path(filename).stem.replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", stem).strip().title()[:80] or "Uploaded Document"


def _guess_category(content: str, ext: str) -> str:
    lower = content.lower()
    if any(word in lower for word in ["prescription", "rx", "dosage", "tablet", "capsule"]):
        return "prescription"
    if any(word in lower for word in ["xray", "x-ray", "mri", "ct scan", "ultrasound", "scan"]):
        return "imaging"
    if any(word in lower for word in ["lab", "blood", "urine", "pathology", "hemoglobin", "glucose"]):
        return "lab"
    if any(word in lower for word in ["passport", "aadhaar", "aadhar", "pan card", "license", "licence", "id"]):
        return "id"
    if ext in {".jpg", ".jpeg", ".png"}:
        return "id"
    return "other"


def _guess_source(content: str) -> str:
    for pattern in [
        r"(?:hospital|clinic|laboratory|lab|issued by|source)[:\s-]+([A-Za-z0-9 &.,'-]{3,80})",
        r"([A-Za-z0-9 &.'-]{3,80})(?: hospital| clinic| laboratory| diagnostics)",
    ]:
        match = re.search(pattern, content, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip(" .,-")[:80]
    return ""


def _find_dates(content: str) -> list[date]:
    found = []
    for match in DATE_PATTERNS[0].finditer(content):
        found.append(_safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3))))
    for match in DATE_PATTERNS[1].finditer(content):
        found.append(_safe_date(int(match.group(3)), int(match.group(2)), int(match.group(1))))

    month_pattern = re.compile(
        r"\b(0?[1-9]|[12]\d|3[01])\s+("
        + "|".join(MONTHS)
        + r")\s+((?:20|19)\d{2})\b",
        flags=re.IGNORECASE,
    )
    for match in month_pattern.finditer(content):
        found.append(_safe_date(int(match.group(3)), MONTHS[match.group(2).lower()], int(match.group(1))))

    unique = []
    for item in found:
        if item and item not in unique:
            unique.append(item)
    return sorted(unique)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _guess_expiry_date(content: str, dates: list[date]) -> str:
    if not dates:
        return ""
    lower = content.lower()
    if any(word in lower for word in ["expiry", "expires", "valid till", "valid until", "renewal"]):
        return max(dates).isoformat()
    return ""


def _preview(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:700]


def _confidence_note(ext: str, text: str) -> str:
    if text:
        return "Metadata was extracted from readable document text. Please confirm each field before saving."
    if ext in {".jpg", ".jpeg", ".png"}:
        return "Image OCR did not return readable text, so metadata was inferred from the filename. Please confirm before saving."
    return "Readable text was limited, so metadata was inferred from the filename and file type. Please confirm before saving."
