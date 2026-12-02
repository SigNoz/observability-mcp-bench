from datetime import UTC, datetime

import pytest

from observability_mcp_bench.config import (
    Client,
    HarnessSettings,
    HTTPConnection,
    URLBuild,
    Variant,
)
from observability_mcp_bench.contracts import RenderedQuestion
from observability_mcp_bench.harness import claude_code
from observability_mcp_bench.harness.normalizer import SessionContext


@pytest.fixture
def variant() -> Variant:
    return Variant(
        id="client-check",
        vendor="probe",
        server=URLBuild(kind="url", url="http://127.0.0.1/mcp"),
        client=Client(binary_path=claude_code.pinned_binary(), version=claude_code.VERSION),
        model="claude-haiku-5-5",
        effort="high",
        harness=HarnessSettings(
            cost_cap_usd=0.75, connection=HTTPConnection(url="http://127.0.0.1/mcp")
        ),
    )


@pytest.fixture
def context(variant: Variant) -> SessionContext:
    return SessionContext(
        id="test-session",
        run_id="test-run",
        question=RenderedQuestion(
            question_id="client-check",
            text="Return the synthetic evidence.",
            windows={},
            reference_queries={},
        ),
        variant=variant,
        started_at=datetime(2026, 10, 27, tzinfo=UTC),
        ended_at=datetime(2026, 10, 27, 0, 1, tzinfo=UTC),
        exit_code=0,
    )
