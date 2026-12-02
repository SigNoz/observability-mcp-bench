import json
from pathlib import Path

import pytest

from .request_capture import inspect_capture


@pytest.mark.parametrize(
    "defect", ["truncated", "withheld", "missing_system", "missing_request", "missing_turn"]
)
def test_request_inspection_rejects_incomplete_or_withheld_capture(
    tmp_path: Path, defect: str
) -> None:
    request = tmp_path / "probe.request.json"
    request.write_text(
        json.dumps(
            {
                "system": [{"type": "text", "text": "system"}],
                "messages": [{"role": "user", "content": "probe"}],
            }
        )
    )
    (tmp_path / "probe.response.json").write_text(json.dumps({"id": "msg_probe"}))
    (tmp_path / "index.jsonl").write_text(
        json.dumps(
            {
                "request_file": request.name,
                "response_file": "probe.response.json",
                "message_id": "msg_probe",
            }
        )
        + "\n"
    )
    message_ids = {"msg_probe"}
    assert inspect_capture(tmp_path, message_ids=message_ids)
    if defect == "truncated":
        request.write_text('{"system": [], "messages": [')
    elif defect == "withheld":
        request.write_text(
            json.dumps({"system": ["[account memory text not recorded]"], "messages": ["probe"]})
        )
    elif defect == "missing_system":
        request.write_text(json.dumps({"messages": ["probe"]}))
    elif defect == "missing_request":
        request.unlink()
    else:
        message_ids.add("msg_unlogged_turn")
    with pytest.raises((AssertionError, json.JSONDecodeError)):
        inspect_capture(tmp_path, message_ids=message_ids)
