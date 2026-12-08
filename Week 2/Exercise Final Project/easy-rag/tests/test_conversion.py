from pathlib import Path

import pytest

from app.services.conversion import (
    SUPPORTED_EXTENSIONS,
    ConversionError,
    convert_to_markdown,
)


def test_markdown_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text("# Title\n\nHello **world**.")

    assert convert_to_markdown(path) == "# Title\n\nHello **world**."


def test_text_file(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("Plain text.")

    assert convert_to_markdown(path) == "Plain text."


def test_html_file_becomes_markdown(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text("<html><body><h1>Hello</h1><p>Page body.</p></body></html>")

    markdown = convert_to_markdown(path)

    assert "# Hello" in markdown
    assert "Page body." in markdown


def test_csv_file_becomes_a_table(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("name,value\nalpha,1\nbeta,2\n")

    markdown = convert_to_markdown(path)

    assert "| name | value |" in markdown
    assert "| alpha | 1 |" in markdown


def test_empty_files_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_text("   \n\n")

    with pytest.raises(ConversionError, match="No text"):
        convert_to_markdown(path)


def test_supported_extensions_cover_the_documented_types() -> None:
    for suffix in (".pdf", ".docx", ".pptx", ".xlsx", ".html", ".txt", ".md", ".csv"):
        assert suffix in SUPPORTED_EXTENSIONS
