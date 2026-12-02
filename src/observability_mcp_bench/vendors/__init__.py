"""Vendor adapters: each translates the benchmark's neutral setup into one vendor's API."""

# Signals a vendor doesn't store, by the MCP server name its sessions use. A question whose
# reference queries read one is marked not applicable to that vendor but still scored: someone
# asking that vendor couldn't answer it either, so it counts as asked.
MISSING_SIGNALS: dict[str, frozenset[str]] = {"sentry": frozenset({"metric"})}
