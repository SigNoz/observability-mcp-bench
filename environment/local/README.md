# Local profile

This disposable Apple Silicon profile runs the upstream demo Docker Compose,
SigNoz's official Foundry-generated Docker deployment, the reference copy and
fan-out collector, and the open-source SigNoz MCP server. It makes no model calls.
It checks the pipeline and its parity on one machine; the runs under `runs/` used the
[cluster profile](../README.md#local-cluster-profile), which takes SigNoz's stack from here.

From the repository root:

```sh
python3 environment/local_profile.py prepare
python3 environment/local_profile.py up
python3 environment/e2e_local.py --wait --down
# Explicit teardown, including after an interrupted check:
python3 environment/local_profile.py down
```

`prepare` downloads pinned source/tool archives, checks SHA256, forges official
SigNoz Compose, renders upstream demo Compose with explicit `3.1.0` image and
resource-version tags, and builds the SigNoz MCP server for linux/arm64 with native
Go 1.27+ from the commit `pins.json` names (`mcp_sha`), read with `git archive` from a
clone of [SigNoz/signoz-mcp-server](https://github.com/SigNoz/signoz-mcp-server):

```sh
python3 environment/local_profile.py prepare --mcp-repo /path/to/signoz-mcp-server
```

The binary runs in `busybox:1.37.0` with a 512 MiB memory limit. Docker Compose and
Go are required; Python uses only its standard library. A cold image pull can take
tens of minutes; bring-up allows up to one hour for image downloads and uses a
separate five-minute container health deadline.

`--mcp-ref <commit-or-branch>` builds another commit. Source archives are cached by
resolved commit, and `.local/mcp-build.json` records the source, the resolved commit
and the binary's hash. `prepare` never edits the MCP clone. A pin set that names a
release (`mcp_version` with its checksums) installs that release's official
Linux/arm64 archive with `gh release download` instead, and verifies the published
checksum manifest, the archive and the extracted binary against the pin set.

The generated runtime Compose manifests are `.local/{copy,signoz,demo}.json`.
They derive from pinned upstream Compose rather than a hand-maintained deployment
fork. Foundry output under `.local/pours/` is preserved; local limits, loopback
ports, network attachments and pinned images are applied to the derived runtime
manifest. Original upstream files remain unchanged. All runtime artifacts stay
under the gitignored `.local/` directory. `pins.json` is the durable pin record.

`up` records Docker's existing container/volume/network inventory before it
creates anything. It starts canonical ClickHouse (creating the shared network),
SigNoz Keeper/ClickHouse, the schema migration job, the SigNoz API and ingester,
then fan-out/MCP and finally the demo. It waits for dependency health and successful
migration completion. A failed bring-up stops its stacks and keeps their volumes, so the
copy's telemetry is not lost.
The root password is generated locally. A SigNoz service-account API key is
created through the session and service-account APIs and stored **only** in
`environment/.env.local` (gitignored, mode 0600). API tokens remain in memory.
Compose passes credentials into the relevant containers; don't dump resolved
Compose or complete Docker inspection output into reports. `down` destroys the
SigNoz metastore and deletes the API key from the local env file.

Ports bind only to loopback:

- Astronomy shop: http://127.0.0.1:18081/
- SigNoz: http://127.0.0.1:18080/
- MCP: http://127.0.0.1:18000/mcp (HTTP, local single-tenant credentials)
- Fan-out OTLP: 14317/14318; health: 13133; metrics: 18888.
- Demo collector health: 13134; metrics: 18889.

Docker projects are `bench-copy`, `bench-signoz`, and `bench-demo`. Compose owns
all containers, named/anonymous volumes and networks. Only the demo collector
and the SigNoz API/ingester join `bench-copy_default` across stacks. Neither
ClickHouse publishes a host port. Containers, volumes and networks that existed
before are outside this profile. `down` deletes only its three projects, in producer-to-consumer
order, with `docker compose down -v`; it checks that no resources bearing its
project labels remain. `.local/cleanup.json` records the baseline comparison.
Downloaded images, sources, and compiled binaries remain cached on disk, not
running. No server, watcher, or native daemon is left behind.

## Services and limits

All requested workload services are retained: checkout, payment, cart,
product-catalog with PostgreSQL, recommendation, shipping, currency, email, ad,
frontend, load-generator, Kafka, accounting and fraud-detection. Quote is required
by shipping; image-provider and Envoy/frontend-proxy support the storefront;
Valkey backs cart; flagd remains for workload behavior but its telemetry is removed
at fan-out. The demo collector receives SDK traces/logs/metrics and scrapes
Postgres, Valkey, Kafka and the ad metrics endpoint once.

Only upstream `compose.yaml` + `compose.full.yaml` are loaded. This excludes the
Jaeger/Grafana/Prometheus/OpenSearch/OpAMP backends and all agent/MCP/chatbot extras.
The flagd UI and telemetry-docs containers are removed with their proxy startup
dependencies because they are unnecessary for shopping/fault questions. The
existing `helm/without-agent.py` removes Locust's three weighted `ask_agent` tasks;
its command explicitly selects that file. Browser traffic is disabled, with five
HTTP shopping users. No other core service is dropped to fit memory.

The demo collector uses `demo-collector.yaml` rather than upstream's backend,
host/Docker-socket, profiles, self-telemetry, and derived-span-metrics pipelines.
It forwards all three signals to the existing cleaned fan-out configuration;
the existing `collector/vendors/signoz.yaml` sends them to `signoz-ingester:4317`.
SDK metrics use cumulative temporality and explicit histogram aggregation.
This local profile does not collect Kubernetes events/pod logs or host metrics;
SDK logs exercise log ingestion. It does not inject faults or run sessions.

Memory caps include swap disabled at the same limit:

| Stack | Cap, MiB | Detail |
|---|---:|---|
| Canonical + fan-out + MCP | 3,328 | ClickHouse 2,048; fan-out 768; MCP 512 |
| SigNoz, including one-shot jobs | 7,808 | ClickHouse 4,608 (server 4,096); API 768; ingester 768; Keeper 1,024; migration 512; script init 128 |
| Demo, 21 services | 4,208 | Per-service caps in `MEMORY_MIB` in `local_profile.py`; Locust 384, Kafka 704 |
| Total | 15,344 | 14.98 GiB, within the 15.10 GiB budget: Docker's 15.60 GiB allocation less 512 MiB for the VM |

`prepare` and `e2e_local.py` read Docker's allocation and fail when the caps exceed it less
512 MiB. With 3,072 MiB (server 2.5 GiB) for SigNoz's ClickHouse and 256 MiB for its Keeper, a
cluster run of several hours outgrows them: inserts time out, the Keeper's session expires, and
SigNoz drops and duplicates data. The cluster profile
(`k8s_profile.py --with-signoz`) also runs the demo's pods, with about 6.2 GiB of limits outside
this budget, so its caps overcommit Docker's memory. With these SigNoz limits and everything
running, the VM still had about 7.7 GiB available.

Both ClickHouses have bounded server/query memory and background pools. SigNoz
uses a custom `config-0-0.yaml` basename, so the pinned ClickHouse release needs
its fragment in `config-0-0.d/`; `e2e_local.py` verifies the applied server settings. The
collector memory limiters and Go memory targets sit below container caps. The
profile is intended for light laptop traffic; fault-induced memory growth can
correctly exhaust a service limit. It is not a throughput sizing result.

## Repeated checks and evidence

`e2e_local.py --wait` samples `docker stats --no-stream` and both collectors'
refusal, queue, and failed-send counters, with a 30-second pause between samples
plus the time needed for Docker stats. It waits for three
**disjoint** five-minute windows after healthy bring-up, plus 120 seconds to
settle, then repeats the complete parity read after 30 seconds to require stable
counts (about 17.5 minutes). Use `--down` for automatic teardown in its `finally`
block. A plain run without `--wait` requires that history already exists.

The check sends one read-only invalid-product lookup (HTTP 500) per active window
to exercise nonzero error-span parity without changing flags or database state.
It sends a uniquely identified OTLP canary twice, with reversed attribute
order on retry, across traces/logs/all five metric types. It also sends copies
identified as flagd and copies with flagd RPC identities under an application
service. It checks all seven dedup views against raw receipt counts,
two subsecond metric points, retained exception events, absence of cleaned keys
and flagd identity in both databases, all three demo signals, and an actual
`initialize`, paginated `tools/list`, and successful MCP calls to
`signoz_list_services`, `signoz_search_logs`, `signoz_search_traces`, and
`signoz_list_metrics`. The service check requires all 13 core services, log and
trace reads require nonempty checkout data, and metric discovery requires
`demo.payment.transactions`. For a release build, the runtime MCP version must match the pin.
Canary data is excluded from workload parity windows.

Parity uses half-open timestamp windows and groups by service. Canonical counts
come from `otel.traces_dedup`; SigNoz counts come through its authenticated
`/api/v5/query_range` ClickHouse SQL API against its trace index. Error parity
compares the OTLP status ERROR (`StatusCode='Error'` / `status_code=2`), not a
vendor-derived HTTP/error heuristic. Every service/count/error delta is recorded;
nonzero deltas fail the check. Canonical receiver refusal, queue overflow and
canonical send failures invalidate it. Vendor failed-send attempts are retained
as diagnostics because retries may recover.

`e2e_local.py` writes its credential-free final evidence to `local/last-run.json`, which
is not tracked. Raw memory and counter samples are in `.local/memory.json` and
`.local/counters.json`. Run
`python3 environment/local_profile.py stats` or `status` for a current snapshot.

Sources: [demo 3.1.0 Compose](https://github.com/open-telemetry/opentelemetry-demo/tree/3.1.0),
[official SigNoz Docker deployment](https://signoz.io/docs/install/docker/),
[Foundry v0.5.0](https://github.com/SigNoz/foundry/tree/v0.5.0), and the MCP
repository's `tests/fixtures/signoz.py` for the session/service-account API flow.
SigNoz `v0.151.0` runs with collector `v0.144.18`; both runtime images use
registry-resolved manifest-list digests. Foundry `v0.5.0` adds a logs normalizer and a
filter dropping data over 15 days old to the ingester; the lock is regenerated by the same
`foundryctl forge` invocation in `prepare`. Foundry binaries are cached per version
(`.local/foundryctl-<version>`). The cluster values under `environment/helm/` configure
only the demo and its collectors.

### Pin sets

`prepare --pins <file>` prepares another pin set; `up` and the cluster profile then check
against the set last prepared (`.local/pins.json`), and a plain `prepare` returns to
`pins.json`. A pin set may name Compose projects of its own (`projects`) and its own casting
(`casting`), whose `metadata.name` must equal the SigNoz project.
`signoz-v0.151.0-20261123/pins.json` is the default set with the projects
`bench-copy-20261123` and `bench-signoz-20261123`: the names the SigNoz run under `runs/`
used, so that it started from new, empty volumes. Foundry names its lock `casting.yaml.lock`
beside the casting whatever the casting's name, so each set keeps its casting in its own
folder. `signoz-memory.xml` goes in the override directory named after `CLICKHOUSE_CONFIG`.
`signoz-v0.117.0-20261124b/pins.json` pins SigNoz v0.117.0 with collector v0.144.2, Foundry
v0.2.6 and the MCP server's v0.1.0 release, with the projects `bench-copy-20261124b` and
`bench-signoz-20261124b`: the set the SigNoz v0.117.0 run under `runs/` used. That release has
no service accounts, so `up` gives the MCP server a personal access token of the admin user.

```sh
python3 environment/local_profile.py prepare --demo-fork \
  --mcp-repo /path/to/signoz-mcp-server --pins local/signoz-v0.151.0-20261123/pins.json
python3 environment/k8s_profile.py prepare --demo-fork --with-signoz
python3 environment/k8s_profile.py up
```
