"""Static files for uploaded documents, served with safe headers.

The documents and their Markdown versions are user-uploaded, so they are never
allowed to run script in our origin: files that could (HTML, SVG, XML) are
served as attachments, and Markdown is served as plain text.
"""

from pathlib import Path

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

ATTACHMENT_SUFFIXES = {".html", ".htm", ".svg", ".xhtml", ".xml", ".mhtml"}
PLAIN_TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


class SafeStaticFiles(StaticFiles):
    """Static files that never invite the browser to trust uploaded content."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["X-Content-Type-Options"] = "nosniff"

        suffix = Path(path).suffix.lower()
        if suffix in ATTACHMENT_SUFFIXES:
            filename = Path(path).name.replace('"', "")
            response.headers["Content-Disposition"] = (
                f'attachment; filename="{filename}"'
            )
        elif suffix in PLAIN_TEXT_SUFFIXES:
            response.headers["Content-Type"] = "text/plain; charset=utf-8"
        return response
