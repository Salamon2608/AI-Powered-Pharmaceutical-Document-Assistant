"""Document validation and hybrid text/table/OCR extraction for PDF, DOCX, and TXT files."""

from dataclasses import dataclass  # Lightweight data container for parsed output
import io  # Wraps raw bytes as a file-like stream for python-docx and pdfplumber
from pathlib import Path  # Safe filename & extension extraction
import docx  # python-docx for Word (.docx) parsing
from docx.document import Document as DocxDocument
from docx.oxml.table import CT_Tbl  # Low-level XML tag for Word tables
from docx.oxml.text.paragraph import CT_P  # Low-level XML tag for Word paragraphs
from docx.table import Table
from docx.text.paragraph import Paragraph
import fitz  # PyMuPDF for digital PDF extraction & page PNG rendering
import pdfplumber  # Structured table extraction for digital PDFs

from app.config import Settings
from app.services.ai_service import AIServiceError, extract_text_from_image

# Only these three document extensions are accepted
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".docx"}
MIN_DIGITAL_CHARS_PER_PAGE = 40  # Pages below this threshold trigger Vision OCR


class DocumentValidationError(Exception):
    """Raised when an uploaded file fails format, size, or content checks."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ParsedDocument:
    """Structured result returned after validating and extracting a document."""

    filename: str
    file_type: str
    text: str
    char_count: int
    page_count: int | None
    ocr_used: bool = False


def parse_document(
    filename: str,
    content: bytes,
    max_size_bytes: int,
    settings: Settings | None = None,
) -> ParsedDocument:
    """Validate and extract text/tables from a PDF, DOCX, or TXT upload."""
    safe_name = Path(filename or "").name.strip()  # Strip any directory path
    if not safe_name:
        raise DocumentValidationError("Filename is missing.")

    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '{ext or 'unknown'}'. Please upload a PDF, DOCX, or TXT file."
        )

    if not content:
        raise DocumentValidationError("The uploaded file is empty.")

    if len(content) > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise DocumentValidationError(
            f"File exceeds the maximum allowed size of {max_mb} MB.",
            status_code=413,
        )

    ocr_used = False
    if ext == ".pdf":
        text, page_count, ocr_used = _extract_pdf_text(content, settings=settings)
        file_type = "pdf"
    elif ext == ".docx":
        text = _extract_docx_text(content)
        page_count = None
        file_type = "docx"
    else:
        text = _extract_txt_text(content)
        page_count = None
        file_type = "txt"

    cleaned = text.strip()
    if not cleaned:
        raise DocumentValidationError(
            "No readable text could be extracted from the document. "
            "If this is a scanned PDF, please check your AI key or upload a clearer file."
        )

    return ParsedDocument(
        filename=safe_name,
        file_type=file_type,
        text=cleaned,
        char_count=len(cleaned),
        page_count=page_count,
        ocr_used=ocr_used,
    )


def _extract_pdf_tables_by_page(content: bytes) -> dict[int, list[str]]:
    """Use pdfplumber to extract structured pipe-delimited tables from digital PDF pages."""
    tables_by_page: dict[int, list[str]] = {}
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page_idx, page in enumerate(pdf.pages):
                raw_tables = page.extract_tables() or []
                formatted_tables: list[str] = []
                for table in raw_tables:
                    rows: list[str] = []
                    for row in table:
                        cells = [" ".join((c or "").split()) for c in row]
                        if any(cells):
                            rows.append(" | ".join(cells))
                    if rows:
                        formatted_tables.append("\n".join(rows))
                if formatted_tables:
                    tables_by_page[page_idx] = formatted_tables
    except Exception:
        # Fall back gracefully to PyMuPDF plain text if pdfplumber fails on unusual PDFs
        return {}
    return tables_by_page


def _extract_pdf_text(
    content: bytes, settings: Settings | None = None
) -> tuple[str, int, bool]:
    """Hybrid PDF extraction: PyMuPDF + pdfplumber tables + Vision OCR on scanned pages."""
    try:
        tables_by_page = _extract_pdf_tables_by_page(content)
        ocr_used = False
        ocr_pages_count = 0
        max_ocr_pages = settings.max_ocr_pages if settings else 15

        with fitz.open(stream=content, filetype="pdf") as doc:
            page_count = len(doc)
            if page_count == 0:
                raise DocumentValidationError("The PDF file contains no pages.")

            pages_out: list[str] = []
            for idx, page in enumerate(doc):
                digital_text = page.get_text("text").strip()
                page_tables = tables_by_page.get(idx, [])

                if len(digital_text) >= MIN_DIGITAL_CHARS_PER_PAGE:
                    if page_tables:
                        tables_block = "\n\n".join(
                            f"[Extracted Table]\n{t}" for t in page_tables
                        )
                        pages_out.append(f"{digital_text}\n\n{tables_block}")
                    else:
                        pages_out.append(digital_text)
                    continue

                # Low-text / scanned page -> render PNG at 200 DPI and run Vision OCR
                if (
                    settings is not None
                    and settings.is_ai_configured
                    and ocr_pages_count < max_ocr_pages
                ):
                    png_bytes = page.get_pixmap(dpi=200).tobytes("png")
                    try:
                        ocr_text = extract_text_from_image(
                            settings=settings,
                            image_bytes=png_bytes,
                            page_num=idx + 1,
                        )
                    except AIServiceError as exc:
                        raise DocumentValidationError(
                            exc.message, status_code=exc.status_code
                        ) from exc

                    ocr_pages_count += 1
                    if ocr_text:
                        ocr_used = True
                        combined_page = (
                            f"{digital_text}\n{ocr_text}".strip()
                            if digital_text
                            else ocr_text
                        )
                        pages_out.append(combined_page)
                    elif digital_text:
                        pages_out.append(digital_text)
                elif digital_text:
                    pages_out.append(digital_text)

            combined = "\n\n".join(p for p in pages_out if p)
            return combined, page_count, ocr_used
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(
            "Could not parse the PDF file. Please ensure it is a valid, unencrypted PDF."
        ) from exc


def _extract_docx_text(content: bytes) -> str:
    """Extract paragraphs and tables in document order from DOCX bytes."""
    try:
        doc: DocxDocument = docx.Document(io.BytesIO(content))
        blocks: list[str] = []
        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                text = Paragraph(child, doc).text.strip()
                if text:
                    blocks.append(text)
            elif isinstance(child, CT_Tbl):
                table = Table(child, doc)
                for row in table.rows:
                    cells = [" ".join(cell.text.split()) for cell in row.cells]
                    if any(cells):
                        blocks.append(" | ".join(cells))
        return "\n".join(blocks)
    except Exception as exc:
        raise DocumentValidationError(
            "Could not parse the DOCX file. Please ensure it is a valid Word (.docx) document."
        ) from exc


def _extract_txt_text(content: bytes) -> str:
    """Decode plain-text bytes with UTF-8 fallback to Windows-1252 and latin-1."""
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentValidationError("Could not decode the text file as readable text.")
