.PHONY: check

check:
	uv sync --locked
	uv run --locked observability-mcp-bench install-claude-code
	uv run --locked ruff check
	uv run --locked ruff format --check src tests
	uv run --locked mypy
	uv run --locked pytest
	uv run --locked observability-mcp-bench comparison --check
	git diff --check
