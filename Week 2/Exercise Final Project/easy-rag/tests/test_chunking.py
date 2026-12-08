import pytest

from app.services.chunking import chunk_markdown

TEXT = "0123456789" * 26  # 260 characters


def test_chars_sliding_window_with_overlap() -> None:
    chunks = chunk_markdown(TEXT, "chars", 100, 10, 2)

    assert [chunk.text for chunk in chunks] == [
        TEXT[0:100],
        TEXT[90:190],
        TEXT[180:260],
    ]


def test_chars_without_overlap() -> None:
    chunks = chunk_markdown(TEXT, "chars", 100, 0, 2)

    assert [chunk.text for chunk in chunks] == [
        TEXT[0:100],
        TEXT[100:200],
        TEXT[200:260],
    ]


def test_chars_skips_blank_chunks() -> None:
    text = "a" * 100 + " " * 100 + "b" * 100

    chunks = chunk_markdown(text, "chars", 100, 0, 2)

    assert [chunk.text for chunk in chunks] == ["a" * 100, "b" * 100]


def test_chars_normalises_windows_line_endings() -> None:
    chunks = chunk_markdown("one\r\ntwo", "chars", 100, 10, 2)

    assert chunks[0].text == "one\ntwo"


def test_blank_text_has_no_chunks() -> None:
    assert chunk_markdown("  \n\n \t", "chars", 800, 100, 2) == []


def test_sections_cut_at_headings() -> None:
    markdown = "intro\n\n# One\n\nA\n\n## Two\n\nB\n\n### Three\n\nC"

    chunks = chunk_markdown(markdown, "sections", 800, 100, 2)
    texts = [chunk.text for chunk in chunks]

    assert texts[0] == "intro"
    assert texts[1].startswith("# One")
    assert texts[1].rstrip().endswith("A")
    assert texts[2].startswith("## Two")
    assert "### Three" in texts[2]
    assert len(texts) == 3


def test_sections_without_headings_is_one_chunk() -> None:
    chunks = chunk_markdown("Just a paragraph.", "sections", 800, 100, 2)

    assert [chunk.text for chunk in chunks] == ["Just a paragraph."]


def test_oversized_sections_are_sub_split() -> None:
    markdown = "# Big\n\n" + ("word " * 200)

    chunks = chunk_markdown(markdown, "sections", 100, 10, 1)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 100 for chunk in chunks)
    assert chunks[0].text.startswith("# Big")


@pytest.mark.parametrize(
    ("strategy", "size", "overlap", "level"),
    [
        ("words", 800, 100, 2),
        ("chars", 50, 10, 2),
        ("chars", 800, 800, 2),
        ("chars", 800, -1, 2),
        ("sections", 800, 100, 0),
        ("sections", 800, 100, 7),
    ],
)
def test_invalid_parameters_raise(
    strategy: str, size: int, overlap: int, level: int
) -> None:
    with pytest.raises(ValueError):
        chunk_markdown("text", strategy, size, overlap, level)
