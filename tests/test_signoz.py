import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from observability_mcp_bench.alerts import load_alert_rules
from observability_mcp_bench.vendors import signoz

ROOT = Path(__file__).parents[1]
# The tools/list of the MCP build the SigNoz run used, names and annotations.
LISTED = json.loads((ROOT / "tests/fixtures/signoz-tools.json").read_text())["tools"]
# v0.1.0's, from its official Linux/arm64 release binary (the digest the signoz-v0.117.0-20261124b
# pin set records) run against a stand-in URL, annotations included.
V0_1_0 = json.loads((ROOT / "tests/fixtures/signoz-tools-v0.1.0.json").read_text())["tools"]
V0_117_RUN = ROOT / "runs/signoz-v0.117-2026-11-24"


def tool(name: str, read_only: bool) -> dict[str, Any]:
    return {"name": name, "annotations": {"readOnlyHint": read_only}}


def test_excluded_tools_are_every_tool_the_server_does_not_mark_read_only() -> None:
    excluded = signoz.excluded_tools(LISTED)
    writes = sorted(t["name"] for t in LISTED if not t["annotations"]["readOnlyHint"])
    assert excluded == writes == sorted(signoz.EXCLUDED_TOOLS) and len(writes) == 15
    # The rest, the reads and the docs, stay with the sessions.
    assert len(LISTED) - len(excluded) == 33


def test_the_feedback_tool_is_excluded_and_the_service_map_kept() -> None:
    excluded = signoz.excluded_tools(LISTED)
    # Annotated as a create; it sends the agent's message to SigNoz's team.
    assert "signoz_submit_feedback" in excluded
    assert "signoz_get_service_map" not in excluded
    # Named, it stays excluded even if a build marked it read-only.
    relabelled = [
        *(t for t in LISTED if t["name"] != "signoz_submit_feedback"),
        tool("signoz_submit_feedback", True),
    ]
    assert "signoz_submit_feedback" in signoz.excluded_tools(relabelled)
    # A tool without annotations is not known to be read-only.
    assert signoz.excluded_tools([{"name": "signoz_new_tool"}]) == ["signoz_new_tool"]


# The five rules of environment/alerts.yaml as SigNoz v0.151.0 returned them through
# signoz_get_alert: the payload sent, with SigNoz's empty defaults and own keys.
READBACK = json.loads((ROOT / "tests/fixtures/signoz-v0.151.0-rules-readback.json").read_text())
RULES = load_alert_rules(ROOT / "environment/alerts.yaml")


def sent_and_got(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    rule = next(r for r in RULES.rules if r.name == name)
    return signoz.rule_payload(rule, RULES.evaluation), copy.deepcopy(READBACK[name])


@pytest.mark.parametrize("name", sorted(READBACK))
def test_each_rule_read_back_from_v0_151_0_matches_what_was_sent(name: str) -> None:
    assert signoz.readback_differences(*sent_and_got(name)) == []


def test_a_read_back_in_equivalent_forms_matches() -> None:
    sent, got = sent_and_got("Product catalog latency high")
    got["evaluation"]["spec"] = {"evalWindow": "5m0s", "frequency": "1m"}
    got["condition"]["thresholds"]["spec"][0]["target"] = 1000.0
    got["condition"]["compositeQuery"]["queries"][0]["spec"]["stepInterval"] = 60.0
    assert signoz.readback_differences(sent, got) == []
    # Go also accepts a leading sign.
    got["evaluation"]["spec"]["evalWindow"] = "+5m"
    assert signoz.readback_differences(sent, got) == []


def edit(spec: str, value: Any) -> Callable[[dict[str, Any]], None]:
    """A change at a dotted path (an int step is a list index)."""

    def apply(rule: dict[str, Any]) -> None:
        *parents, last = [int(p) if p.isdigit() else p for p in spec.split(".")]
        node: Any = rule
        for part in parents:
            node = node[part]
        node[last] = value

    return apply


SPEC = "condition.compositeQuery.queries.0.spec"
THRESHOLD = "condition.thresholds.spec.0"


@pytest.mark.parametrize(
    ("name", "change", "where"),
    [
        ("Fraud detection backlog high", edit(f"{THRESHOLD}.target", 10000), "target"),
        (
            "Fraud detection backlog high",
            edit(f"{SPEC}.aggregations.0.spaceAggregation", "sum"),
            "spaceAggregation",
        ),
        (
            "Fraud detection backlog high",
            edit(f"{SPEC}.aggregations.0.reduceTo", "sum"),
            "reduceTo",
        ),
        (
            "Cart error rate high",
            edit(
                f"{SPEC}.filter.expression",
                "service.name = 'cart' AND kind_string = 'Server' AND hasError = true AND x = 'y'",
            ),
            "filter.expression",
        ),
        ("Product catalog latency high", edit(f"{THRESHOLD}.targetUnit", "s"), "targetUnit"),
        ("Product catalog latency high", edit("condition.compositeQuery.unit", "ms"), "unit"),
        ("Product catalog latency high", edit(f"{THRESHOLD}.op", "below"), "op"),
        (
            "Product catalog latency high",
            edit(f"{THRESHOLD}.matchType", "at_least_once"),
            "matchType",
        ),
        ("Checkout error rate high", edit(f"{SPEC}.signal", "logs"), "signal"),
        ("Checkout error rate high", edit("evaluation.spec.evalWindow", "600s"), "evalWindow"),
        (
            "Checkout error rate high",
            edit(f"{SPEC}.aggregations", [{"expression": "count()"}] * 2),
            "aggregations",
        ),
    ],
)
def test_a_read_back_that_differs_where_it_matters_is_reported(
    name: str, change: Callable[[dict[str, Any]], None], where: str
) -> None:
    sent, got = sent_and_got(name)
    change(got)
    differences = signoz.readback_differences(sent, got)
    assert len(differences) == 1 and where in differences[0]


def test_a_rule_returned_in_another_shape_is_reported_at_every_path_it_lacks() -> None:
    sent, got = sent_and_got("Accounting backlog high")
    # As an older rule API might: the condition under another name, the window flattened.
    got["ruleCondition"] = got.pop("condition")
    got["evalWindow"] = got.pop("evaluation")["spec"]["evalWindow"]
    differences = signoz.readback_differences(sent, got)
    assert [d.split(":")[0] for d in differences] == ["condition", "evaluation"]


def test_an_added_recovery_target_passes_only_as_null() -> None:
    sent, got = sent_and_got("Fraud detection backlog high")
    threshold = got["condition"]["thresholds"]["spec"][0]
    assert threshold["recoveryTarget"] is None
    assert signoz.readback_differences(sent, got) == []
    # 0 is a recovery threshold of its own, not the default of recovering at the firing one.
    threshold["recoveryTarget"] = 0
    differences = signoz.readback_differences(sent, got)
    assert len(differences) == 1 and "recoveryTarget" in differences[0]


def test_an_added_object_of_empty_defaults_passes_and_one_with_a_value_does_not() -> None:
    sent, got = sent_and_got("Checkout error rate high")
    got["notificationSettings"]["renotify"] = {"enabled": False, "interval": "0s", "states": []}
    assert signoz.readback_differences(sent, got) == []
    got["notificationSettings"]["renotify"]["enabled"] = True
    differences = signoz.readback_differences(sent, got)
    assert len(differences) == 1 and "renotify" in differences[0]


def test_an_added_grouping_is_reported_even_when_its_field_reads_like_a_zero_duration() -> None:
    sent, got = sent_and_got("Checkout error rate high")
    # A string is read as a duration only where the rule holds one; here "0s" is a field name.
    got["condition"]["compositeQuery"]["queries"][0]["spec"]["groupBy"] = [{"name": "0s"}]
    differences = signoz.readback_differences(sent, got)
    assert len(differences) == 1 and "groupBy" in differences[0]


def test_v0_1_0_withholds_its_two_dashboard_writers_and_keeps_the_19_reads_the_run_expects() -> (
    None
):
    excluded = signoz.excluded_tools(V0_1_0)
    assert excluded == ["signoz_create_dashboard", "signoz_update_dashboard"]
    reads = (V0_117_RUN / "expected-tools.txt").read_text().splitlines()
    reads_set = {line for line in reads if line and not line.startswith("#")}
    assert reads_set == {t["name"] for t in V0_1_0} - set(excluded) and len(reads_set) == 19
    config = yaml.safe_load((V0_117_RUN / "config.yaml").read_text())
    assert config["base"]["excluded_tools"] == excluded
