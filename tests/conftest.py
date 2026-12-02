from pathlib import Path

import pytest

from observability_mcp_bench.contracts import Question
from observability_mcp_bench.questions import load_question


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--live", action="store_true", help="run paid Claude Code client checks")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--live"):
        for item in items:
            if "live" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="requires --live; makes real model calls"))


@pytest.fixture
def question() -> Question:
    return load_question(Path(__file__).parents[1] / "examples/question.yaml")
