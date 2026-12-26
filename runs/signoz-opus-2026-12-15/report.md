# SigNoz v0.151.0 / MCP v1 with Opus 5.5

> **Configuration.** The first workload supplied 61 questions. Four lacked valid answer keys and use three attempts each from a fresh workload with its own keys. The ad container limit rose from 300 to 512 MiB and the JVM heap remained at 200 MiB. The three original unkeyed ad release checks are archived without grades.

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| opus | claude-opus-5-5 | 95% (185 of 195) | 179 / 6 | 95% | 5% | 0 | 5.0 | 6.0 | 87649 | 26.8 | $0.235 | $0.296 |

| Tag | opus |
|---|---|
| capability:alert-history | 100% |
| capability:alert-inventory | 100% |
| capability:alert-triage | 67% |
| capability:attribute-aggregation | 100% |
| capability:attribute-extraction | 100% |
| capability:attribute-lookup | 100% |
| capability:before-after | 100% |
| capability:change-correlation | 100% |
| capability:change-detection | 100% |
| capability:content-search | 100% |
| capability:counting | 100% |
| capability:critical-path | 100% |
| capability:database | 67% |
| capability:deduplication | 100% |
| capability:dependency-failure | 100% |
| capability:dependency-mapping | 100% |
| capability:distinct-count | 100% |
| capability:error-analysis | 100% |
| capability:error-grouping | 100% |
| capability:group-by | 100% |
| capability:high-cardinality | 100% |
| capability:identifier-search | 100% |
| capability:impact-analysis | 100% |
| capability:inventory | 100% |
| capability:kubernetes | 67% |
| capability:latency-analysis | 100% |
| capability:log-search | 100% |
| capability:memory | 0% |
| capability:messaging | 93% |
| capability:metric-usage | 100% |
| capability:missing-telemetry | 100% |
| capability:multi-signal | 83% |
| capability:percentiles | 100% |
| capability:ranking | 75% |
| capability:ratios | 100% |
| capability:red-metrics | 89% |
| capability:relative-time | 100% |
| capability:release-check | 100% |
| capability:restarts | 67% |
| capability:root-cause | 85% |
| capability:schema-discovery | 100% |
| capability:segment-comparison | 92% |
| capability:slo | 100% |
| capability:trace-analysis | 100% |
| capability:trace-correlation | 100% |
| capability:trend | 100% |
| capability:usage | 100% |
| capability:version-comparison | 100% |
| difficulty:easy | 100% |
| difficulty:hard | 86% |
| difficulty:medium | 95% |
| incident:I1 | 100% |
| incident:I10 | 100% |
| incident:I11 | 100% |
| incident:I12 | 92% |
| incident:I13 | 100% |
| incident:I14 | 83% |
| incident:I2 | 80% |
| incident:I3 | 44% |
| incident:I4 | 100% |
| incident:I5 | 100% |
| incident:I6 | 100% |
| incident:I7 | 100% |
| incident:I8 | 100% |
| incident:I9 | 100% |
| incident:S1 | 100% |
| incident:none | 100% |
| set:public | 95% |
| signal:alerts | 83% |
| signal:kubernetes | 67% |
| signal:logs | 95% |
| signal:metrics | 80% |
| signal:traces | 97% |
| task_type:aggregation | 95% |
| task_type:investigation | 90% |
| task_type:lookup | 100% |
| task_type:verification | 100% |

| Question | opus |
|---|---|
| cart-distinct-users | recovered pass, clean pass, recovered pass |
| checkout-alert-firings | clean pass, clean pass, clean pass |
| checkout-health | clean pass, clean pass, clean pass |
| checkout-slowest-call | clean pass, clean pass, clean pass |
| consumer-lag-alerts | clean pass, clean pass, clean pass |
| discover-destination-attribute | clean pass, clean pass, clean pass |
| discover-gc-metric | clean pass, clean pass, clean pass |
| discover-order-attributes | clean pass, clean pass, clean pass |
| find-order-by-tracking-id | clean pass, clean pass, clean pass |
| i1-count-failures-by-message | clean pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | clean pass, clean pass, clean pass |
| i1-error-budget | clean pass, clean pass, clean pass |
| i1-fix-release-check | clean pass, clean pass, clean pass |
| i1-release-check | clean pass, clean pass, clean pass |
| i1-triage-checkout-alert | clean pass, clean pass, clean pass |
| i1-verify-fix | clean pass, clean pass, clean pass |
| i1-what-changed | clean pass, clean pass, clean pass |
| i10-diagnose-ad-stalls | clean pass, clean pass, clean pass |
| i10-gc-passes | clean pass, clean pass, clean pass |
| i11-orders-despite-errors | clean pass, clean pass, clean pass |
| i11-release-check | clean pass, clean pass, clean pass |
| i11-triage-cart-alert | clean pass, clean pass, clean pass |
| i11-what-changed | clean pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | clean pass, fail, clean pass |
| i12-duplicate-events | clean pass, clean pass, clean pass |
| i12-lag-trend | clean pass, clean pass, clean pass |
| i12-queue-wait | clean pass, clean pass, clean pass |
| i13-cache-hits | clean pass, clean pass, clean pass |
| i13-verify-fix | clean pass, clean pass, clean pass |
| i13-what-changed | clean pass, clean pass, clean pass |
| i14-diagnose-traffic-jump | clean pass, fail, clean pass |
| i14-frontend-health | clean pass, clean pass, clean pass |
| i2-diagnose-slow-product-pages | clean pass, clean pass, clean pass |
| i2-getproduct-p95 | clean pass, clean pass, clean pass |
| i2-latency-trend | clean pass, clean pass, clean pass |
| i2-triage-latency-alert | fail, fail, fail |
| i2-verify-fix | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | clean pass, clean pass, fail |
| i3-memory-growth | fail, fail, fail |
| i3-pod-restarts | clean pass, clean pass, fail |
| i4-count-lookups-and-checkouts | clean pass, clean pass, clean pass |
| i4-diagnose-product-errors | clean pass, clean pass, clean pass |
| i4-find-product-errors | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | clean pass, clean pass, clean pass |
| i6-diagnose-shipping-slowdown | recovered pass, clean pass, clean pass |
| i7-release-check | clean pass, clean pass, clean pass |
| i8-ad-failure-share | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | clean pass, recovered pass, clean pass |
| i8-release-check | clean pass, clean pass, clean pass |
| i8-verify-fix | clean pass, clean pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, clean pass |
| i9-ad-latency | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | clean pass, clean pass, clean pass |
| intl-order-shipping | clean pass, clean pass, clean pass |
| list-alert-rules | clean pass, clean pass, clean pass |
| list-k8s-deployments | clean pass, clean pass, clean pass |
| list-trace-services | clean pass, clean pass, clean pass |
| map-checkout-dependencies | clean pass, clean pass, clean pass |
| map-product-catalog-callers | clean pass, clean pass, clean pass |
| order-value-by-currency | clean pass, clean pass, clean pass |
| s1-count-expired-cards | clean pass, clean pass, clean pass |
| s1-explain-trace | recovered pass, clean pass, recovered pass |
| s1-order-shipping | clean pass, clean pass, clean pass |
| s1-user-checkout-failed | clean pass, clean pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass |
