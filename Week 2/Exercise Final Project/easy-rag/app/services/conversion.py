"""Convert uploaded documents to Markdown with markitdown."""

from pathlib import Path

from markitdown import MarkItDown

SUPPORTED_EXTENSIONS = (
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".txt",
    ".md",
    ".csv",
)


class ConversionError(Exception):
    """The file could not be turned into Markdown text."""


def convert_to_markdown(path: Path) -> str:
    """Return the Markdown text of ``path``.

    Raises:
        ConversionError: when conversion fails or no text is extracted (for
            example a scanned PDF, which would need OCR).
    """
    try:
        result = MarkItDown().convert(str(path))
        text = (getattr(result, "text_content", "") or "").strip()
    except Exception as exc:  # markitdown raises many different errors
        raise ConversionError(
            "The file could not be converted. Is it a valid document?"
        ) from exc

    if not text:
        raise ConversionError(
            "No text could be extracted from this file. Scanned documents need "
            "OCR, which is not supported."
        )
    return text
