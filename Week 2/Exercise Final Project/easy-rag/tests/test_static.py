from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def build_client(data_dir: Path) -> TestClient:
    settings = Settings(_env_file=None, data_dir=data_dir)
    return TestClient(create_app(settings))


def test_markdown_is_served_as_plain_text(tmp_path: Path) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "notes.md").write_text("# Title\n\nBody.")

    response = build_client(tmp_path).get("/static/notes.md")

    assert response.status_code == 200
    assert response.text == "# Title\n\nBody."
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_html_and_svg_are_downloaded_not_rendered(tmp_path: Path) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "page.html").write_text("<script>alert(1)</script>")
    (static / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")

    client = build_client(tmp_path)

    for name in ("page.html", "logo.svg"):
        response = client.get(f"/static/{name}")
        assert response.status_code == 200
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-disposition"].startswith("attachment;")


def test_other_files_keep_their_type(tmp_path: Path) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "data.txt").write_text("hello")

    response = build_client(tmp_path).get("/static/data.txt")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert "content-disposition" not in response.headers


def test_missing_file_is_404(tmp_path: Path) -> None:
    (tmp_path / "static").mkdir()

    assert build_client(tmp_path).get("/static/nope.md").status_code == 404


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("top secret")
    (tmp_path / "static").mkdir()
    client = build_client(tmp_path)

    for path in ("/static/%2e%2e/secret.txt", "/static/../secret.txt"):
        response = client.get(path)
        assert response.status_code == 404
        assert "top secret" not in response.text


def test_building_the_app_does_not_create_folders(tmp_path: Path) -> None:
    data = tmp_path / "data"

    build_client(data)

    assert not data.exists()
