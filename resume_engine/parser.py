"""Document parser for PDF, DOC, and DOCX resumes.

Ensures the original resume file is preserved in its exact original state,
computes a cryptographic SHA-256 hash, and extracts full text content.
"""

from __future__ import annotations
import hashlib
import os
import shutil
from pathlib import Path
from typing import Dict, Any, Optional
from pydantic import BaseModel
from pypdf import PdfReader
from docx import Document


class ParsedResumeDocument(BaseModel):
    original_path: str
    stored_path: str
    filename: str
    file_format: str
    file_hash: str
    raw_text: str
    page_count: int = 1
    metadata: Dict[str, Any] = {}


def calculate_file_hash(file_path: Path) -> str:
    """Calculate SHA-256 checksum of a file."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            sha256.update(chunk)
    return sha256.hexdigest()


def normalize_pdf_text(text: str) -> str:
    """Normalize broken linebreaks and stitch fragmented words into coherent sentences."""
    import re
    # Collapse multiple inline spaces
    cleaned = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in cleaned.splitlines()]
    
    rejoined_lines = []
    current_buf = []
    
    for line in lines:
        if not line:
            if current_buf:
                rejoined_lines.append(" ".join(current_buf))
                current_buf = []
            continue
        
        # Check if line looks like a section heading or bullet point
        is_heading = (line.isupper() and len(line.split()) <= 4) or line.startswith(("-", "•", "*", "–"))
        if is_heading:
            if current_buf:
                rejoined_lines.append(" ".join(current_buf))
                current_buf = []
            rejoined_lines.append(line)
        else:
            # If line is short word fragments (often caused by PDF vertical metrics)
            if len(line.split()) <= 3 and not line.endswith((".", ":", ";", "!")):
                current_buf.append(line)
            else:
                if current_buf:
                    current_buf.append(line)
                    rejoined_lines.append(" ".join(current_buf))
                    current_buf = []
                else:
                    rejoined_lines.append(line)
                    
    if current_buf:
        rejoined_lines.append(" ".join(current_buf))
        
    return "\n".join(rejoined_lines).strip()


def extract_text_from_pdf(file_path: Path) -> tuple[str, int, Dict[str, Any]]:
    """Extract plain text and metadata from a PDF file."""
    reader = PdfReader(str(file_path))
    pages_text = []
    for page in reader.pages:
        txt = page.extract_text()
        if txt:
            pages_text.append(normalize_pdf_text(txt))
    raw_text = "\n".join(pages_text).strip()
    page_count = len(reader.pages)
    meta = {}
    if reader.metadata:
        meta = {k.strip("/"): str(v) for k, v in reader.metadata.items() if v}
    return raw_text, page_count, meta


def extract_text_from_docx(file_path: Path) -> tuple[str, int, Dict[str, Any]]:
    """Extract text from a DOCX file including paragraphs and tables."""
    doc = Document(str(file_path))
    text_parts = []
    
    # Paragraphs
    for p in doc.paragraphs:
        if p.text.strip():
            text_parts.append(p.text.strip())
            
    # Tables
    for table in doc.tables:
        for row in table.rows:
            row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_text:
                text_parts.append(" | ".join(row_text))

    raw_text = "\n".join(text_parts).strip()
    return raw_text, 1, {}


def extract_text_from_doc(file_path: Path) -> tuple[str, int, Dict[str, Any]]:
    """Extract text from a legacy .doc file.
    
    Tries docx parser first in case the file is actually an OpenXML docx
    renamed to .doc, then falls back to extracting readable strings.
    """
    try:
        return extract_text_from_docx(file_path)
    except Exception:
        # Fallback: extract printable strings from binary stream
        with open(file_path, "rb") as f:
            content = f.read()
        import re
        # Find printable ASCII and UTF-8 string chunks
        words = re.findall(rb"[\x20-\x7E\t\r\n]{4,}", content)
        extracted = "\n".join(w.decode("latin1", errors="ignore") for w in words)
        return extracted.strip(), 1, {"format": "legacy_doc_raw"}


def parse_and_store_resume(
    file_path: Path,
    storage_dir: Path
) -> ParsedResumeDocument:
    """Safely ingest, verify, and parse an original resume file.
    
    - Computes SHA-256 hash
    - Copies original file to storage_dir/<hash>_<original_name> preserving original
    - Extracts complete raw text based on format
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Resume file not found: {file_path}")

    storage_dir.mkdir(parents=True, exist_ok=True)
    suffix = file_path.suffix.lower()
    if suffix not in [".pdf", ".doc", ".docx"]:
        raise ValueError(f"Unsupported resume format: {suffix}. Supported: .pdf, .doc, .docx")

    file_format = suffix.replace(".", "")
    file_hash = calculate_file_hash(file_path)
    
    # Store with deterministic safe name preserving exact bytes
    safe_dest_name = f"{file_hash[:16]}_{file_path.name}"
    stored_path = storage_dir / safe_dest_name
    
    if not stored_path.exists():
        shutil.copy2(file_path, stored_path)

    # Extract text
    if file_format == "pdf":
        raw_text, page_count, metadata = extract_text_from_pdf(stored_path)
    elif file_format == "docx":
        raw_text, page_count, metadata = extract_text_from_docx(stored_path)
    else:
        raw_text, page_count, metadata = extract_text_from_doc(stored_path)

    return ParsedResumeDocument(
        original_path=str(file_path.resolve()),
        stored_path=str(stored_path.resolve()),
        filename=file_path.name,
        file_format=file_format,
        file_hash=file_hash,
        raw_text=raw_text,
        page_count=page_count,
        metadata=metadata
    )
