#!/usr/bin/env python3
"""Validate every collector branch and optionally render both pinned Helm charts."""
import argparse
import hashlib
import re
import ssl
import subprocess
import tarfile
import tempfile
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COLLECTOR = "otel/opentelemetry-collector-contrib:0.163.2"
HELM = "alpine/helm:3.19.0"
CHART = "0.42.6"
CHART_SHA256 = "e36bbd1053b7f367c8abfc156ddf7b6c665aaa33f6c0faebf86b8e06a6695294"
# Deliberately invalid destinations and inert values: validation never sends data.
VARS = {
    "SIGNOZ_OTLP_ENDPOINT": "signoz.invalid:4317",
    "DATADOG_TRACES_ENDPOINT": "https://datadog.invalid/v1/traces",
    "DATADOG_LOGS_ENDPOINT": "https://datadog.invalid/v1/logs",
    "DATADOG_METRICS_ENDPOINT": "https://datadog.invalid/v1/metrics",
    "CORALOGIX_SEND_KEY": "validation-only",
    "CORALOGIX_OTLP_ENDPOINT": "coralogix.invalid:443",
    "DATADOG_API_KEY": "validation-only",
    "CLICKSTACK_OTLP_ENDPOINT": "clickstack.invalid:4317",
    "CLICKSTACK_INGESTION_API_KEY": "validation-only",
    "TEMPO_OTLP_ENDPOINT": "tempo.invalid:4317",
    "LOKI_OTLP_ENDPOINT": "http://loki.invalid:3100/otlp",
    "MIMIR_OTLP_ENDPOINT": "http://mimir.invalid:9009/otlp",
    "SENTRY_TRACES_ENDPOINT": "https://sentry.invalid/v1/traces",
    "SENTRY_LOGS_ENDPOINT": "https://sentry.invalid/v1/logs",
    "SENTRY_AUTH_HEADER": "validation-only",
    "DASH0_OTLP_ENDPOINT": "dash0.invalid:4317",
    "DASH0_AUTH_TOKEN": "validation-only",
    "FANOUT_OTLP_ENDPOINT": "fanout.invalid:4317",
    "MY_POD_IP": "127.0.0.1", "K8S_NODE_NAME": "validation-node",
    "KUBERNETES_SERVICE_HOST": "api.invalid", "KUBERNETES_SERVICE_PORT": "443",
}


def run(command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def validate(configs, work):
    command = ["docker", "run", "--rm", "--network", "none", "-v", f"{ROOT}:/config:ro"]
    if work:
        command += ["-v", f"{work}:/work:ro", "-v", f"{work}/hostfs:/hostfs:ro",
                    "-v", f"{work}/serviceaccount:/var/run/secrets/kubernetes.io/serviceaccount:ro"]
    for key, value in VARS.items():
        command += ["-e", f"{key}={value}"]
    run(command + [COLLECTOR, "validate"] + ["--config=" + path for path in configs])
    print("PASS collector: " + ", ".join(configs), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helm", action="store_true", help="Download, verify, render charts, and validate generated configs")
    args = parser.parse_args()
    base = "/config/collector/collector.yaml"
    branches = ["/config/collector/vendors/" + path.name for path in sorted((ROOT / "collector/vendors").glob("*.yaml"))]
    validate([base], None)
    for branch in branches:
        validate([base, branch], None)
    validate([base] + branches, None)
    run(["docker", "compose", "-f", str(ROOT / "compose.yaml"), "config", "--quiet"])
    print("PASS Compose configuration")
    if not args.helm:
        return
    with tempfile.TemporaryDirectory(prefix=".validate-", dir=ROOT) as directory:
        work = Path(directory)
        package = work / "demo.tgz"
        url = f"https://github.com/open-telemetry/opentelemetry-helm-charts/releases/download/opentelemetry-demo-{CHART}/opentelemetry-demo-{CHART}.tgz"
        package.write_bytes(urllib.request.urlopen(url, timeout=60).read())
        if hashlib.sha256(package.read_bytes()).hexdigest() != CHART_SHA256:
            raise RuntimeError("Pinned chart digest differs from official Helm index")
        with tarfile.open(package) as archive:
            archive.extractall(work, filter="data")
        (work / "hostfs").mkdir()
        sa = work / "serviceaccount"
        sa.mkdir()
        # Offline construction of kubeletstats requires a readable public CA bundle.
        cert = ssl.get_default_verify_paths().cafile
        if not cert:
            raise RuntimeError("Python trust store has no CA bundle for offline kubelet validation")
        (sa / "ca.crt").write_bytes(Path(cert).read_bytes())
        (sa / "token").write_text("validation-only")
        (sa / "namespace").write_text("demo")
        for name, chart in [("demo", "/work/opentelemetry-demo"), ("cluster", "/work/opentelemetry-demo/charts/opentelemetry-collector")]:
            rendered = run(["docker", "run", "--rm", "-v", f"{ROOT}:/config:ro", "-v", f"{work}:/work", HELM,
                            "template", name, chart, "-n", "demo", "-f", f"/config/helm/{name}.values.yaml"])
            match = re.search(r"  relay: \|\n((?:    .*\n|\n)+)", rendered)
            if not match:
                raise RuntimeError(f"No collector relay configuration rendered for {name}")
            (work / f"{name}.yaml").write_text(textwrap.dedent(match[1]))
            if name == "demo":
                images = re.findall(r"^\s+image:\s+['\"]?([^'\"\n]+)", rendered, re.M)
                for image in images:
                    if image.startswith("ghcr.io/open-telemetry/demo:") and not image.startswith("ghcr.io/open-telemetry/demo:3.1.0-"):
                        raise RuntimeError("Unpinned demo image: " + image)
                    if image.endswith(":latest") or ":" not in image:
                        raise RuntimeError("Unpinned image: " + image)
            validate([f"/work/{name}.yaml"], work)
            print(f"PASS Helm render: {name}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(error.stdout or "", error.stderr or "")
        raise SystemExit(error.returncode)
