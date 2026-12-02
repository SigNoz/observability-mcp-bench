# Scenarios for the public questions

Mechanisms are checked against the OpenTelemetry Demo 3.1.0 source (commit `dedc0178`). The 65
question files are in `public/`, each with reference SQL over the reference copy of the
telemetry. Questions that need Kubernetes need the cluster profile.

## The first 30 questions by intent

The first 30 questions cover 17 intents. The last column counts the vendors, of 14, whose
assistant and MCP docs show an example prompt of that intent (Datadog, Grafana, New Relic,
Dynatrace, Honeycomb, Elastic, Dash0, Sentry, Splunk, Coralogix, Chronosphere, Axiom, Last9,
Better Stack), checked against benchmark task sets (o11y-bench, hdx-eval, Sentry's MCP evals,
Elastic's assistant evals, AIOpsLab, ITBench, OpenRCA). No vendor publishes how often each
question is asked, so the column measures presence, not frequency.

| Intent | Questions | Vendors (of 14) |
|---|---|---|
| diagnose-errors | 4 | 11 |
| verify-change | 3 | 10 |
| list-and-describe-resources | 2 | 12 |
| count-and-breakdown | 2 | 8 |
| find-by-content | 2 | 7 |
| service-health | 2 | 12 |
| find-by-identifier | 2 | 3 |
| triage-alert | 2 | 6 |
| diagnose-latency | 2 | 10 |
| infra-metrics | 2 | 7 |
| inspect-trace | 1 | 9 |
| latency-stats | 1 | 7 |
| discover-schema | 1 | 5 |
| trend-and-change | 1 | 6 |
| map-dependencies | 1 | 8 |
| missing-telemetry | 1 | 4 |
| usage-and-cost | 1 | 3 |

Across those 30, at least:
- 2 comparisons across versions, pods or segments;
- 2 database questions;
- 3 that need more than one signal;
- 2 Kubernetes questions;
- 1 exception grouping;
- half answerable from logs.

Out of scope: incidents and on-call, RUM, profiling, LLM observability, security, and SLO
objects.

The other 35 questions were written by incident, as listed below, and the full set of 65 is
not an exact fit to this mix.

## Environment changes these need

1. **Versioned releases.** The chart sets `service.version=3.1.0` for every service through
   `OTEL_RESOURCE_ATTRIBUTES`; image tags don't change it. Each release sets, per component, an
   `OTEL_RESOURCE_ATTRIBUTES` override with the new version (restating `service.criticality`,
   which a component value otherwise drops) and the pod annotation
   `resource.opentelemetry.io/service.version`, so pod logs carry it too. Flags are global, so a
   fault flips on only after its rollout finishes, unless the fork reads the failure rate from a
   release variable.
2. **Out-of-memory reason.** Enable the k8s_cluster resource attribute
   `k8s.container.status.last_terminated_reason`. A container-limit OOM kill produces no
   Kubernetes OOM event.
3. **Duplicate logs.** Payment, frontend, cart, email and shipping log
   to both OTLP and stdout, so filelog shipped each record twice. Filelog now skips the 16
   services that export OTLP logs (`environment/helm/demo.values.yaml`).
4. **Fork rewording.** `environment/demo-fork/` rewords every telemetry string that
   named a fault or that models know from the demo's source, in payment, product catalog,
   shipping, checkout, ad, recommendation and cart. Local releases recreate the container, so
   callers see a few seconds of connection errors; Kubernetes rolling updates don't.
5. **Flag control.** `productCatalogFailure` turns on by editing its targeting rule, not
   `defaultVariant`.
6. **Driver.** `environment/driver.py` runs the locustfile's own checkout task inside the
   load generator's container, so its spans, logs, baggage and User-Agent match a new Locust
   user's; only the card, currency, address and product it's given set it apart. The actuator
   sends checkouts at scheduled times (`kind: checkout` actions) and logs each one's user, order
   and trace IDs, which questions render from. Declines are spaced at least one alert window
   apart (change 8).
7. **Flag names.** Shipping logs every flag evaluation with underscore keys
   (`feature_flag_key`). Cleanup drops those records and keys; the smoke check and a local run
   with real demo traffic found none left.
8. **Alert rules in every vendor.** `environment/alerts.yaml` defines five rules each adapter
   creates before warm-up and deletes at teardown: three on server spans and two on the Kafka
   consumer lag gauge. Questions that use them list the rules in
   their `starting_state`. The error rules count failed server spans (more than 2 in 5
   minutes), not a ratio: at the demo's volume one declined card is 5–20% of checkout's server
   spans in a window. The two backlog rules fire when a consumer group's lag is above 1,000
   records: fraud detection's does in I12, and no incident is meant to make accounting's fire.
   Sentry takes no metrics and gets only the three span rules. Each vendor's adapter creates
   them (`observability-mcp-bench alerts`).
9. **Shipping destination.** Upstream, no span or log named a shipment's destination, so
   I6's "which orders" had no evidence. Fork patch 0002 adds
   `demo.shipping.destination.country` to `/ship-order`'s span and shipping's logs.

## Incidents

Times are offsets from the run's fault schedule. An incident counts only once its effect and
recovery show in the reference ClickHouse copy.

### I1. A payment release breaks checkout

`paymentFailure` after a payment rollout. Payment's charge span fails with "Payment request
failed. Invalid token" and payment logs a WARN. The frontend logs an INFO "Checkout payment
declined" and returns 422; checkout logs nothing. The fix is a second rollout with the flag off.
Locally at 50%, 7 of 12 checkout order spans were errors, and the proxy recorded each 422
without marking it as an error.

- diagnose-errors: "Checkouts started failing at about {I1.start}. What's causing it?" Critical:
  payment's charge failures. Major: they began with the payment release.
- verify-change: "Checkout errors rose at about {I1.start}. What changed shortly before?"
  Critical: the payment {v+1} rollout. Compares versions.
- verify-change: "Payment {v+2} went out at {I1.fix}. Did it stop the checkout failures?"
  Critical: yes. Minor: failure counts before and after.
- count-and-breakdown: "How many checkout attempts failed between {I1.start} and {I1.end},
  grouped by error message?" Exception grouping, checked by code.
- service-health: "Against a 99.5% checkout success target over {day}, how much of the error
  budget did failures use?" Checked by code.
- triage-alert: "The 'Checkout error rate high' alert fired during {I1}. Is it real, and what
  caused it?" Critical: real; payment's charge failures after the payment release. The rule
  watches checkout's server spans, because declines reach the proxy as 422s, not 5xx.

### I2. Product catalog lock contention

`productCatalogLockContention`. While it's on, product catalog takes an exclusive lock on its
products table every 10 seconds and holds it for 30, so nearly every catalog read waits;
recommendation and checkout slow down too. It clears within 30 seconds of switching off. There
are no database-side metrics. Locally, GetProduct's p95 reached about 29 seconds, spent in
`sql.conn.query` spans; the lock holder appears as short root `sql.conn.*` spans.

- diagnose-latency: "Product pages were slow between {I2.start} and {I2.end}. Why?" Critical:
  product catalog's database reads were waiting on a lock, not on load. Database question.
- latency-stats: "What was the p95 of product catalog's GetProduct during {I2}, and in the hour
  before?" Checked by code. Database question.
- trend-and-change: "When did the p95 latency of product catalog's GetProduct start rising,
  and when did it recover?" The operation and statistic are named: the key is that series,
  and a sound answer on another one could miss it by minutes.
  Checked by code, within minutes.
- verify-change: "Product catalog was patched at {I2.fix}. Is GetProduct latency back to its
  earlier level?"
- triage-alert: "The 'Product catalog latency high' alert fired during {I2}. Is it real, and
  what caused it?" Critical: real; reads waiting on a table lock.

### I3. Email memory leak and restarts

`emailMemoryLeak` makes each order email up to 10,000 times larger and keeps every sent email,
against email's 100 MiB limit. It restarts until the flag goes off, so the schedule switches it
off after the Nth restart. The catalog uses the flag's 1000× variant: at 10000× email runs out of
memory between 20-second kubelet scrapes, so no sample shows it near its limit. While email is
down, checkout logs a WARN "failed to send order confirmation".

- infra-metrics: "Which pods restarted in {window}, how often, and why?" Critical: email, N
  times, memory at its limit. Kubernetes, more than one signal.
- infra-metrics: "Is any container leaking memory between {a} and {b}? If so, which one, and
  how much did its working-set memory climb?" Critical: email is the leak. Major, checked by
  code: its climb from the window's start to its peak. Kubernetes.
- diagnose-errors: "Checkout logged warnings about order confirmations between {a} and {b}.
  Why?" Critical: the email service kept restarting after running out of memory. More than one
  signal.

### I4. One product fails to load

`productCatalogFailure`: GetProduct fails for one product only, and checkouts with it in the cart
fail too. Product catalog writes no log; the frontend logs an ERROR "API request failed" with the
product's URL path.

- diagnose-errors: "Some product pages return errors since {I4.start}. Why?" Critical: lookups
  of one product fail in product catalog.
- find-by-content: "Find the errors logged for failed product page loads in {I4}. Which product
  were they for?" Checked by code.
- count-and-breakdown: "How many product lookups failed in {I4}, and how many checkouts failed
  because of them?" Checked by code.

### I5. Checkout can't reach payment

`paymentUnreachable`: checkout dials a wrong address and its calls fail with "Unavailable: name
resolver error: produced zero addresses"; payment emits nothing. The frontend logs an ERROR
"Checkout failed to place order" and returns 500. Checkout opens a connection per request and
never closes it, so watch its 32 MiB limit.

- diagnose-errors: "Every checkout failed between {I5.start} and {I5.end}. What happened?"
  Critical: checkout couldn't connect to payment; payment itself was healthy.

### I6. International shipping slows down

`intlShippingSlowdown` delays shipping's `/ship-order` for non-US addresses only, and shipping
logs "Waiting on customs pre-clearance for international shipment". The fork records the
destination country on the span and logs (change 9). One of Locust's nine customers is
Canadian; the driver adds more non-US orders.

- diagnose-latency: "Shipping got slow for some orders since {I6.start}. Which orders, and
  why?" Critical: only non-US destinations. Compares segments.

### I7. One service's logs stop

A quote rollout with `OTEL_LOGS_EXPORTER=none`: its OTLP logs stop while traces and metrics
continue. Filelog skips quote's stdout access lines (change 3), so its logs really stop.

- Live, `i7-release-check`: "We released a new version of quote about 10 minutes ago, with
  changes to its telemetry setup. Was it a clean release?" Critical: its logs stopped with the
  release. The asker says what they know about the release, which points at telemetry.

## I8–I15

Questions in an incident tend to pass or fail together, so incidents, not questions, set the
sample size. These eight use the demo's remaining flags plus a release; `imageSlowLoad` needs a browser and cart has no
readiness probe, so `failedReadinessProbe` does nothing. Fork patch 0003 rewords what still named
a fault: ad's CPU and GC helpers (and their `problempattern` logger names), fraud detection's
backlog log, and the load generator's homepage span and log. Ad has a 1-CPU limit so its CPU
fault stays in its own container.

Effects below are as measured on the local cluster. Questions are listed by file name under
each incident.

### I8. An ad release fails one request in ten

An ad release, then `adFailure`: about one GetAds call in ten throws UNAVAILABLE. The span's
status has no message; UNAVAILABLE is on its Error event. Ad logs a WARN "GetAds Failed with
status Status{code=UNAVAILABLE...}" and the frontend's `/api/data` fails with it. At ad's ~10
calls a minute that is about one failure a minute. The fix is a second release with the flag off.

`i8-diagnose-ad-errors`, `i8-ad-failure-share`, `i8-verify-fix`, and live, `i8-release-check`.
`i8-ad-failure-share` asks about ad's GetAds requests by name: ad's metrics scrapes are server
spans too, and the key doesn't count them.

### I9. Ad burns CPU

`adHighCpu` starts four busy threads until the flag goes off; ad logs "Refreshing ad relevance
scores" per request. Ad's container CPU went from ~0 to its 1-core limit, the JVM reported 100%
utilization, its request rate stayed level and GetAds' p95 rose from 8.5 to 40 ms.

`i9-ad-cpu`, `i9-ad-latency`.

### I10. Ad stalls on full garbage collections

`adManualGc`: at most every 10 seconds a GetAds call fills the heap to 90% and runs ten full
collections before answering. GetAds' p95 went from ~10 ms to 1.5–2.7 s while its median stayed
low; `jvm.gc.duration`'s major-GC count rose from 1 to 342. Ad logs a WARN "Heap pressure
detected, requesting a full garbage collection" and INFOs "Requesting a full garbage collection,
next one in 10 seconds." and "Full garbage collections took: N ms". Ad was OOMKilled once, when
the fault first filled its heap.

`i10-diagnose-ad-stalls`, `i10-gc-passes`.

### I11. Cart can't clear carts

A cart release, then `cartFailure` at 50%: half of EmptyCart calls go to a cart-store replica
that doesn't exist and fail with "Can't access cart storage. ... Wasn't able to connect to
redis"; cart logs an Error "Wasn't able to connect to redis". Checkout ignores the error, so
every order still went through with its cart left uncleared. Cart's failed server spans make the
"Cart error rate high" alert fire.

`i11-triage-cart-alert`, `i11-what-changed`, `i11-orders-despite-errors`, and live,
`i11-release-check`.

### I12. Order events back up in Kafka

`kafkaQueueProblems`: checkout logs "Republishing backlog of order events" and publishes each
order event 101 times, though only the first has a producer span; fraud detection logs "Running
extended fraud screening on order" and takes a second per record. Accounting logs "Duplicate
order received, skipping." for the copies (100 per order). Fraud detection's
`kafka.consumer_group.lag_sum` rose to 2,121 in six minutes and cleared within a minute of the
flag going off.

`i12-diagnose-fraud-backlog`, `i12-duplicate-events`, `i12-lag-trend`, and
[`i12-queue-wait`](#aggregates-over-span-attributes).

### I13. A recommendation release leaks memory

A recommendation release, then `recommendationCacheFailure`: on a cache miss (half of requests)
recommendation appends the product list to an in-memory cache and grows it by a quarter, so
`demo.product.count` on `get_product_list` spans grows geometrically, from 10 to 39,075 in 12
minutes, and "get_product_list: cache hit" and "cache miss" logs appear. Recommendation serves
only ~5 requests a minute, so latency and memory barely moved in 12 minutes; the full run gives
it 30. Recommendation exports each log line twice (two OTLP handlers), so raw log counts are
double the span counts; answers count each request once. The fix is a release with the flag off.

`i13-what-changed`, `i13-verify-fix`, `i13-cache-hits`.

`i13-cache-hits` asks what share of requests hit the cache, not how many hit and missed: the
doubled log lines double a count taken from logs and leave the share as it is. In
`i13-what-changed` the unbounded growth is a major check and the new caching the critical one.

`i13-verify-fix` names the symptom: "After its last release, recommendation started handling
much larger product lists per request. Another version went out at about {fix}. Are the lists
back to their earlier size?" Latency and memory barely move in this incident, so a question that
asked only whether recommendation was back to normal would leave out what the asker knows.

### I14. A homepage traffic surge

`loadGeneratorFloodHomepage`: each Locust user loads the homepage 100 times per task under a
`user_index_reload` span. The homepage is cheap, so nothing breaks: homepage requests ran at
~470 times their usual rate and the frontend served ~16 requests a second with no errors, its
p95 falling to 5 ms. Questions ask what the jump is, not why things are slow.

`i14-diagnose-traffic-jump`, `i14-frontend-health`.

### I15. One service's traces stop

An accounting release with `OTEL_TRACES_EXPORTER=none`: its traces stop while its logs and
container metrics continue, the counterpart of I7. It still consumes and records orders.

It runs in the schedule as one more release; the questions do not cover it.

### Questions without an incident

On the baseline: `list-k8s-deployments`, `discover-gc-metric`,
`discover-destination-attribute`, `map-product-catalog-callers`, `checkout-slowest-call`,
`checkout-health`, `inspect-slowest-checkout`. On scripted orders: `find-order-by-tracking-id`
(S1) and `intl-order-shipping` (I6's international orders).

### Aggregates over span attributes

Each aggregates a span attribute the demo already emits, so none needs an incident of its own
or an environment change.

- `i12-queue-wait` (I12), latency-stats: the median and p95 of `kafka.record.queue_time_ms`,
  an integer, on fraud detection's `orders process` spans, for the backlog and for the hour
  before. The text doesn't name the attribute. No log or metric holds the wait. Not scored when
  either window holds fewer than 100 of those spans; an ordinary hour holds 150 to 250.
- `cart-distinct-users`, count-and-breakdown: cart's AddItem calls over the whole run and the
  distinct `user.id` values on them. It is the plain "how many unique users" form of a count.
  Cart's logs carry the same user ID, so logs are a second way to
  the answer. Not scored when the window has no AddItem call or one without a user ID.
- `order-value-by-currency`, count-and-breakdown: completed orders over the whole run with the
  average and p95 of `demo.order.amount`, a decimal, in each currency. The count, average
  and p95 are graded for USD and CAD. Every other currency the run holds must be named with its
  order count; the scripted traffic places two EUR orders and one JPY order. Not scored when USD
  or CAD has fewer than 50 completed orders.

### Alert history

- `checkout-alert-firings`, triage-alert: how many separate times 'Checkout error rate high'
  fired over the whole run, when it first fired and when it last cleared. An on-call lead asks
  this to tell one long outage from repeated pages. It uses one of the three rules every vendor holds.
  It has the window of `list-alert-rules` and reads the same spans, so a run's parity check
  keeps or drops the two together. The key evaluates the rule per minute over the reference
  copy, as `list-alert-rules` does, and counts runs of consecutive minutes. Firings that clear
  for five minutes or less may each be counted as one or as separate, so every count in between
  is accepted, and times are held to five minutes, the rule's own window: a vendor can record a
  transition some minutes after the copy's minute (SigNoz does about three minutes after).
  Not scored when the alert never fired or had not cleared five minutes before the run's end.

### Alerts on a metric

- `consumer-lag-alerts`, list-and-describe-resources: whether any alert watches Kafka consumer
  lag, which consumer groups are covered and at what lag each fires. Someone reviewing the
  fraud-detection backlog asks this to see which consumers of the orders topic would have paged.
  The answer is the two backlog rules in `environment/alerts.yaml`, `Fraud detection backlog
  high` and `Accounting backlog high`, each above 1,000 records. Naming each is critical and the
  thresholds are major, so an answer with both rules and no threshold still passes. Fraud
  detection's rule fires during I12; accounting's has no history, as most rules do not, so a
  tool that shows only alerts that fired finds one of the two. The answer does not depend on
  that: both rules exist whether or not accounting's ever fires. `list-alert-rules`
  asks only for the checkout, cart and product catalog rules. The reference
  path keys nothing: it only finds the gauge for both groups, which also marks the question as
  reading metrics, so it is not applicable to Sentry. Sentry's own run report still scores it,
  as it does every metric question, and a truthful "no such alert" fails there: Sentry cannot
  hold these rules, so the shop could not have the alert it is asked about.

### Live release checks

Someone who has just shipped asks whether it went well, in words relative to now ("about 10
minutes ago") with no timestamps. These are asked during the run, a fixed time after the
release (`ask` in the question; `run-questions --live`), and each variant's three passes are
asked at once.

- `i1-release-check`, 10 minutes after payment's release: no; payment's charges fail and
  checkouts with them, from a few minutes after the release.
- `i1-fix-release-check`, 5 minutes after payment's next release: yes; charges succeed, and it
  ended the earlier failures.
- `i8-release-check`, 10 minutes after ad's release: not healthy; about one GetAds call in ten
  fails with UNAVAILABLE, a partial failure.
- `i11-release-check`, 10 minutes after cart's release: yes, it broke EmptyCart for about half of
  calls, though orders still go through.
- `i7-release-check`, 10 minutes after quote's release: not clean; quote serves normally but its
  logs stopped with the release.

## Scripted traffic, no fault

The frontend passes the checkout request body through, so the driver controls the card,
currency, address and product. It draws the user ID as Locust does and logs it. Email isn't recorded unless `emitRawPii` is on, which also puts card
numbers on all traffic, so questions use user and order IDs.

- find-by-identifier: "User {user_id} says their checkout at about {t} failed. What happened?"
  The driver pays with an expired card; payment rejects it with "The credit card (ending NNNN)
  expired on M/YYYY" and logs a WARN. `user.id` on checkout's span links the trace to the
  rejection. More than one signal.
- find-by-identifier: "What shipping cost and tracking ID did order {order_id} get?" Checkout's
  span and its "order placed" log carry `demo.order.id`, `demo.shipping.amount` (in the user's
  currency) and `demo.shipping.tracking.id`.
- find-by-content: "How many checkouts were rejected for expired cards in {window}, and with
  which card endings?" Counts rejections, not log lines, since each is logged up to four times.
  Locust's cards expire in 2039, so all of them come from the driver.
- inspect-trace: "Explain trace {trace_id}. Which service spent the most time?" The driver sends
  a valid `traceparent`, which the proxy continues, and exports its own root span.
- usage-and-cost: "Which three services produced the most log records in {window}?" Counts
  records as vendors receive them.
- service-health: "Give me the frontend's request rate, error rate and p95 latency in
  {baseline}." Checked by code.
- list-and-describe-resources: "Which services sent traces in {window}?" Checked as a set.
- list-and-describe-resources: "List the alert rules for checkout, cart and product catalog,
  and say which fired between {a} and {b}." Checked as a set, computed from the copy; all three
  fire in a full run (cart in I11).
- discover-schema: "Which attributes on checkout's order spans carry the order ID and the
  user's selected currency?" `demo.order.id` and `demo.user_context.selected_currency`.
- map-dependencies: "Which services does checkout call, and which consume its order events?"
  Checked as a set: cart, product catalog, currency, shipping, payment and email; accounting
  and fraud-detection consume the `orders` topic it produces to.
