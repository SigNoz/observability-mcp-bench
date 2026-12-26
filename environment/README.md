# Benchmark environment

This directory holds what the benchmark runs on: the OpenTelemetry Demo workload, the fan-out
collector that sends the same cleaned telemetry to a reference ClickHouse copy and to each
vendor, the fault and release actuator's inputs, and each vendor's setup. The
[local profile](local/README.md) runs the demo, the fan-out, the copy and self-hosted SigNoz
with its MCP server on one machine with Docker Compose. `k8s_profile.py` runs the workload on a
local Kubernetes cluster with one vendor at a time, which is how the runs under `runs/` were
made. It holds no vendor account or credential.

## Files and data flow

- `collector/collector.yaml`: OTLP gRPC `4317` and HTTP `4318` → memory limiter →
  cleanup → environment normalization → three forward connectors. The canonical
  pipelines write the reference ClickHouse copy and an append-only OTLP JSONL archive.
- `collector/vendors/signoz.yaml`: the production SigNoz branch, loaded alongside
  the base config. Each other file in `collector/vendors/*.yaml` is a disabled
  branch until explicitly added as another `--config` argument. All branches
  receive the same cleaned input; vendor conversion happens after the fork.
- `clickhouse/00-schema.sql`: exporter-compatible raw tables, with nanosecond
  metric timestamps. `10-dedup.sql` supplies seven answer-key views. Every view dedupes with
  `LIMIT 1 BY`, which lets a time, service or metric-name filter reach the table; the
  window-function form sorted the whole table per query and ran out of the copy's 2 GiB on
  a 4.5-hour cluster run, for logs and metrics and then, on a 26-hour copy, for traces.
  `local.xml` bounds ClickHouse memory and background concurrency.
- `helm/demo.values.yaml`: node collectors and the demo workload.
  `helm/cluster.values.yaml`: one cluster collector for cluster metrics, events,
  Kafka metrics and the ad scrape. `helm/without-agent.py` configures the demo's
  existing Locust tasks without changing its image.
- `compose.yaml`: only ClickHouse and the fan-out collector, for local development.
- `local_profile.py`, `e2e_local.py`, and `local/`: pinned full-stack laptop
  deployment, bounded memory, lifecycle/cleanup, and repeatable live parity checks;
  see [local instructions](local/README.md).
- `validate.py`: containerized Collector validation and optional Helm rendering.
  `smoke.py`: a real OTLP/exporter/ClickHouse/archive check on a fresh local profile.

Cleanup removes `feature_flag.evaluation` and `feature_flag` span events; all
keys with a `feature_flag` segment (`feature_flag.*`, `feature_flag_*`, `demo.feature_flag.*`),
`demo.synthetic_request`, `user_agent.synthetic.type`,
`benchmark.*` and `harness.*` keys from resource, scope, span, remaining span-event,
log-record and metric-point attribute maps. It drops shipping's flag-evaluation log records,
which carry `feature_flag_key`, and client spans that call flagd (`server.address` flagd or an
OFREP URL), whose URLs name the flag. It drops flagd control-plane RPC spans by span name or `rpc.service`, plus
log records and metric points whose `rpc.service` starts with `flagd.`. This also
removes ten-minute client EventStream spans emitted under application service
names, which otherwise arrive long after their start-time window. It drops
flagd/flagd-ui telemetry by
service/container identity, flagd pod identity, and Kubernetes metric point
identity. It drops the cluster collector's own scrape of ad's metrics endpoint, the `GET
/metrics` server spans whose user agent is the collector's, which an agent would take for ad's
requests; the scrape's metrics are kept. Both environment attributes are upserted from
`DEPLOYMENT_ENVIRONMENT` (default `production`): `deployment.environment.name`
and the deprecated `deployment.environment`.

Cleanup errors propagate to the receiver rather than silently leaking data.
There is no pre-fork batch processor: enqueue failures remain visible at the
receiver. Exporter queues batch separately, use bounded in-memory capacity, and
retry until shutdown. A restart loses in-memory queues and invalidates a run.
The file archive appends on restart and has no rotation/automatic deletion;
size disk for the run, drain queues, stop gracefully, and keep it with the run.

## Pins

| Component | Pin | Verification |
|---|---|---|
| Runnable Collector Contrib distribution | `otel/opentelemetry-collector-contrib:0.163.2` | [Official distribution release](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.163.2), Docker pull and binary startup version |
| Self-hosted SigNoz | `v0.151.0`, collector `v0.144.18` | [Official release](https://github.com/SigNoz/signoz/releases/tag/v0.151.0); registry digests in `local/pins.json` |
| SigNoz MCP server | built from source at commit `c2b1f319632756ace57114e606ba675914db4413` of [SigNoz/signoz-mcp-server](https://github.com/SigNoz/signoz-mcp-server) | `mcp_sha` in `local/pins.json`; `local_profile.py` records the built binary's SHA256 in `.local/mcp-build.json` |
| ClickStack | `clickhouse/clickstack-all-in-one` 2.46.0 | Digest in `k8s_profile.py` (`CLICKSTACK_IMAGE`) |
| Grafana | Grafana 13.3.1, Tempo 3.1.1, Loki 3.7.10, Mimir 3.2.6, mcp-grafana 2.3.0 | Digests in `k8s_profile.py` (`GRAFANA_IMAGES`) |
| SigNoz v0.117.0 with MCP server v0.1.0 | `v0.117.0`, collector `v0.144.2`, Foundry `v0.2.6`, the MCP server's `v0.1.0` release | Registry digests and the release's three checksums in `local/signoz-v0.117.0-20261124b/pins.json` |
| Sentry MCP server, run locally | `@sentry/mcp-server` 0.50.0 | `vendors/sentry.py`; installed by `install-sentry-mcp` |
| Sentry's hosted MCP server | hosted; the version served on the run's date ("Sentry MCP" 0.42.0) | No version to pin; the run's `mcp-tools.json` records what it named itself |
| Dash0 and Datadog MCP servers | hosted; the version served on the run's dates | No version to pin |
| Demo | `3.1.0` | [Demo release](https://github.com/open-telemetry/opentelemetry-demo/releases/tag/3.1.0) and rendered images |
| Demo Helm chart | `0.42.6`, appVersion `3.1.0` | [Official Helm index](https://open-telemetry.github.io/opentelemetry-helm-charts/index.yaml), packaged Chart.yaml and SHA256 |
| Collector Helm chart | `0.173.1` | Exact dependency bundled in demo chart `0.42.6`; standalone profile rendered from that copy |
| Reference ClickHouse copy | `clickhouse/clickhouse-server:26.10.2.103` | [Stable release](https://github.com/ClickHouse/ClickHouse/releases/tag/v26.10.2.103-stable), Docker pull, schema and ingestion check |
| Validation Helm | `alpine/helm:3.19.0` | Containerized `helm template` |
| Init helpers | `busybox:1.37.0` | Explicit override of upstream's unpinned init-container images |

The pinned collector distribution's component modules report `v0.163.0` at startup, which
is the source used for the SQL templates. The client is Claude Code 2.1.330, pinned in
`src/observability_mcp_bench/harness/claude_code.py`.

Demo chart package SHA256:
`e36bbd1053b7f367c8abfc156ddf7b6c665aaa33f6c0faebf86b8e06a6695294`.
Pulled multi-platform image digests:

- Collector: `sha256:7f22d2a6748110ffb6a59bc0df448bccbf501cdb667d610ede4c61d3863d5849`
- ClickHouse: `sha256:b2bfa4d8399ee9973868cc5c1754cb506a6f4b86fbddc41010cc090beb55c85e`

`3.1.0`'s `.env` still contains `IMAGE_VERSION=3.0.0`. Helm values explicitly
pin the global demo image tag, and validation checks every rendered demo image
is `ghcr.io/open-telemetry/demo:3.1.0-<component>`. Infrastructure images retain
their own release versions (flagd `v0.16.0`, PostgreSQL `18.4`, Valkey
`9.0.4-alpine3.23`); those are not demo `3.1.0` images. No rendered image uses
`latest` or an implicit tag.

## Local development and validation

Run from the repository root with Docker Compose and Python 3.12+:

```sh
python3 environment/validate.py --helm
docker compose -f environment/compose.yaml up -d --wait --wait-timeout 60
python3 environment/smoke.py
```

The validator runs `docker run --rm ... otel/opentelemetry-collector-contrib:0.163.2
validate --config=...` for the base, each vendor branch, and all branches combined.
`--helm` downloads the exact chart, verifies its digest, runs `helm template` in
`alpine/helm:3.19.0`, and validates both rendered collector configs. Temporary
files stay under this directory and are removed on exit. Public CA certificates
and an inert fake service-account token satisfy offline kubelet receiver
construction; no live Kubernetes API or vendor is contacted. Without `--helm`,
the check needs no chart download. The validator's placeholder destinations use
`.invalid` and validation containers have no network.

The smoke check requires empty tables and sends traces, logs and all five metric
types twice, including reordered maps, subsecond metric points and flagd records.
It checks all seven views, retained exception events, removed diagnostic keys,
both environment attributes, the JSONL archive and loss counters. It leaves
smoke data in the disposable volumes; it never starts or stops services itself.

The profile has a combined CPU cap of **3 CPUs** and container memory caps of
**3.75 GiB** (ClickHouse 3 GiB, Collector 768 MiB), leaving room in a roughly 6 GiB
Docker allocation. A small smoke run used about 530 MiB combined. These are local
checks, not capacity claims for the full demo or all vendors. The local collector
runs as root solely to write its disposable named archive volume; production
should provision a writable archive volume for the collector's normal UID.

Host ports are loopback-only: OTLP gRPC `14317`, HTTP `14318`, self-metrics `18888`,
and health `13133`. ClickHouse has no published host port and uses the isolated
Compose network without a password. This is a disposable local profile, not the
production ClickHouse configuration. Production supplies endpoint, user and
password through environment/secret injection.

```sh
curl --fail http://127.0.0.1:13133/
curl --fail http://127.0.0.1:18888/metrics
docker compose -f environment/compose.yaml exec -T clickhouse \
  clickhouse-client --query 'SELECT count() FROM otel.traces_dedup'
```

Before deleting a run's stack, copy the archive out:

```sh
docker compose -f environment/compose.yaml cp collector:/archive/telemetry.jsonl /path/to/run/telemetry.jsonl
```

For this development profile, remove everything it created when finished:

```sh
docker compose -f environment/compose.yaml down -v
docker ps -a --filter label=com.docker.compose.project=observability-mcp-bench-local
docker volume ls --filter label=com.docker.compose.project=observability-mcp-bench-local
docker network ls --filter label=com.docker.compose.project=observability-mcp-bench-local
```

Do not remove containers belonging to another project. Choose a distinct Compose
project name with `-p` if another developer already has this profile running;
apply that same name to all subsequent commands (including the smoke helper's
`COMPOSE` command), and choose unused host ports.

## Fan-out and vendor branches

Initialize the reference database with `00-schema.sql` and then `10-dedup.sql`
**before** admitting telemetry. Mount the collector directory and a writable
archive directory, inject environment variables, and start the pinned collector:

```sh
otelcol-contrib --config=/etc/otelcol/collector.yaml \
  --config=/etc/otelcol/vendors/signoz.yaml
```

Set `CLICKHOUSE_ENDPOINT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`,
`DEPLOYMENT_ENVIRONMENT` and `SIGNOZ_OTLP_ENDPOINT` (host:port).
`SIGNOZ_OTLP_INSECURE=true` is for a plaintext collector on the cluster's own
network; otherwise TLS is enabled. Never send directly to the SigNoz query API.
Do not expose the reference copy or the archive to evaluated agents.

Add an optional branch by appending its file to this command. Omission disables
it completely; no credentials for omitted branches are needed.

| Branch | Environment configuration | Required backend behavior / disclosed difference |
|---|---|---|
| Datadog | `DATADOG_{TRACES,LOGS,METRICS}_ENDPOINT` full intake URLs (`https://otlp.<site>/v1/<signal>`); `DATADOG_API_KEY` | `cumulativetodelta` only on this metric branch; first/reset samples use `initial_value: auto`. One exporter per signal: traces send `compute_stats`, metrics `resource_attributes_as_tags`; batches capped under the intake's size limits. Warm state before question windows. Configure 100% searchable span retention across the evaluation, with its extra cost. See [Datadog](#datadog). |
| ClickStack OSS / HyperDX v2 | `CLICKSTACK_OTLP_ENDPOINT`; `CLICKSTACK_INGESTION_API_KEY`; `CLICKSTACK_OTLP_INSECURE` for plaintext | Send to its own collector, with its own database and ingestion key; never use the answer-key database. Retention covers the full evaluation. No extra transforms. |
| Grafana OSS | `TEMPO_OTLP_ENDPOINT`, `TEMPO_OTLP_INSECURE`, `LOKI_OTLP_ENDPOINT` ending `/otlp`, `MIMIR_OTLP_ENDPOINT` ending `/otlp` | Split signals to Tempo/Loki/Mimir, configured in `grafana/` ([Grafana](#grafana)): Loki's default OTLP index labels and structured metadata, Tempo's default span-metrics and service-graph processors, Mimir `otel_metric_suffixes_enabled: false` with translation strategy unset and Loki's index labels promoted. Tempo 3.1.1, Loki 3.7.10, Mimir 3.2.6, Grafana 13.3.1 and mcp-grafana 2.3.0, pinned by digest. |
| Sentry | Full `SENTRY_TRACES_ENDPOINT` and `SENTRY_LOGS_ENDPOINT`; `SENTRY_AUTH_HEADER` is the entire `x-sentry-auth` value | Traces/logs only; no metric branch. Sentry drops span events, so publish that loss rather than deleting the canonical evidence. Org generative AI features off; local MCP has no LLM key and excludes Seer. See [Sentry](#sentry). |
| Dash0 | `DASH0_OTLP_ENDPOINT` regional host:port, `DASH0_AUTH_TOKEN`, `DASH0_DATASET` | TLS and bearer auth; no transforms. Org “Agent0 via MCP” off. |

Grafana's extra span metrics are derived only in Tempo; they never enter the
answer-key stream. Keep the default `service`, `span_name`, `span_kind` and
`status_code` dimensions and document derived-series names in the adapter.
Native Loki OTLP ingestion performs label/structured-metadata conversion; the
removed Loki exporter and legacy `loki.resource.labels` hints are not used.
The local backends, the MCP connection and parity are in [Grafana](#grafana); vendor
readiness checks belong to the vendor adapter. Demo SDKs request
cumulative explicit histograms; readiness must detect any SDK that ignores this
before enabling a Mimir branch that rejects delta input.

References: [Collector forward connector](https://github.com/open-telemetry/opentelemetry-collector/tree/v0.163.0/connector/forwardconnector),
[ClickHouse exporter and SQL templates](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.163.0/exporter/clickhouseexporter),
[Datadog OTLP intake](https://docs.datadoghq.com/opentelemetry/setup/otlp_ingest/),
[Loki OTLP defaults](https://grafana.com/docs/loki/latest/send-data/otel/),
[Tempo span metrics](https://grafana.com/docs/tempo/latest/metrics-from-traces/span-metrics/span-metrics-metrics-generator/),
[Mimir OTLP settings](https://grafana.com/docs/mimir/latest/configure/configuration-parameters/),
[Sentry OTLP forwarding](https://blog.sentry.io/sentry-opentelemetry-work-together/),
[Dash0 ingestion endpoints](https://www.dash0.com/docs/dash0/monitoring/kubernetes/dash0-operator/configuration).

## Answer-key deduplication

Use `otel.traces_dedup`, `otel.logs_dedup`, and
`otel.metrics_{gauge,sum,histogram,exp_histogram,summary}_dedup`, never raw receipt
counts. These ordinary views deduplicate at query time, independent of merge
completion; `FINAL` and background merges are not required.

- Traces: `(TraceId, SpanId)`. Including TraceId guards against a span-ID collision
  across traces. Retransmissions do not increase the count. The view's key also holds
  `Timestamp` and `ServiceName`, which a retransmitted span repeats, so a query's window and
  service filters apply before deduplication and it reads only that window.
- Logs: SHA256 of every exported log field, including timestamp, trace/span IDs,
  body, severity, scope, event name and sorted attribute maps. Attribute insertion
  order does not create another log. Truly identical logs at the same nanosecond
  cannot be distinguished from retries without an upstream log ID; disclose this.
- Metrics: resource and scope identity, metric name/unit, sorted point attributes,
  start time, timestamp, and applicable temporality/monotonicity. Values are not
  identity. Never sum retries. Nanosecond timestamps preserve separate points
  inside one second; the default exporter schema would collapse that precision.

Windows are half-open `[start, end)`. The archive preserves complete cleaned OTLP,
including details the exporter's relational schema omits. Views choose one row
on a conflicting identity; conflicting values are a data-integrity failure, not
an invitation to grade whichever row was chosen. A production parity gate must
check conflicting payloads, blank/invalid span IDs, metric counter resets and
log timestamps absent at source. Logs without source timestamps fall back to
observed timestamps in this exporter, so stable upstream timestamps matter.
Schema management is explicitly off in the exporter and all metric table names
are pinned; the upstream README's exponential-histogram name differs from the
running distribution's default. Revalidate inserts and SQL after any upgrade.

## SigNoz parity with the copy

Answer keys come from the copy; sessions read SigNoz. When SigNoz's ClickHouse can't keep up,
its ingester retries batches that already landed and drops them once retries run out: SigNoz
can then hold spans several times over and miss traces and logs for a period while the copy
keeps everything. So `answer-keys`
compares the two stores minute by minute and excludes each question whose window touches a
damaged minute; the thresholds are in
[`docs/offline-core.md`](../docs/offline-core.md). Give it SigNoz's ClickHouse:

```sh
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule ... --log ... \
  --output ... --clickhouse-command "docker exec -i bench-copy-clickhouse-1 clickhouse-client" \
  --signoz-clickhouse-command \
    "docker exec -i bench-signoz-telemetrystore-clickhouse-0-0 clickhouse-client"
```

Run `observability-mcp-bench parity --start --end` with the same two commands every few minutes
during a run, so damage is caught while it can still be repaired, not after sessions. SigNoz
gives a retried log a new ID, so duplicated logs show only as more rows than the copy.

## Coralogix

Use a dedicated EU2 team with managed log and trace archives, metrics, no existing alerts
and no notification routers. Check retention and available ingestion quota before deploying.
The [run configuration](../runs/coralogix-archive-2026-12-13/config.yaml) names the regional
MCP endpoint and public read-only header. Replace `/home/user` with your home directory in a
working copy. Use different credentials for each role and keep their values out of the files.

- `CORALOGIX_SEND_KEY` grants SendData only. The collector uses OTLP over TLS, sets the
  application to `otel-prod` and derives the subsystem from the service.
- `CORALOGIX_READ_KEY` goes to the client and the independent parity check. Grant read
  access to logs and spans (including archives), metrics, infrastructure, catalog and
  service map, dashboards and folders, alerts and events, cases, errors, SLOs and usage.
  Verify discovery against the [tool list](../runs/coralogix-archive-2026-12-13/expected-tools.txt).
- `CORALOGIX_SETUP_KEY` needs view and manage permissions for metric and trace alerts and
  read access to notification routers. Keep it out of the client. Save the alert ID journal
  in an ignored directory outside the run evidence.

With the [Kubernetes profile](k8s_profile.py) prerequisites installed, a fresh project
name and each key set for the command that needs it, prepare the demo and silent rules.

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --project otel-coralogix --with-coralogix eu2
uv run python environment/k8s_profile.py up
mkdir -p reports
uv run observability-mcp-bench alerts create --rules environment/alerts.yaml \
  --coralogix eu2 --coralogix-ids reports/alert-ids.jsonl
```

Verify all three signals before starting the schedule. Follow the [Coralogix run
instructions](../runs/coralogix-archive-2026-12-13/README.md#reproduce) for live questions
and post-run steps. Wait for the archive to settle before computing keys.
The parity adapter queries the DataPrime archive for logs and spans and the regional
metrics API for the working-set gauge. The collector uses the December 14 workload's
30-second OTLP export timeout. To reproduce the December 13 workload, set `timeout: 5s`
on `otlp_grpc/coralogix` in a local copy of the collector configuration before preparation.

Stop ingestion when the workload finishes. After the last queries, remove the five rules
using the same journal and revoke the temporary keys.

```sh
uv run observability-mcp-bench alerts delete --rules environment/alerts.yaml \
  --coralogix eu2 --coralogix-ids reports/alert-ids.jsonl
uv run python environment/k8s_profile.py down
```

## Dash0

Dash0 is hosted, so it adds no memory here and runs without SigNoz: the cluster profile adds its
branch to the fan-out collector, and each vendor's answers are graded against the copy.

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-dash0 --dash0-dataset otel-prod
DASH0_AUTH_TOKEN=<ingest token> uv run python environment/k8s_profile.py up
DASH0_API_TOKEN=<all-permissions token> uv run observability-mcp-bench alerts create \
  --rules environment/alerts.yaml --dash0-dataset otel-prod
```

- **Tokens.** The collector's token needs only `ingest:*`; compose reads it from the shell at
  `up`, so it's never in a file. Sessions and parity use a `*:read` token
  (`DASH0_MCP_TOKEN` for sessions, `DASH0_API_TOKEN` for `answer-keys` and `parity`). Creating
  and deleting check rules needs an all-permissions token. A token limited to the dataset
  works for all three; the MCP server reaches the dataset through `listDatasets`.
- **MCP.** `https://api.<region>.aws.dash0.com/mcp`, bearer auth, all tools read-only except
  Agent0's. The run config excludes Agent0's five (`runTask`, `waitForTask`,
  `listAgent0Threads`, `getAgent0ThreadStatus`, `getAgent0ThreadContent`); also switch off
  "Agent0 via MCP" in the org's settings. With Agent0 switched off it lists 37 tools
  (2026-11-21), every one annotated read-only. No tool lists the
  check rules themselves: `getFailedChecks` and `getFailedCheckDetails` show a rule only while
  it fails.
- **Check rules.** Each rule in `alerts.yaml` becomes a PromQL check rule over Dash0's
  synthetic span metrics, with no notification channel: an error count is
  `sum(increase({otel_metric_name="dash0.spans", service_name=…, otel_span_kind="SERVER",
  otel_span_status_code="ERROR"}[300s]))`, and a p95 is `histogram_quantile` over
  `dash0.spans.duration`. Prometheus's `increase` extrapolates, so near the threshold a rule can
  fire a minute apart from the copy's exact count. A rule on a metric reads the metric itself:
  `max(max_over_time({otel_metric_name="kafka.consumer_group.lag_sum", group=…}[300s]))`.
- **Parity.** `answer-keys --dash0-dataset otel-prod` compares the copy with Dash0. Spans
  and logs are counted through the MCP server's `sql` tool (D0QL, a ClickHouse subset without
  `toStartOfMinute`, `INTERVAL` or `parseDateTime64BestEffort`, so minutes are the timestamp's
  text cut to 16 characters), and the gauge's samples through the Prometheus API at
  `/api/prometheus/api/v1/query_range`, evaluated a millisecond before each minute ends so the
  buckets match the copy's. Dash0 rejects data more than 6 hours old, so it can't be backfilled.

## ClickStack

ClickStack OSS (HyperDX 2.46.0, `clickhouse/clickstack-all-in-one` pinned by digest) runs as one
container on the copy stack's network, capped at 5 GB; its docs ask for 4 GB, so run it without
SigNoz. The collector sends to it at `clickstack:4317`.

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-clickstack
docker compose -p bench-copy -f environment/.local/k8s/copy.json up -d clickstack
# Create the first account at http://localhost:18080, then copy both keys from
# Team Settings → API Keys.
CLICKSTACK_INGESTION_API_KEY=<ingestion key> uv run python environment/k8s_profile.py up
CLICKSTACK_API_KEY=<personal key> uv run observability-mcp-bench alerts create \
  --rules environment/alerts.yaml --clickstack-api http://127.0.0.1:18001
```

- **Keys.** The ingestion key goes only to the collector (`authorization`, no Bearer); compose
  reads it from the shell at `up`. Sessions use the personal access key (`CLICKSTACK_MCP_TOKEN`)
  and so do alerts (`CLICKSTACK_API_KEY`). Neither can be created through the API.
- **MCP.** `http://127.0.0.1:18001/mcp`, the API's own endpoint, bearer auth, 32 tools in
  2.46.0; the run config excludes the nine that write (each `save_*`, `delete_*` and
  `patch_dashboard`), leaving 23. The app also proxies the server at
  `http://127.0.0.1:18080/api/mcp`, but in 2.46.0 that proxy answered every second request with
  an empty 400 (`runs/clickstack-2026-11-22/endpoint-evidence.txt`), so sessions use the API's
  endpoint. Its PromQL tools stay hidden without a PromQL source. No tool calls a model.
- **Alerts.** Each rule in `alerts.yaml` becomes an inline alert over the trace source, counting
  server spans with `StatusCode = 'Error'` or taking the p95 of `Duration / 1e6` (milliseconds).
  A rule on a metric is an inline alert over the metric source instead: the `max` of the gauge
  where `Attributes['group']` is the rule's group. 2.46.0 stores that payload as sent and
  evaluates it, but for a gauge it takes each series' last sample in the window
  (`last_value(Value)` per series, then the `max` across series), not the window's highest sample:
  in one five-minute window fraud detection's lag peaked at 2 and ended at 0, and the alert
  read 0. The checker sets the bucket to the interval, so no payload asks for the highest sample;
  a backlog that clears inside a window reads as its last value.
  ClickStack evaluates fixed windows of the interval (5 minutes) rather than a window sliding
  every minute, and an alert needs a webhook: the bench's points at `http://localhost:9`, the only
  host `WEBHOOK_HOSTNAME_ALLOWLIST` allows, so a firing alert sends nothing. It is named
  `no-delivery`: agents list webhooks and read alert errors that quote its name, so the name
  must not name the benchmark.
- **Parity.** `answer-keys --clickstack-clickhouse-command "docker exec -i
  bench-copy-clickstack-1 clickhouse-client"` compares the copy with ClickStack's
  `default.otel_traces`, `otel_logs` and `otel_metrics_gauge`, which use the copy's schema;
  distinct counts expose anything stored twice. ClickStack's tables keep 3 days by default. Its
  metric tables also hold ClickStack's own collector and ClickHouse metrics (services
  `otelcol-hyperdx` and `clickhouse`), which the copy doesn't have.

## Grafana

Grafana OSS runs as five containers on the copy stack's network, each pinned by its
multi-platform digest in `k8s_profile.py` (`GRAFANA_IMAGES`) and configured from `grafana/`,
mounted read-only. Run it without SigNoz and without ClickStack: all three publish `18080`.

| Service | Image | Memory cap | Host port (loopback) | Config |
|---|---|---|---|---|
| `tempo` | `grafana/tempo` 3.1.1, monolithic | 1536m | `13200` → 3200, HTTP API | `grafana/tempo.yaml` |
| `loki` | `grafana/loki` 3.7.10, monolithic | 1024m | `13100` → 3100 | `grafana/loki.yaml` |
| `mimir` | `grafana/mimir` 3.2.6, monolithic | 1536m | `19009` → 9009 | `grafana/mimir.yaml` |
| `grafana` | `grafana/grafana` 13.3.1 | 1024m | `18080` → 3000 | `grafana/provisioning/datasources/` |
| `mcp-grafana` | `grafana/mcp-grafana` 2.3.0 | 256m | `18000` → 8000 | flags in `k8s_profile.py` |

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-grafana
uv run python environment/k8s_profile.py up
```

`up` starts the copy's ClickHouse, then Tempo, Loki and Mimir, then Grafana, then mcp-grafana
and the fan-out collector, then the demo. The collector sends traces to `tempo:4317` over OTLP
gRPC, and logs and metrics to `http://loki:3100/otlp` and `http://mimir:9009/otlp`, to which
the HTTP exporter appends `/v1/logs` and `/v1/metrics`. The Tempo, Loki and Mimir images have
no shell, so only Tempo has a container healthcheck (`/tempo -health`); `up` waits on each
backend's `/ready` from the host.

- **Keys.** `prepare` generates `GRAFANA_ADMIN_PASSWORD` into the gitignored `.env.local`
  (0600). The first `up` creates the `mcp-grafana` service account with the Editor role through
  Grafana's API as admin and saves its token there as `GRAFANA_SERVICE_ACCOUNT_TOKEN`; later
  runs reuse it. Compose fills both in from that file. A token can't be read back, so if the
  `grafana-data` volume is recreated, delete the key and run `up` again.
- **Tempo.** OTLP gRPC only; local blocks kept 336h (Tempo's default, stated in the config);
  scoped overrides only, with live traces and ingestion rate raised so nothing is refused.
  TraceQL metrics read the live store for the last 15 minutes and blocks before that, over at
  most 24h per query (`query_frontend.metrics.max_duration`, default).
- **Loki.** OTLP at `/otlp` with structured metadata, and `distributor.otlp_config`'s default
  resource attributes as index labels. Loki 3.7.10's default list adds `deployment.environment`
  to the 17 its docs name. Here that yields `service_name`, `service_namespace`,
  `service_instance_id`, `deployment_environment`, `deployment_environment_name`,
  `k8s_namespace_name`, `k8s_pod_name`, `k8s_container_name`, `k8s_deployment_name`,
  `k8s_replicaset_name` and `k8s_daemonset_name`; streams without a service get
  `service_name="unknown_service"`. Retention is 336h through the compactor; rate, stream,
  line-size and structured-metadata limits are raised so nothing is refused. The pattern
  ingester backs `query_loki_patterns`.
- **Mimir.** OTLP at `/otlp` with the default name translation pinned:
  `otel_metric_suffixes_enabled: false` and no translation strategy, so kubeletstats'
  `container.memory.working_set` is `container_memory_working_set` (a gauge, unit bytes). The
  attributes Loki indexes are promoted to labels, so container metrics carry `k8s_pod_name`,
  `k8s_container_name` and the rest; resources with a service also get `job` and `instance`.
  10-minute out-of-order window, 336h retention, ingestion and series limits raised, exemplars
  kept.
- **Grafana.** Provisioned datasources `Mimir` (Prometheus type, uid `mimir`, the default),
  `Loki` (`loki`) and `Tempo` (`tempo`), with traces to logs in Loki by `service_name` and trace
  ID, traces to metrics and the service map from Mimir, the node graph, Loki's `trace_id`
  structured metadata linked to Tempo, and Mimir exemplars' `traceID` linked to Tempo.
  `GF_SERVER_ROOT_URL` is `http://localhost:18080`; no name, URL or label names the benchmark.
  `GF_PLUGINS_PREINSTALL_DISABLED=true`: by default Grafana 13 downloads plugins from
  grafana.com at first start, which replaces the image's Tempo, Loki and Prometheus
  datasource plugins and undoes the pin. The stack runs the image's
  bundled plugins, without the Drilldown apps: Grafana 13.3.1 bundles tempo 13.4.2, loki 13.2.5
  and prometheus 13.2.5 (checked 2026-11-21, with nothing in `/var/lib/grafana/plugins`).
  Usage reporting is off in every component.
- **MCP.** `http://127.0.0.1:18000/mcp`, streamable HTTP, stateless, no caller authentication
  (it logs a `SECURITY` error about that at start; the port is published on loopback only).
  `--disable-write` makes it read-only. `--disable-incident`, `--disable-oncall` and
  `--disable-asserts` drop Grafana Cloud apps; `--disable-pyroscope` and `--disable-rendering`
  drop components this stack doesn't run (Pyroscope, the image renderer). Host validation
  accepts only the container's own `:8000` by default, so `--allowed-hosts` adds
  `127.0.0.1:18000` and `localhost:18000`; a request with any `Origin` header gets 403. It
  serves 46 tools: `alerting_manage_routing`, `alerting_rules_read`, `alerting_silences_read`,
  `analyze_loki_labels`, `check_datasources_health`, `diff_tempo_traces`, `generate_deeplink`,
  `get_annotation_tags`, `get_annotations`, `get_dashboard_by_uid`,
  `get_dashboard_panel_queries`, `get_dashboard_property`, `get_dashboard_summary`,
  `get_datasource`, `get_doc`, `get_plugin`, `get_snapshot`, `get_tempo_trace`,
  `get_tempo_traceql_docs`, `grafana_api_request`, `list_dashboard_versions`,
  `list_datasources`, `list_loki_label_names`, `list_loki_label_values`,
  `list_prometheus_label_names`, `list_prometheus_label_values`,
  `list_prometheus_metric_metadata`, `list_prometheus_metric_names`,
  `list_provisioning_repositories`, `list_snapshots`, `list_tempo_attribute_names`,
  `list_tempo_attribute_values`, `query_loki_logs`, `query_loki_patterns`, `query_loki_stats`,
  `query_prometheus`, `query_prometheus_histogram`, `query_tempo_metrics`, `search_dashboards`,
  `search_docs`, `search_folders`, `search_plugin_information`, `search_tempo_traces`,
  `suggest_loki_alloy_label_config`, `user_info` and `validate_provisioning_file`, every one
  annotated read-only. It also lists each datasource as an MCP resource
  (`grafana://datasources/<uid>`) beside its two UI resources.
- **Span metrics.** Tempo's metrics-generator runs the span-metrics and service-graphs
  processors at their defaults and remote-writes to Mimir every 15 seconds:
  `traces_spanmetrics_calls_total`, `traces_spanmetrics_latency_{bucket,sum,count}` and
  `traces_spanmetrics_size_total`, labelled `service`, `span_name`, `span_kind`
  (`SPAN_KIND_SERVER`, `SPAN_KIND_CLIENT`, `SPAN_KIND_INTERNAL`, `SPAN_KIND_PRODUCER`,
  `SPAN_KIND_CONSUMER`) and `status_code` (`STATUS_CODE_UNSET`, `STATUS_CODE_OK`,
  `STATUS_CODE_ERROR`); and `traces_service_graph_request_total`, `_request_failed_total`,
  `_request_server_seconds_*` and `_request_client_seconds_*`, labelled `client`, `server` and
  `connection_type` (`virtual_node` or `database`; absent between two services). Every series also carries
  `__metrics_gen_instance="tempo"`, the container's fixed hostname; there is no `job`,
  `instance` or `target_info`. A span that reaches Tempo more than 30 seconds after it ends is
  stored but not counted (`metrics_ingestion_time_range_slack`, default). At the first start
  that skipped 1,899 backlogged spans; in steady state, none.
- **Alerts.** `GRAFANA_ADMIN_PASSWORD=<admin password> uv run observability-mcp-bench alerts
  create --rules environment/alerts.yaml --grafana-url http://127.0.0.1:18080` writes the
  rules as one Grafana-managed rule group (`service-alerts`, evaluated every 60 s) in the folder
  `Service alerts`, through the provisioning API as admin. Each is an instant PromQL query over
  Tempo's span metrics in Mimir: an error count is
  `sum(increase(traces_spanmetrics_calls_total{service=…, span_kind="SPAN_KIND_SERVER",
  status_code="STATUS_CODE_ERROR"}[300s]))`, a p95 is `histogram_quantile(0.95, …
  traces_spanmetrics_latency_bucket…) * 1000`, and a rule on a metric is
  `max(max_over_time(kafka_consumer_group_lag_sum{group=…}[300s]))` over the metric itself;
  Grafana reduces it to the last value and compares it with the threshold. No data is OK, and a p95 over no requests counts as 0. Rules route
  straight to the contact point `no-delivery`, a webhook to port 9 inside Grafana's container,
  so a firing rule sends nothing whatever the notification policies say. `increase`
  extrapolates and Tempo's latency buckets double from 2 ms (512 ms to 1.024 s around the
  1000 ms threshold), so a rule can fire a minute apart from the copy's exact count. `alerts
  delete` removes the rules and the contact point and leaves the folder.
- **Parity.** `answer-keys --grafana` (or `parity --grafana`) compares the copy with the three
  backends; `--grafana-metric` overrides the gauge's Mimir name. None of them can tell a
  retried item from a new one, so spans and samples are held to the copy's rows, as logs are.
  Each backend's point at `t` covers `(t-60s, t]`, the minute ending at `t`:
  Tempo's TraceQL metrics (right-closed intervals in `engine_metrics.go`), Loki's range
  vectors and Mimir's. Tempo and Loki also snap points to multiples of the step, whatever the
  requested start. In a check over 11 consecutive minutes, `{ } | count_over_time()`,
  `sum(count_over_time({service_name=~".+"}[1m]))` and
  `sum(count_over_time(container_memory_working_set[1m]))` matched `traces_dedup`,
  `logs_dedup` and `metrics_gauge_dedup` exactly every minute (707–1,497 spans, 2,445–2,797
  logs, 96 samples), including across a Tempo restart. Every gauge, sum and histogram metric's
  series and sample counts matched over a 2-minute window; `system.memory.usage` arrives as
  both a gauge and a sum and Mimir merges them under one name. Mimir rejects samples more than
  10 minutes older than its newest, so it can't be backfilled: it refuses samples a node
  agent queued while the fan-out was stopped.

## Sentry

Sentry is hosted and takes OTLP traces and logs (open beta) but no metrics, so it runs without
SigNoz and its collector branch has no metric pipeline. Questions whose reference queries read
metrics are marked not applicable to Sentry in the run's report but still scored: someone
asking Sentry couldn't answer them either.

```sh
uv run python environment/k8s_profile.py prepare --demo-fork \
  --with-sentry https://o<org>.ingest.<region>.sentry.io/api/<project>/integration/otlp
SENTRY_AUTH_HEADER='sentry sentry_key=<DSN public key>' uv run python environment/k8s_profile.py up
uv run observability-mcp-bench install-sentry-mcp
SENTRY_API_TOKEN=<setup token> uv run observability-mcp-bench alerts create \
  --rules environment/alerts.yaml --sentry-org <org> --sentry-project <project ID>
```

- **Org.** Every plan includes 5M spans and 5 GB of logs a month; a run is about 0.5M spans and
  1.2M logs at about 1.3 KB each (1.6 GB). The free Developer plan drops anything over quota and
  can't show usage; its 14-day product trials for spans and logs lift the quotas. **Turn spike
  protection off for the run's project** (Settings → Spike Protection) whatever the plan or
  trial: it applies during a product trial too, and drops every span for a period after a
  rise such as I14's tenfold flood. Use a new project for a run, and turn on "Hide AI features"
  so Seer never translates searches.
- **Keys.** The collector sends `x-sentry-auth: sentry sentry_key=<public key>` from the
  project's DSN, read from the shell at `up`. Sessions get a user token with only `org:read`,
  `project:read`, `team:read` and `event:read` as `SENTRY_MCP_TOKEN`. Parity needs `org:read`;
  monitors also need `alerts:write` (`SENTRY_API_TOKEN`).
- **Ingest.** Requests are capped at 256 items: Sentry discards an oversized OTLP request whole
  (outcome `too_large:span`) while answering 200. A 429 or 503 is retried, and Sentry's
  processing can run ~5 minutes
  behind, so leave that margin before comparing recent minutes. Usage stats
  (`/organizations/<org>/stats_v2/`, `groupBy=outcome&groupBy=reason`) name any drop.
- **MCP.** `@sentry/mcp-server` 0.50.0, installed by `install-sentry-mcp` and run over stdio
  with `--skills=inspect --org=<org> --project=<project>` and its token as `SENTRY_AUTH_TOKEN`
  (`sentry.connection`). Without the project pin its searches span every project in the org.
  It lists every tool of the granted skill by name: 48 with `inspect`. Two are not read-only
  (`onboarding_status_update` reports to Sentry's onboarding page, and
  `submit_feedback_to_sentry_team` sends the server's maintainers what the agent writes); the
  run config excludes them and the 22 writing tools of the other skills, so sessions get 46.
  With no LLM key in its environment it runs a search as Sentry search syntax; given no key it
  would have Seer translate the search if the org allowed it, which "Hide AI features" stops.
  Run sessions on `CLAUDE_CODE_OAUTH_TOKEN` with `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and
  `OPENROUTER_API_KEY` unset. By default 0.50.0 reports a trace of every command to a project
  of Sentry's own; the run config starts it through `env` with `SENTRY_CLI_NO_TELEMETRY=1`,
  which switches that off. It keeps a database and a cache of API reads under its home
  directory (span and log searches for 60 seconds, most other reads for five minutes, unless a
  call passes `fresh`); a session's home is its own, so one session's cache never reaches
  another. Its searches take only a relative period, not a start and end, and OTLP resource
  attributes are `resource.*` fields (`resource.service.name`). It needs Node 22.15 or later.
- **Hosted MCP.** Sentry's hosted server needs no install: the session's client connects to
  `https://mcp.sentry.dev/mcp/<org>/<project>?skills=inspect` and sends the same read-only user
  token as `Authorization: Sentry-Bearer` from `SENTRY_MCP_TOKEN` (`sentry.hosted_connection`).
  It lists 50 tools with `inspect`: the two that are not read-only are excluded, and the run
  config's `harness.allowed_tools` names the other 48, so a tool Sentry adds later is listed
  but can't be called. It rewrites a search written in plain English into Sentry search syntax
  itself. It allows one Sentry user 60 requests a minute and answers HTTP 429 over that, so
  ask with `run-questions --max-concurrent 2`.
- **Monitors.** Each span rule in `alerts.yaml` becomes a metric monitor (detector) over spans,
  `resource.service.name:<service> span.kind:server` (plus `span.status:error` for an error
  count), counting `count(span.duration)` or `p95(span.duration)` in milliseconds over 300
  seconds, evaluated every minute, with no alert linked, so it notifies no one. A firing
  monitor opens a metric issue; deleting the monitor resolves it. The rules on a metric get no
  monitor, since Sentry takes no metrics, and neither setup nor teardown touches a monitor named
  like one.
- **Parity.** `answer-keys --sentry-org <org> --sentry-project <ID>` compares spans and logs per
  minute through `/organizations/<org>/events-timeseries/` with extrapolation off. Sentry buckets
  spans by start time, as the copy does. Sentry drops span events, so exceptions recorded only
  there are lost.

## Datadog

Datadog is hosted, so it runs without SigNoz, like Dash0: the cluster profile adds its branch to the
fan-out collector, which sends OTLP/HTTP to the org's intake.

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-datadog --datadog-site datadoghq.com
DATADOG_API_KEY=<API key> uv run python environment/k8s_profile.py up
# Once spans have arrived (Datadog refuses a retention filter before then):
DATADOG_API_KEY=<API key> DATADOG_APP_KEY=<setup application key> uv run observability-mcp-bench \
  datadog-ready --datadog-site datadoghq.com --rules environment/alerts.yaml --keep-every-span
DATADOG_API_KEY=<API key> DATADOG_APP_KEY=<setup application key> uv run observability-mcp-bench \
  alerts create --rules environment/alerts.yaml --datadog-site datadoghq.com
```

- **Org.** Use an org that holds only the benchmark's telemetry: agents list services, hosts,
  monitors and metrics, so anything else in the org is in their answers. It needs APM and Log
  Management (a trial org has both; the Free tier has neither) and "MCP Access" on with "MCP
  Write Access" off (Organization Settings → MCP). A new org creates seven host monitors (CPU,
  disk, memory, network, load) by itself; they name no service and stay. Once spans arrive it
  also adds a "High Error Rate" monitor per operation type (tag `monitor_pack:apm`, one more
  whenever a new operation appears) and a Watchdog anomaly monitor, which cover the services the
  alert questions ask about; delete them so only the benchmark's rules apply to services, as in
  the other vendors' orgs. It has no log index until one
  is made: create `main` with an empty filter, no quota or exclusions and retention covering the
  run (`POST /api/v1/logs/config/indexes`). `datadog-ready` checks a retention filter keeping
  100% of `*`, a catch-all log index without exclusions or a daily quota, and the monitors;
  `--keep-every-span` first adds that filter (`Keep every span`, whole traces). Datadog's default
  keeps only error spans, and a new org refuses retention filters until its first spans arrive,
  so add it during warm-up, before the baseline.
- **Ingest.** Traces carry `compute_stats: true`, so Datadog computes trace metrics (requests,
  errors, latency per service) as the Agent does; metrics carry `dd-otel-metric-config:
  {"resource_attributes_as_tags": true}`, so pods, deployments and containers are tags. The
  intake refuses a request over 15 MiB (traces), 5.1 MiB (logs, uncompressed) or 512 KiB
  (metrics, compressed) with 413 and keeps none of it, so batches are capped at 2,000 spans, 1,000
  logs and 1,000 points. Each pod's `host.name` makes it a host.
- **Keys.** The collector needs only the API key; compose reads it from the shell at `up`.
  Sessions send the API key and an application key as the `DD_API_KEY` and `DD_APPLICATION_KEY`
  headers (run config variables `DATADOG_API_KEY` and `DATADOG_MCP_APP_KEY`). The session key
  belongs to a service account with Datadog's Read Only role, which has `mcp_read` and no write
  permission: `execute_code` calls Datadog's API with it, so excluding the writing tools alone
  wouldn't stop a write. Setup, monitors and parity use an admin's key as `DATADOG_APP_KEY`.
- **MCP.** `https://mcp.<site>/v1/mcp?toolsets=…&omit_tools=…` (`datadog.mcp_url`) with the
  toolsets a Datadog user investigating a Kubernetes incident turns on: the default `core`,
  `alerting`, `kubernetes`, `ddsql`, `error-tracking` and `documentation`. The URL leaves out
  the 21 in `datadog.EXCLUDED_TOOLS` (every tool not marked read-only, the widget expert and
  monitor-message generator, which hand work to a Datadog model, three internal
  "do-not-call" tools, and `execute_code_write`, which creates, updates and deletes Datadog
  resources). This left [52 read-only tools in November](../runs/datadog-2026-11-22/expected-tools.txt)
  and [54 in the December Opus run](../runs/datadog-opus-2026-12-15/expected-tools.txt).
  List the same exclusions in the run config's `excluded_tools`. The server tells agents to load its
  skill guides first and to prefer
  `execute_code`, agent-written JavaScript run against Datadog's API in its sandbox. The Preview
  `apm` toolset lists no tools without a sign-up. Never enable `assistant`, `investigator` or
  `agent-builder`: they hand the question to Datadog's own models. Datadog rate-limits the org's
  API, so with six live sessions at once `execute_code` met 429s, an infrastructure outcome:
  Datadog sessions get the `datadog.classify` hook, which reads a rate-limited API call
  (`resource_exhausted`) from `execute_code`'s structured diagnostics. Its Kubernetes tools
  read the explorer the Datadog Agent fills: with OTLP alone they return
  nothing, though every signal carries the Kubernetes attributes as tags.
- **Monitors.** Each rule in `alerts.yaml` becomes a trace analytics monitor over indexed spans.
  Its message is the rule's name and its only tag `service:<service>`: agents read monitors, so
  nothing in one may name the benchmark, and with no one mentioned nothing is sent. An error count is
  `trace-analytics("service:checkout @span.kind:server status:error").rollup("count").last("5m")`,
  and a p95 `rollup("pc95", "@duration")` in nanoseconds (1,000 ms is 1e9). A window with no
  spans resolves the monitor. A rule on a metric is a metric monitor,
  `max(last_5m):default_zero(max:kafka.consumer_group.lag_sum{group:…}) > 1000`, tagged with its
  group; `default_zero` reads missing samples as zero, since a metric monitor has no
  `on_missing_data`. Create validates each one with Datadog first.
- **Parity.** `answer-keys --datadog-site <site>` compares the copy with Datadog: spans and logs
  through the spans and logs analytics aggregate APIs, counting per minute, and the gauge's
  points through `sum:<metric>{*}.rollup(count, 60)`. Datadog's span queries place each span at
  its end, so the copy's spans are counted by end for this comparison (`parity.COPY_SPAN_ENDS`):
  counted by start, I11's 28-second checkouts make a minute look short while every
  span is there. Datadog doesn't expose an identity to count distinct items, so a retried span or
  log shows only as more rows. Only retained spans stay searchable after 15 minutes, so compare
  minutes after the retention filter took effect.

## Kubernetes workload

The demo collector is a DaemonSet with `kubeletstats`, `filelog` (rendered as
`file_log` by the chart), hostmetrics and `k8sattributes` (rendered
`k8s_attributes`). Presets add host mounts, pod association and RBAC. Its Service
uses `internalTrafficPolicy: Local`, preserving node-local enrichment. The
separate one-replica deployment runs `k8s_cluster`, event-watch `k8sobjects`,
Kafka and ad scraping exactly once. Both export only to `FANOUT_OTLP_ENDPOINT`;
set that variable in both values files to the fan-out Service. The
cluster deployment must share the demo namespace for its Kafka/ad DNS names.

`alternateConfig` replaces the chart's default collector pipelines entirely,
avoiding inactive Jaeger/Prometheus/OpenSearch exporters and the default OpAMP
connection. Jaeger, Prometheus, Grafana, OpenSearch, Firepit and the eBPF profiler
are disabled. Collector self-metrics remain pull-scrapable on `8888` rather than
feeding operational benchmark internals into workload telemetry. Filelog skips both
collectors' pod logs, avoiding feedback loops, and the pod logs of the 16 services that export
logs over OTLP (accounting, ad, cart, checkout, currency, email, fraud-detection, frontend,
frontend-proxy, Kafka, load-generator, payment, product-catalog, quote, recommendation,
shipping). Their stdout would otherwise
duplicate every record, and a stopped OTLP log export would stay hidden behind it. This drops
their crash output on stdout too. Image-provider, Valkey, PostgreSQL and flagd send no OTLP
logs and keep their pod logs. The list in `alternateConfig` replaces the logs preset's own
exclusion, so render the chart after editing.

Agent, MCP and chatbot services are disabled. The benchmark measures observability MCP
servers; extra LLM/VCR traffic would add unrelated model behavior and fixtures.
Locust still runs the upstream shopping tasks, using `without-agent.py` to remove
the three weighted `ask_agent` entries from `WebsiteUser.tasks`. It fails if that
pinned task definition changes. Browser traffic is disabled for this baseline;
there is no traffic to the disabled chatbot. The flagd init helper copies its
configuration without printing it into pod logs.

Before installing, provision the `astronomy-db` Secret's `password` through your
secret manager and create the workload ConfigMap:

```sh
kubectl -n demo create configmap locust-without-agent \
  --from-file=without-agent.py=environment/helm/without-agent.py
helm upgrade --install demo open-telemetry/opentelemetry-demo \
  --version 0.42.6 --namespace demo -f environment/helm/demo.values.yaml
helm upgrade --install cluster-telemetry open-telemetry/opentelemetry-collector \
  --version 0.173.1 --namespace demo -f environment/helm/cluster.values.yaml
```

These commands assume the official `open-telemetry` Helm repository is configured,
the namespace exists, and the fan-out collector/ClickHouse are already deployed.

### Local cluster profile

`k8s_profile.py prepare [--demo-fork]` and `up` run this workload on Docker Desktop's
Kubernetes (kind, context `docker-desktop`), with the fan-out collector and our ClickHouse
copy in Docker, as in the local profile but without SigNoz, to leave memory for the cluster.
It reuses the local profile's copy stack when `local_profile.py prepare` has run, and otherwise
builds the same stack itself, so another vendor needs neither SigNoz's downloads nor the local
profile's memory check (which counts SigNoz and the Compose demo); `--with-signoz` needs the
local profile. Both releases are rendered offline with the pinned Helm image and applied with `kubectl`;
the fork's images come from Docker's image store. Both collectors export to
`host.docker.internal:14317`. `down` removes the namespace, the charts' cluster-scoped objects
and the copy. `prepare --project <name>` gives the copy stack a Compose project of its own: its
containers are `<name>-<service>-1` and its volumes `<name>_archive`, `<name>_clickhouse-data` and
the vendor's, so a run starts from empty volumes and its `down -v` reaches only those. Without it
the project is `bench-copy`, the local profile's copy: there `down`
also removes `bench-copy_archive` and `bench-copy_clickhouse-data`. `--with-signoz` takes no
`--project`: it uses the projects the local profile's pin set names. A pin set may name its own
(`"projects": {"copy": ..., "signoz": ...}` in its `pins.json`, the SigNoz one equal to its
casting's `metadata.name`, as `local/signoz-v0.151.0-20261123/pins.json` does), so a SigNoz run starts
from new, empty volumes; without that key they are `bench-copy`, `bench-signoz` and `bench-demo`. `observability-mcp-bench actuate --kubernetes` applies a schedule here: flags by
rewriting flagd's file through its UI sidecar, releases by re-rendering the chart with
`release_values` and waiting for the rollout, checkouts by running the driver in the load
generator's pod. Never replace the flagd pod during a run: Go services' flag event streams
stay attached to the old pod's address, so their cached flags stop updating (product-catalog
kept a stale `true` until its pod was replaced).

`up` restarts checkout once every rollout is done: checkout's Kafka producer (Sarama, acks off)
started beside a broker that is still starting returns each order's success only when the next
order is sent. In that state its publishes take 15 s at the median and most checkouts time out
at the proxy (504) until checkout is restarted; then they take under a millisecond.

The node keeps its own image store, which Docker Desktop fills from Docker's. Pods report the
image name the node's runtime gives a digest, not the name in their spec, and kubelet metrics
carry it as `container.image.name`: when an image has another tag on the node, pods running it
can report that tag until it is removed from both Docker and the node (`crictl rmi` on the node
removes every tag of the image; Docker Desktop supplies it again when a pod needs it) and the
pods restart. Remove other tags of the fork's images from both before a run.

Notes on running the charts on a local cluster:

- The chart points every component at the collector's OTLP/HTTP port, but the locustfile
  builds gRPC exporters, so Locust's own spans and logs were lost. `demo.values.yaml` now sets
  its endpoint to 4317, as Compose does.
- A kind kubelet's certificate has no IP SANs, so `kubeletstats` couldn't verify it; the local
  overrides skip verification. A real cluster's kubelet CA must verify.
- `host.docker.internal` also resolves to an IPv6 address pods can't reach; gRPC falls back to
  IPv4 and data flows, with connection warnings.
- Kubernetes events, restart counts with `k8s.container.status.last_terminated_reason`,
  kubelet container and pod metrics, and pod logs of the services without OTLP logs all
  reached the copy, with pod and deployment names on every signal.

## Self-metrics and run validity

Scrape every fan-out and demo/cluster collector throughout warm-up, scoring and
queue drain; keep the scrapes with the run. Check counter **increases**
since run start, not only the final sample. Some counters appear only after the
first event; a missing scrape or process restart must not be interpreted as zero.
The pinned pull reader exposes the names below without `_total`; other scrape
conventions may add that suffix.

| Signal | Decision |
|---|---|
| `otelcol_receiver_refused_spans`, `otelcol_receiver_refused_log_records`, `otelcol_receiver_refused_metric_points` increases | Invalidate the whole run. Upstream retries can fan out already-accepted records again. |
| `otelcol_exporter_enqueue_failed_spans`, `otelcol_exporter_enqueue_failed_log_records`, `otelcol_exporter_enqueue_failed_metric_points` increases | Invalidate the whole run, even when labelled with a single exporter. Queues overflowed before reliable branch delivery. |
| `otelcol_exporter_send_failed_spans`, `otelcol_exporter_send_failed_log_records`, `otelcol_exporter_send_failed_metric_points` increases for a vendor exporter | Record a parity finding for that vendor; use its readiness deadline to decide ingestion-failed/incomplete. Other vendors need not fail. A failed attempt may recover. |
| Canonical ClickHouse/file export failures, archive write errors or disk full | Invalidate the answer key and whole run. It is not a vendor-only finding. |
| `otelcol_exporter_queue_size` near `otelcol_exporter_queue_capacity` | Capacity warning; every queue must drain before settling evidence windows. These configs size queues in items, despite the older HELP text saying batches. |
| `otelcol_process_memory_rss`, process uptime/restarts, collector error logs | Watch memory pressure, OOM/restarts and transform errors. Lost scrapes or restarts make completeness unprovable. |

Use exporter labels to identify `otlp_grpc/signoz`, Datadog, Tempo/Loki/Mimir,
etc. Also retain accepted/sent signal counts as diagnostics; cleanup deliberately
reduces them. A 200 health response proves process readiness, not parity or
complete exports. A final failed-send counter can miss retry attempts that later
succeed, so retain retry/error logs and readiness evidence too.

## Faults, releases and scripted traffic

`e2e_local.py` injects a `local-profile-canary` service carrying a deliberate `feature_flag.key`
to test cleanup and deduplication. It's for bring-up checks only. Never run it against an
environment used for scored sessions: agents would see the canary service when listing
services.

**Demo fork.** `environment/demo-fork/*.patch` rewords telemetry strings that name a fault or
that models know from the demo's source (0001, and 0003 for ad's CPU and GC helpers, fraud
detection's backlog log and the load generator's homepage reloads), and records each
shipment's destination country on shipping's `/ship-order` span and logs (0002), as a real
shipping service would. `python3 environment/demo_fork.py build` applies them to a fresh,
checksum-verified copy of the pinned source and builds only the patched services with the
demo's own Compose build definitions (with its full overlay, which holds the Kafka services).
Images are tagged `opentelemetry-demo:<demo version>-<patch hash>-<service>`, recorded in
`.local/demo-fork.json`, and used by `local_profile.py prepare --demo-fork`, which refuses a
build from other patches or naming. Agents see image tags in rollout events, so the tags don't
name the benchmark. Flag names stay upstream's: cleanup removes every flag key from telemetry,
and the e2e scan rejects flag names in values and log bodies. Keep the demo's two AI faults and
`emitRawPii` off.

**Schedule.** `observability-mcp-bench schedule --spec runs/incidents.yaml --start <UTC>
--output <schedule JSON>` reads a timeline and an incident catalog and writes every transition,
the anchors questions render from, and a watchdog deadline per incident. Incidents sharing a
service never overlap, at most `max_concurrent` run at once, and each incident's last step must
turn its flags off and clear release env, so the watchdog can re-apply it. With the 15
incidents and the scripted traffic in `questions/scenarios.md`, sessions can start about 5
hours after the environment: the ten incidents that touch checkout can't overlap, so they set
the length (5-minute gaps, 10–15-minute faults and a 30-minute baseline keep it there). An
incident counts only after telemetry shows both its effect and its recovery; a failed injection
is not an agent failure. Releases become Helm values through
`observability_mcp_bench.releases.release_values`: a new `service.version` (restating
`OTEL_RESOURCE_ATTRIBUTES_EXTRA`, which a component override would otherwise drop) plus the
`resource.opentelemetry.io/service.version` pod annotation, which k8sattributes copies onto
kubelet metrics and pod logs.

**Actuator.** `observability-mcp-bench actuate --schedule <schedule JSON> --log <actuator
JSONL> --flag-file <flagd JSON> --compose-file <demo Compose JSON> --project <name>` applies
each transition on time against the local Compose profile: flags by rewriting the flagd file
flagd watches, releases by recreating one service from a separate `-live.json` file with the
new environment. A flag change counts only once flagd serves it: flagd reloads on each write
event of an in-place write and can read the file empty or cut short, then keeps its old flags,
so the actuator asks flagd's OFREP endpoint from the load generator, under the targeting
rule's own context for a targeted switch, and writes again until it matches. Each transition
is retried twice; an incident whose injection still fails has its flags switched off at once
and is logged, and `answer-keys` and `run-questions` exclude its questions rather than score
them. Every scheduled flag is switched off when the run ends, on error and on interrupt too;
`--reset` does only that. `--kubernetes` applies the schedule to the local cluster profile
instead (see that section). Questions and answer keys render from the times the actuator
logged, not the plan (`actuator.applied_anchors`): each transition's `started_at`, since a
checkout or rollout is already over by its `applied_at`. The actuator sleeps in short steps,
because a host can wake a long sleep late. Keep the host awake for the whole run (`caffeinate
-i -s` on macOS): an idle sleep pauses the cluster, freezes its clock and leaves a gap in every
signal. The schedule and the actuator log are kept from the evaluated agent and from the
telemetry sent to vendors.

**Scripted checkouts** (`kind: checkout` actions) run `driver.py` inside the load generator's
container. It runs the locustfile's own setup and checkout task, so the driver's spans, logs,
baggage and User-Agent match a new Locust user's, with the card, currency, address or product
the action sets. It exports no metrics: a second process would add series under the load
generator's resource. Each checkout must end as the action expects (`placed` or `declined`),
and the log records its user, order and trace IDs for questions to render.

**Alert rules.** `observability-mcp-bench alerts create|delete --rules environment/alerts.yaml`
sets up and removes the five rules in a vendor: `--url <SigNoz URL>` with the API key in
`SIGNOZ_API_KEY` for SigNoz, and the options named in each vendor's section above for the
others. `--threshold <rule>=<value>` overrides one. In SigNoz, rules route by org policy with
no channels, so nothing is delivered; the span rules are trace alerts, and a rule on a metric
is a metric alert that fires when any one-minute maximum in the window is over the threshold.
Create refuses if a rule with one of the names exists; delete removes every rule with one of
the names and fails if any is left. SigNoz evaluates rules 2 minutes late; MCP `webUrl` links
use SigNoz's external URL, which the casting sets to `http://localhost:18080`.
