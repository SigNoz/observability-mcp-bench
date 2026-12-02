from __future__ import annotations

import json
from pathlib import Path


def inspect_capture(directory: Path, *, message_ids: set[str]) -> tuple[str, ...]:
    requests = {p.resolve(): p.read_text() for p in directory.glob("*.request.json")}
    assert requests, "pinned client did not produce request bodies for inspection"
    for text in requests.values():
        assert not any(
            marker in text
            for marker in (
                "not_recorded",
                "body_withheld",
                "account memory text not recorded",
                "<not recorded:",
                "chars; not recorded>",
            )
        ), "client withheld request content; isolation cannot be verified"
        body = json.loads(text)
        assert isinstance(body, dict), "request body is not an object"
        assert isinstance(body.get("system"), list) and body["system"], "missing system prompt"
        assert isinstance(body.get("messages"), list) and body["messages"], "missing messages"

    def capture_file(value: str) -> Path:
        path = Path(value)
        path = path if path.is_absolute() else directory / path
        assert path.resolve().parent == directory.resolve(), "capture reference leaves directory"
        return path.resolve()

    entries = [json.loads(line) for line in (directory / "index.jsonl").read_text().splitlines()]
    assert entries, "missing capture index entries"
    indexed_ids = set()
    for entry in entries:
        assert capture_file(entry["request_file"]) in requests, "indexed request is missing"
        response = json.loads(capture_file(entry["response_file"]).read_text())
        assert response["id"] == entry["message_id"], "indexed response ID differs"
        indexed_ids.add(entry["message_id"])
    assert message_ids, "no model responses to correlate with capture"
    assert message_ids <= indexed_ids, "a transcript response has no captured request"
    return tuple(requests.values())
