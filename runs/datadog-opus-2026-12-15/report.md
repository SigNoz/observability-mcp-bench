# Datadog with Opus 5.5

> **Configuration.** Each question uses the answer key from its own workload. The client refused three i11-release-check attempts before the first model turn. Their answer fields show the client message. They count toward the full correct-answer rate but are excluded from answer quality. On i1-what-changed and i11-what-changed, deployment events named a version from an earlier workload. Spans in the scored windows showed a different predecessor. All six failures stand. Counting all six as passes would give an upper bound of 180 of 192 (93.75%).

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| opus | claude-opus-5-5 | 91% (174 of 192) | 153 / 21 | 92% | 9% | 0 | 7.0 | 8.0 | 208408 | 50.7 | $0.423 | $0.512 |

| Tag | opus |
|---|---|
| capability:alert-history | 100% |
| capability:alert-inventory | 100% |
| capability:alert-triage | 89% |
| capability:attribute-aggregation | 100% |
| capability:attribute-extraction | 100% |
| capability:attribute-lookup | 100% |
| capability:before-after | 100% |
| capability:change-correlation | 60% |
| capability:change-detection | 100% |
| capability:content-search | 100% |
| capability:counting | 100% |
| capability:critical-path | 100% |
| capability:database | 89% |
| capability:deduplication | 100% |
| capability:dependency-failure | 100% |
| capability:dependency-mapping | 100% |
| capability:distinct-count | 100% |
| capability:error-analysis | 100% |
| capability:error-grouping | 100% |
| capability:group-by | 100% |
| capability:high-cardinality | 100% |
| capability:identifier-search | 100% |
| capability:impact-analysis | – |
| capability:inventory | 83% |
| capability:kubernetes | 73% |
| capability:latency-analysis | 100% |
| capability:log-search | 100% |
| capability:memory | 0% |
| capability:messaging | 93% |
| capability:metric-usage | 100% |
| capability:missing-telemetry | 100% |
| capability:multi-signal | 94% |
| capability:percentiles | 89% |
| capability:ranking | 67% |
| capability:ratios | 89% |
| capability:red-metrics | 56% |
| capability:relative-time | 100% |
| capability:release-check | 100% |
| capability:restarts | 100% |
| capability:root-cause | 92% |
| capability:schema-discovery | 100% |
| capability:segment-comparison | 67% |
| capability:slo | 67% |
| capability:trace-analysis | 100% |
| capability:trace-correlation | 92% |
| capability:trend | 100% |
| capability:usage | 100% |
| capability:version-comparison | 33% |
| difficulty:easy | 98% |
| difficulty:hard | 89% |
| difficulty:medium | 88% |
| incident:I1 | 83% |
| incident:I10 | 100% |
| incident:I11 | 67% |
| incident:I12 | 92% |
| incident:I13 | 100% |
| incident:I14 | 33% |
| incident:I2 | 93% |
| incident:I3 | 67% |
| incident:I4 | 100% |
| incident:I5 | 100% |
| incident:I6 | 100% |
| incident:I7 | 100% |
| incident:I8 | 100% |
| incident:I9 | 100% |
| incident:S1 | 100% |
| incident:none | 96% |
| set:public | 91% |
| signal:alerts | 94% |
| signal:kubernetes | 73% |
| signal:logs | 97% |
| signal:metrics | 83% |
| signal:traces | 91% |
| task_type:aggregation | 88% |
| task_type:investigation | 86% |
| task_type:lookup | 98% |
| task_type:verification | 100% |

| Question | opus |
|---|---|
| cart-distinct-users | clean pass, clean pass, clean pass |
| checkout-alert-firings | recovered pass, clean pass, recovered pass |
| checkout-health | clean pass, clean pass, clean pass |
| checkout-slowest-call | clean pass, clean pass, clean pass |
| consumer-lag-alerts | recovered pass, clean pass, recovered pass |
| discover-destination-attribute | clean pass, clean pass, clean pass |
| discover-gc-metric | clean pass, clean pass, clean pass |
| discover-order-attributes | clean pass, clean pass, clean pass |
| find-order-by-tracking-id | clean pass, clean pass, clean pass |
| i1-count-failures-by-message | recovered pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | recovered pass, clean pass, recovered pass |
| i1-error-budget | recovered pass, clean pass, fail |
| i1-fix-release-check | clean pass, clean pass, clean pass |
| i1-release-check | clean pass, clean pass, clean pass |
| i1-triage-checkout-alert | clean pass, clean pass, recovered pass |
| i1-verify-fix | clean pass, clean pass, clean pass |
| i1-what-changed | fail, fail, fail |
| i10-diagnose-ad-stalls | clean pass, clean pass, clean pass |
| i10-gc-passes | clean pass, clean pass, clean pass |
| i11-orders-despite-errors | clean pass, clean pass, clean pass |
| i11-release-check | infrastructure, infrastructure, infrastructure |
| i11-triage-cart-alert | clean pass, clean pass, clean pass |
| i11-what-changed | fail, fail, fail |
| i12-diagnose-fraud-backlog | clean pass, fail, clean pass |
| i12-duplicate-events | clean pass, clean pass, clean pass |
| i12-lag-trend | clean pass, clean pass, recovered pass |
| i12-queue-wait | clean pass, clean pass, clean pass |
| i13-cache-hits | clean pass, clean pass, clean pass |
| i13-verify-fix | clean pass, clean pass, clean pass |
| i13-what-changed | clean pass, recovered pass, clean pass |
| i14-diagnose-traffic-jump | clean pass, clean pass, fail |
| i14-frontend-health | fail, fail, fail |
| i2-diagnose-slow-product-pages | clean pass, clean pass, clean pass |
| i2-getproduct-p95 | clean pass, clean pass, clean pass |
| i2-latency-trend | clean pass, clean pass, recovered pass |
| i2-triage-latency-alert | fail, clean pass, clean pass |
| i2-verify-fix | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | clean pass, clean pass, clean pass |
| i3-memory-growth | fail, fail, fail |
| i3-pod-restarts | clean pass, clean pass, clean pass |
| i4-count-lookups-and-checkouts | clean pass, clean pass, clean pass |
| i4-diagnose-product-errors | clean pass, clean pass, clean pass |
| i4-find-product-errors | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | clean pass, clean pass, clean pass |
| i6-diagnose-shipping-slowdown | clean pass, clean pass, clean pass |
| i7-release-check | clean pass, clean pass, clean pass |
| i8-ad-failure-share | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | clean pass, clean pass, clean pass |
| i8-release-check | clean pass, clean pass, clean pass |
| i8-verify-fix | recovered pass, clean pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, clean pass |
| i9-ad-latency | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | recovered pass, fail, clean pass |
| intl-order-shipping | clean pass, clean pass, clean pass |
| list-alert-rules | recovered pass, recovered pass, recovered pass |
| list-k8s-deployments | fail, clean pass, clean pass |
| list-trace-services | clean pass, clean pass, clean pass |
| map-checkout-dependencies | clean pass, clean pass, recovered pass |
| map-product-catalog-callers | clean pass, clean pass, clean pass |
| order-value-by-currency | recovered pass, clean pass, clean pass |
| s1-count-expired-cards | clean pass, recovered pass, clean pass |
| s1-explain-trace | clean pass, clean pass, clean pass |
| s1-order-shipping | clean pass, clean pass, clean pass |
| s1-user-checkout-failed | clean pass, recovered pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass |
