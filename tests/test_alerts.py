import email.message
import io
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import yaml

from observability_mcp_bench.alerts import AlertRules, MetricRule, load_alert_rules
from observability_mcp_bench.vendors.signoz import NotFound, SigNozAlerts, http_request

RULES = Path(__file__).parents[1] / "environment" / "alerts.yaml"


class FakeSigNoz:
    """The rule endpoints the adapter uses, over an in-memory store. `paged=True` is v0.151.0,
    which lists rules only from /api/v3/rules; `paged=False` a release before the paged list, which
    lists every rule from /api/v2/rules; `v1=True` one before that too (v0.117.0), which keeps
    rules at /api/v1/rules and lists them under a `rules` key. `calls` records every request."""

    def __init__(self, names: list[str], paged: bool = True, v1: bool = False) -> None:
        self.rules = {str(i): {"id": str(i), "alert": name} for i, name in enumerate(names)}
        self.posted: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str]] = []
        self.paged = paged and not v1
        self.base = "/api/v1/rules" if v1 else "/api/v2/rules"

    def __call__(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        self.calls.append((method, path))
        if (
            not path.startswith((self.base, "/api/v3/rules"))
            or (path.startswith("/api/v3") and not self.paged)
            or ((method, path) == ("GET", "/api/v2/rules") and self.paged)
        ):
            raise NotFound(f"{method} {path} returned 404")
        if method == "GET" and path == self.base:
            rules = list(self.rules.values())
            return {"data": {"rules": rules} if self.base.endswith("v1/rules") else rules}
        if method == "GET" and path.startswith("/api/v3/rules"):
            offset = int(path.rsplit("offset=", 1)[1])
            rules = list(self.rules.values())
            return {"data": {"rules": rules[offset : offset + 2], "total": len(rules)}}
        if method == "GET":
            return {"data": self.rules[path.rsplit("/", 1)[1]]}
        if method == "POST":
            assert body is not None
            self.posted.append(body)
            id = f"new-{len(self.rules)}"
            self.rules[id] = {"id": id, "alert": body["alert"]}
            return {"data": {"id": id}}
        self.rules.pop(path.rsplit("/", 1)[1])
        return {}


def test_every_rule_needs_a_threshold_before_any_vendor_gets_it(tmp_path: Path) -> None:
    unset = tmp_path / "alerts.yaml"
    unset.write_text(RULES.read_text().replace("above: 1000", "above: null", 1))
    with pytest.raises(ValueError, match="product-catalog-latency"):
        load_alert_rules(unset)
    with pytest.raises(ValueError, match="unknown rules: nope"):
        load_alert_rules(unset, {"nope": 1, "product-catalog-latency": 40})
    rules = load_alert_rules(unset, {"product-catalog-latency": 40})
    assert {rule.id: rule.above for rule in rules.rules}["product-catalog-latency"] == 40


def test_signoz_rules_count_errors_and_average_latency_over_the_window() -> None:
    signoz = FakeSigNoz(["Someone else's rule"])
    created = SigNozAlerts(signoz).create(load_alert_rules(RULES))
    assert set(created) == {rule.id for rule in load_alert_rules(RULES).rules}
    posted = {body["alert"]: body for body in signoz.posted}
    errors = posted["Checkout error rate high"]["condition"]
    spec = errors["compositeQuery"]["queries"][0]["spec"]
    assert spec["filter"]["expression"] == (
        "service.name = 'checkout' AND kind_string = 'Server' AND hasError = true"
    )
    assert errors["thresholds"]["spec"][0] == {
        "name": "warning",
        "op": "above",
        "target": 2,
        "matchType": "in_total",
    }
    latency = posted["Product catalog latency high"]["condition"]
    assert latency["thresholds"]["spec"][0]["targetUnit"] == "ms"
    assert latency["compositeQuery"]["unit"] == "ns"
    assert all(body["notificationSettings"] == {"usePolicy": True} for body in signoz.posted)


def test_a_rule_reads_spans_or_a_metric_never_both() -> None:
    rules = yaml.safe_load(RULES.read_text())
    backlog = next(rule for rule in rules["rules"] if rule["id"] == "accounting-backlog")
    AlertRules.model_validate(rules)
    backlog["service"] = "accounting"
    with pytest.raises(ValueError, match="accounting-backlog|service"):
        AlertRules.model_validate(rules)


def test_the_lag_question_grades_the_metric_rules_the_vendors_are_given() -> None:
    path = RULES.parents[1] / "questions/public/consumer-lag-alerts.yaml"
    question = yaml.safe_load(path.read_text())
    rubric = " ".join(check["text"] for check in question["checks"])
    on_lag = [rule for rule in load_alert_rules(RULES).rules if isinstance(rule, MetricRule)]
    assert len(on_lag) == 2
    for rule in on_lag:
        assert rule.name in rubric and rule.attributes["group"] in rubric
        assert f"above {rule.above:,.0f} records" in rubric
        assert rule.metric in question["reference_queries"][0]["sql"]


def test_signoz_metric_rules_fire_on_the_highest_sample_in_the_window() -> None:
    signoz = FakeSigNoz([])
    SigNozAlerts(signoz).create(load_alert_rules(RULES))
    posted = {body["alert"]: body for body in signoz.posted}
    backlog = posted["Fraud detection backlog high"]
    assert backlog["alertType"] == "METRIC_BASED_ALERT"
    assert backlog["evaluation"]["spec"] == {"evalWindow": "300s", "frequency": "60s"}
    spec = backlog["condition"]["compositeQuery"]["queries"][0]["spec"]
    assert spec["signal"] == "metrics" and spec["filter"] == {
        "expression": "group = 'fraud-detection'"
    }
    assert spec["aggregations"] == [
        {
            "metricName": "kafka.consumer_group.lag_sum",
            "timeAggregation": "max",
            "spaceAggregation": "max",
        }
    ]
    assert backlog["condition"]["thresholds"]["spec"][0] == {
        "name": "warning",
        "op": "above",
        "target": 1000,
        "matchType": "at_least_once",
    }
    quiet = posted["Accounting backlog high"]["condition"]["compositeQuery"]["queries"][0]
    assert quiet["spec"]["filter"] == {"expression": "group = 'accounting'"}
    # The span rules are still trace alerts.
    assert posted["Checkout error rate high"]["alertType"] == "TRACES_BASED_ALERT"


@pytest.mark.parametrize(("paged", "v1"), [(True, False), (False, False), (False, True)])
def test_signoz_setup_refuses_existing_rules_and_teardown_removes_only_ours(
    paged: bool, v1: bool
) -> None:
    rules = load_alert_rules(RULES)
    signoz = FakeSigNoz(["Someone else's rule", "Cart error rate high"], paged, v1)
    with pytest.raises(RuntimeError, match="already exist: Cart error rate high"):
        SigNozAlerts(signoz).create(rules)
    assert signoz.posted == []
    signoz.rules.update({"9": {"id": "9", "alert": "Checkout error rate high"}})
    assert SigNozAlerts(signoz).delete(rules) == ["1", "9"]
    assert [rule["alert"] for rule in signoz.rules.values()] == ["Someone else's rule"]


def test_signoz_teardown_fails_when_a_rule_survives_deletion() -> None:
    signoz = FakeSigNoz(["Cart error rate high"])

    def ignoring_deletes(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        return {} if method == "DELETE" else signoz(method, path, body)

    rules = load_alert_rules(RULES)
    with pytest.raises(RuntimeError, match="still present after delete: Cart error rate high"):
        SigNozAlerts(ignoring_deletes).delete(rules)


@pytest.mark.parametrize(
    ("status", "content_type", "body"),
    [(404, "application/json", b"{}"), (200, "text/html; charset=utf-8", b"<!doctype html>")],
)
def test_a_route_signoz_lacks_reads_as_not_found(
    monkeypatch: pytest.MonkeyPatch, status: int, content_type: str, body: bytes
) -> None:
    """Older releases answer some missing routes with the web app instead of a 404."""

    def urlopen(request: urllib.request.Request, timeout: float) -> Any:
        headers = email.message.Message()
        headers["Content-Type"] = content_type
        if status != 200:
            raise urllib.error.HTTPError(
                request.full_url, status, "Not Found", headers, io.BytesIO(body)
            )
        response = io.BytesIO(body)
        response.headers = headers  # type: ignore[attr-defined]
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(NotFound):
        http_request("http://signoz", "key")("GET", "/api/v3/rules?limit=100&offset=0", None)


PAGE_ONE = ("GET", "/api/v3/rules?limit=100&offset=0")
LISTINGS = {
    # v0.151.0: the paged list answers; nothing asks /api/v2/rules for a list.
    "v0.151.0": (True, False, [PAGE_ONE], "/api/v2/rules"),
    # A release before the paged list: /api/v2/rules lists every rule.
    "unpaged": (False, False, [PAGE_ONE, ("GET", "/api/v2/rules")], "/api/v2/rules"),
    # v0.117.0: neither; /api/v1/rules lists them and keeps them.
    "v0.117.0": (
        False,
        True,
        [PAGE_ONE, ("GET", "/api/v2/rules"), ("GET", "/api/v1/rules")],
        "/api/v1/rules",
    ),
}


@pytest.mark.parametrize("release", LISTINGS)
def test_signoz_rules_go_where_the_answering_listing_says(release: str) -> None:
    paged, v1, listing, route = LISTINGS[release]
    signoz = FakeSigNoz(["Someone else's rule"], paged, v1)
    alerts = SigNozAlerts(signoz)
    created = alerts.create(load_alert_rules(RULES))
    assert signoz.calls == listing + [("POST", route)] * 5
    # v0.117.0 takes the compare operation and match type as codes; later releases the names.
    sent = {
        (t["op"], t["matchType"])
        for body in signoz.posted
        for t in body["condition"]["thresholds"]["spec"]
    }
    names = {("above", "at_least_once"), ("above", "in_total"), ("above", "on_average")}
    assert sent == ({("1", "1"), ("1", "4"), ("1", "3")} if v1 else names)
    assert set(created) == {rule.id for rule in load_alert_rules(RULES).rules}
    # A new adapter's first read (the watcher's, the launch's read-back) asks the same listings.
    reader = FakeSigNoz(["Someone else's rule"], paged, v1)
    assert SigNozAlerts(reader).get("0")["alert"] == "Someone else's rule"
    assert reader.calls == listing + [("GET", f"{route}/0")]
