"""Document validation and text extraction for PDF, DOCX, and TXT files."""

from dataclasses import dataclass  # Lightweight data container for parsed output
import io  # Wraps raw bytes as a file-like stream for python-docx
from pathlib import Path  # Safe filename & extension extraction
import docx  # python-docx for Word (.docx) parsing
from docx.document import Document as DocxDocument
from docx.oxml.table import CT_Tbl  # Low-level XML tag for Word tables
from docx.oxml.text.paragraph import CT_P  # Low-level XML tag for Word paragraphs
from docx.table import Table
from docx.text.paragraph import Paragraph
import fitz  # PyMuPDF for PDF text extraction

# Only these three document extensions are accepted
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".docx"}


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


def parse_document(
    filename: str, content: bytes, max_size_bytes: int
) -> ParsedDocument:
    """Validate and extract text from a PDF, DOCX, or TXT upload."""
    safe_name = Path(filename or "").name.strip()  # Strip any directory path
    if not safe_name:
        raise DocumentValidationError("Filename is missing.")

    ext = Path(safe_name).suffix.lower()  # Extract lowercase extension (e.g. ".pdf")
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
            status_code=413,  # 413 Payload Too Large
        )

    # Dispatch extraction based on file extension
    if ext == ".pdf":
        text, page_count = _extract_pdf_text(content)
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
        # Reject whitespace-only TXT files or scanned image-only PDFs
        raise DocumentValidationError(
            "No readable text could be extracted from the document. "
            "If this is a scanned PDF, please upload a text-based PDF, DOCX, or TXT file."
        )

    return ParsedDocument(
        filename=safe_name,
        file_type=file_type,
        text=cleaned,
        char_count=len(cleaned),
        page_count=page_count,
    )


def _extract_pdf_text(content: bytes) -> tuple[str, int]:
    """Extract text page-by-page from PDF bytes using PyMuPDF."""
    try:
        with fitz.open(stream=content, filetype="pdf") as doc:
            page_count = len(doc)
            if page_count == 0:
                raise DocumentValidationError("The PDF file contains no pages.")
            # Extract text from each page and join non-empty pages
            pages = [page.get_text("text").strip() for page in doc]
            combined = "\n\n".join(p for p in pages if p)
            return combined, page_count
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
        # Iterate body XML children so headings, paragraphs, and tables stay in order
        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                text = Paragraph(child, doc).text.strip()
                if text:
                    blocks.append(text)
            elif isinstance(child, CT_Tbl):
                table = Table(child, doc)
                for row in table.rows:
                    # Normalize cell whitespace and join columns with " | "
                    cells = [
                        " ".join(cell.text.split()) for cell in row.cells
                    ]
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
