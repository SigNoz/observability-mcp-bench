# Grafana with Opus 5.5

> **Configuration.** The first workload supplied 64 questions. Only i3-memory-growth used a fresh workload for all three attempts and its answer key. The two largest memory increases were too close on the first workload. Both used a 512 MiB limit for the ad container. One consumer-lag answer remains unresolved because two judge quotes joined separate table cells. It counts as a non-pass. Counting it as a pass would raise the total from 184 to 185 of 195.

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| opus | claude-opus-5-5 | 94% (184 of 195) | 137 / 47 | 96% | 5% | 0 | 9.0 | 12.0 | 132498 | 40.9 | $0.283 | $0.370 |

| Tag | opus |
|---|---|
| capability:alert-history | 100% |
| capability:alert-inventory | 83% |
| capability:alert-triage | 100% |
| capability:attribute-aggregation | 100% |
| capability:attribute-extraction | 100% |
| capability:attribute-lookup | 92% |
| capability:before-after | 100% |
| capability:change-correlation | 100% |
| capability:change-detection | 100% |
| capability:content-search | 100% |
| capability:counting | 100% |
| capability:critical-path | 67% |
| capability:database | 100% |
| capability:deduplication | 100% |
| capability:dependency-failure | 100% |
| capability:dependency-mapping | 100% |
| capability:distinct-count | 100% |
| capability:error-analysis | 100% |
| capability:error-grouping | 100% |
| capability:group-by | 100% |
| capability:high-cardinality | 100% |
| capability:identifier-search | 92% |
| capability:impact-analysis | 100% |
| capability:inventory | 100% |
| capability:kubernetes | 80% |
| capability:latency-analysis | 100% |
| capability:log-search | 100% |
| capability:memory | 0% |
| capability:messaging | 100% |
| capability:metric-usage | 67% |
| capability:missing-telemetry | 100% |
| capability:multi-signal | 100% |
| capability:percentiles | 89% |
| capability:ranking | 50% |
| capability:ratios | 100% |
| capability:red-metrics | 78% |
| capability:relative-time | 100% |
| capability:release-check | 100% |
| capability:restarts | 100% |
| capability:root-cause | 95% |
| capability:schema-discovery | 100% |
| capability:segment-comparison | 83% |
| capability:slo | 100% |
| capability:trace-analysis | 67% |
| capability:trace-correlation | 100% |
| capability:trend | 100% |
| capability:usage | 100% |
| capability:version-comparison | 100% |
| difficulty:easy | 98% |
| difficulty:hard | 100% |
| difficulty:medium | 91% |
| incident:I1 | 100% |
| incident:I10 | 100% |
| incident:I11 | 100% |
| incident:I12 | 100% |
| incident:I13 | 100% |
| incident:I14 | 67% |
| incident:I2 | 100% |
| incident:I3 | 67% |
| incident:I4 | 100% |
| incident:I5 | 100% |
| incident:I6 | 100% |
| incident:I7 | 100% |
| incident:I8 | 100% |
| incident:I9 | 100% |
| incident:S1 | 87% |
| incident:none | 92% |
| set:public | 94% |
| signal:alerts | 94% |
| signal:kubernetes | 80% |
| signal:logs | 95% |
| signal:metrics | 87% |
| signal:traces | 96% |
| task_type:aggregation | 89% |
| task_type:investigation | 97% |
| task_type:lookup | 94% |
| task_type:verification | 100% |

| Question | opus |
|---|---|
| cart-distinct-users | clean pass, clean pass, clean pass |
| checkout-alert-firings | clean pass, clean pass, clean pass |
| checkout-health | clean pass, clean pass, clean pass |
| checkout-slowest-call | fail, fail, fail |
| consumer-lag-alerts | clean pass, unresolved, clean pass |
| discover-destination-attribute | clean pass, clean pass, clean pass |
| discover-gc-metric | recovered pass, clean pass, recovered pass |
| discover-order-attributes | clean pass, clean pass, recovered pass |
| find-order-by-tracking-id | recovered pass, recovered pass, recovered pass |
| i1-count-failures-by-message | clean pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | clean pass, clean pass, clean pass |
| i1-error-budget | recovered pass, recovered pass, recovered pass |
| i1-fix-release-check | recovered pass, recovered pass, recovered pass |
| i1-release-check | clean pass, clean pass, recovered pass |
| i1-triage-checkout-alert | clean pass, clean pass, recovered pass |
| i1-verify-fix | clean pass, clean pass, recovered pass |
| i1-what-changed | recovered pass, clean pass, recovered pass |
| i10-diagnose-ad-stalls | clean pass, clean pass, clean pass |
| i10-gc-passes | clean pass, recovered pass, clean pass |
| i11-orders-despite-errors | clean pass, clean pass, clean pass |
| i11-release-check | clean pass, clean pass, recovered pass |
| i11-triage-cart-alert | clean pass, clean pass, recovered pass |
| i11-what-changed | clean pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | clean pass, clean pass, clean pass |
| i12-duplicate-events | recovered pass, clean pass, clean pass |
| i12-lag-trend | clean pass, clean pass, clean pass |
| i12-queue-wait | recovered pass, recovered pass, clean pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass |
| i13-verify-fix | clean pass, clean pass, clean pass |
| i13-what-changed | clean pass, clean pass, recovered pass |
| i14-diagnose-traffic-jump | clean pass, fail, fail |
| i14-frontend-health | clean pass, clean pass, clean pass |
| i2-diagnose-slow-product-pages | clean pass, recovered pass, clean pass |
| i2-getproduct-p95 | clean pass, clean pass, clean pass |
| i2-latency-trend | clean pass, clean pass, clean pass |
| i2-triage-latency-alert | clean pass, clean pass, clean pass |
| i2-verify-fix | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | clean pass, clean pass, clean pass |
| i3-memory-growth | fail, fail, fail |
| i3-pod-restarts | clean pass, recovered pass, clean pass |
| i4-count-lookups-and-checkouts | clean pass, clean pass, clean pass |
| i4-diagnose-product-errors | clean pass, recovered pass, recovered pass |
| i4-find-product-errors | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | recovered pass, clean pass, clean pass |
| i6-diagnose-shipping-slowdown | clean pass, recovered pass, recovered pass |
| i7-release-check | recovered pass, recovered pass, recovered pass |
| i8-ad-failure-share | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | clean pass, clean pass, clean pass |
| i8-release-check | clean pass, clean pass, clean pass |
| i8-verify-fix | clean pass, recovered pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, clean pass |
| i9-ad-latency | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | recovered pass, recovered pass, recovered pass |
| intl-order-shipping | clean pass, clean pass, clean pass |
| list-alert-rules | clean pass, recovered pass, recovered pass |
| list-k8s-deployments | clean pass, clean pass, recovered pass |
| list-trace-services | clean pass, clean pass, clean pass |
| map-checkout-dependencies | clean pass, clean pass, recovered pass |
| map-product-catalog-callers | clean pass, clean pass, clean pass |
| order-value-by-currency | clean pass, clean pass, recovered pass |
| s1-count-expired-cards | clean pass, clean pass, clean pass |
| s1-explain-trace | recovered pass, fail, clean pass |
| s1-order-shipping | fail, clean pass, clean pass |
| s1-user-checkout-failed | clean pass, clean pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass |
