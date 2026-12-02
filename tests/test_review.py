import http.client
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench import review

EMPTY = {"format": review.FORMAT, "revision": 0, "notes": {}}


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    page = tmp_path / "report.html"
    page.write_text("<html>report</html>")
    notes = review.notes_path(page)
    httpd = review.server(page, notes)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1], notes
    httpd.shutdown()
    httpd.server_close()


def call(
    port: int, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None
) -> tuple[int, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request(
        method,
        path,
        body=None if body is None else json.dumps(body),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response.status, data if path == "/" else json.loads(data)


def test_the_review_server_serves_the_report_and_saves_notes_privately(
    served: tuple[int, Path],
) -> None:
    port, notes = served
    assert call(port, "GET", "/") == (200, b"<html>report</html>")
    status, doc = call(port, "GET", "/review")
    assert (status, doc) == (200, EMPTY) and notes.name == "report.review.json"
    doc["notes"]["question/q"] = {"question": "q", "target": "question", "status": "fix"}
    status, saved = call(port, "PUT", "/review", doc)
    assert status == 200 and saved["revision"] == 1
    assert notes.stat().st_mode & 0o777 == 0o600
    assert json.loads(notes.read_text())["notes"] == doc["notes"]
    # A save from an older revision, such as a second tab's, is refused and the file kept.
    status, current = call(port, "PUT", "/review", {**doc, "notes": {}})
    assert status == 409 and current["notes"] == doc["notes"]
    assert json.loads(notes.read_text())["revision"] == 1


def test_the_review_server_refuses_other_sites_and_anything_but_notes(
    served: tuple[int, Path], tmp_path: Path
) -> None:
    port, notes = served
    assert call(port, "GET", "/review", headers={"Host": "rebound.example"})[0] == 403
    assert call(port, "PUT", "/review", EMPTY, {"Origin": "http://other.example"})[0] == 403
    assert call(port, "PUT", "/review", {"notes": {}})[0] == 400
    assert not notes.exists()
    broken = tmp_path / "broken.review.json"
    broken.write_text('{"notes": []}')
    with pytest.raises(ValueError, match="not a review file"):
        review.server(tmp_path / "report.html", broken)
