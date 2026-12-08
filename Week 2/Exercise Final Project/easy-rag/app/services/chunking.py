"""Split a Markdown document into chunks (no framework: chunking is a loop)."""

import re
from dataclasses import dataclass

STRATEGIES = ("chars", "sections")
MIN_SIZE = 100
MAX_HEADING_LEVEL = 6

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass(frozen=True)
class Chunk:
    """One piece of a document, ready to be embedded."""

    text: str


def _validate(size: int, overlap: int, heading_level: int) -> None:
    if size < MIN_SIZE:
        raise ValueError(f"size must be at least {MIN_SIZE} characters")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be between 0 and size - 1")
    if not 1 <= heading_level <= MAX_HEADING_LEVEL:
        raise ValueError(f"heading_level must be between 1 and {MAX_HEADING_LEVEL}")


def _chars(text: str, size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = 0
    step = size - overlap
    while start < len(text):
        piece = text[start : start + size]
        if piece.strip():
            chunks.append(Chunk(piece))
        if start + size >= len(text):
            break
        start += step
    return chunks


def _split_sections(text: str, heading_level: int) -> list[str]:
    """Split at headings of ``heading_level`` or shallower, keeping the heading."""
    sections: list[str] = []
    current: list[str] = []

    for line in text.splitlines(keepends=True):
        match = _HEADING.match(line.strip())
        if match and len(match.group(1)) <= heading_level:
            if "".join(current).strip():
                sections.append("".join(current))
            current = [line]
        else:
            current.append(line)

    if "".join(current).strip():
        sections.append("".join(current))
    return sections


def chunk_markdown(
    text: str,
    strategy: str,
    size: int,
    overlap: int,
    heading_level: int,
) -> list[Chunk]:
    """Return the chunks of ``text``.

    ``chars`` is a sliding window of ``size`` characters sharing ``overlap``.
    ``sections`` cuts at headings of ``heading_level`` or shallower; a section
    larger than four times ``size`` is sub-split with the ``chars`` strategy.

    Raises:
        ValueError: when the strategy or the parameters are invalid.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {list(STRATEGIES)}")
    _validate(size, overlap, heading_level)

    normalized = text.replace("\r\n", "\n")
    if strategy == "chars":
        return _chars(normalized, size, overlap)

    chunks: list[Chunk] = []
    for section in _split_sections(normalized, heading_level):
        if len(section) > size * 4:
            chunks.extend(_chars(section, size, overlap))
        else:
            chunks.append(Chunk(section.strip()))
    return [chunk for chunk in chunks if chunk.text.strip()]
