| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 34% (63 of 186) | 21 / 42 | 40% | 66% | 0 | 8.0 | 12.0 | 127544 | 99.4 | $0.008 | $0.037 |
| sonnet | claude-sonnet-5-5 | 37% (66 of 186) | 25 / 41 | 44% | 63% | 0 | 6.0 | 8.5 | 63762 | 74.3 | $0.081 | $0.279 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 67% | 33% |
| capability:alert-inventory | 17% | 0% |
| capability:alert-triage | 0% | 22% |
| capability:attribute-aggregation | 33% | 17% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 17% | 42% |
| capability:before-after | 22% | 67% |
| capability:change-correlation | 7% | 0% |
| capability:change-detection | 67% | 67% |
| capability:content-search | 89% | 89% |
| capability:counting | 70% | 70% |
| capability:critical-path | 67% | 0% |
| capability:database | 33% | 67% |
| capability:deduplication | 83% | 67% |
| capability:dependency-failure | 0% | 0% |
| capability:dependency-mapping | 0% | 0% |
| capability:distinct-count | 67% | 67% |
| capability:error-analysis | 25% | 25% |
| capability:error-grouping | 33% | 100% |
| capability:group-by | 33% | 50% |
| capability:high-cardinality | 0% | 0% |
| capability:identifier-search | 17% | 33% |
| capability:impact-analysis | 0% | 0% |
| capability:inventory | 0% | 50% |
| capability:kubernetes | 0% | 0% |
| capability:latency-analysis | 75% | 58% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 20% | 13% |
| capability:metric-usage | 0% | 0% |
| capability:missing-telemetry | 0% | 0% |
| capability:multi-signal | 13% | 27% |
| capability:percentiles | 37% | 56% |
| capability:ranking | 62% | 33% |
| capability:ratios | 89% | 56% |
| capability:red-metrics | 0% | 33% |
| capability:relative-time | 33% | 12% |
| capability:release-check | 33% | 12% |
| capability:restarts | 0% | 0% |
| capability:root-cause | 18% | 22% |
| capability:schema-discovery | 56% | 67% |
| capability:segment-comparison | 22% | 11% |
| capability:slo | 67% | 0% |
| capability:trace-analysis | 67% | 0% |
| capability:trace-correlation | 46% | 42% |
| capability:trend | 67% | 67% |
| capability:usage | 100% | 33% |
| capability:version-comparison | 0% | 33% |
| difficulty:easy | 41% | 57% |
| difficulty:hard | 32% | 17% |
| difficulty:medium | 31% | 34% |
| incident:I1 | 33% | 27% |
| incident:I10 | 50% | 83% |
| incident:I11 | 25% | 25% |
| incident:I12 | 25% | 17% |
| incident:I13 | 33% | 44% |
| incident:I14 | 0% | 17% |
| incident:I2 | 47% | 73% |
| incident:I3 | 0% | 0% |
| incident:I4 | 33% | 33% |
| incident:I5 | 0% | 0% |
| incident:I6 | 50% | 33% |
| incident:I7 | 0% | 0% |
| incident:I8 | 33% | 67% |
| incident:I9 | 100% | 67% |
| incident:S1 | 40% | 33% |
| incident:none | 41% | 40% |
| set:public | 34% | 37% |
| signal:alerts | 22% | 22% |
| signal:kubernetes | 0% | 0% |
| signal:logs | 30% | 29% |
| signal:metrics | 4% | 7% |
| signal:traces | 34% | 40% |
| task_type:aggregation | 56% | 53% |
| task_type:investigation | 17% | 13% |
| task_type:lookup | 33% | 43% |
| task_type:verification | 25% | 67% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | recovered pass, fail, clean pass | clean pass, clean pass, fail |
| checkout-alert-firings | clean pass, clean pass, clean pass | recovered pass, fail, recovered pass |
| checkout-health | fail, fail, fail | recovered pass, recovered pass, fail |
| checkout-slowest-call | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| consumer-lag-alerts | fail, fail, fail | fail, fail, fail |
| discover-destination-attribute | recovered pass, recovered pass, fail | recovered pass, recovered pass, recovered pass |
| discover-gc-metric | fail, fail, fail | fail, fail, fail |
| discover-order-attributes | clean pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| find-order-by-tracking-id | fail, fail, fail | fail, fail, fail |
| i1-count-failures-by-message | fail, fail, recovered pass | clean pass, clean pass, recovered pass |
| i1-diagnose-checkout-failures | fail, fail, fail | fail, fail, fail |
| i1-error-budget | fail, recovered pass, clean pass | fail, fail, fail |
| i1-fix-release-check | recovered pass, fail, fail | fail, fail, fail |
| i1-release-check | clean pass, recovered pass | fail, recovered pass |
| i1-triage-checkout-alert | fail, fail, infrastructure | fail, recovered pass, clean pass |
| i1-verify-fix | fail, fail, recovered pass | fail, fail, fail |
| i1-what-changed | fail, fail, fail | fail, fail, fail |
| i10-diagnose-ad-stalls | fail, fail, clean pass | fail, clean pass, recovered pass |
| i10-gc-passes | fail, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i11-orders-despite-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| i11-release-check | fail, fail | fail, fail |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | fail, fail, fail | fail, fail, fail |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | fail, clean pass, recovered pass | clean pass, fail, fail |
| i12-lag-trend | fail, fail, fail | fail, fail, fail |
| i12-queue-wait | clean pass, fail, fail | fail, fail, recovered pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass | fail, recovered pass, recovered pass |
| i13-verify-fix | fail, fail, fail | recovered pass, recovered pass, fail |
| i13-what-changed | fail, fail, fail | fail, fail, fail |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, fail |
| i14-frontend-health | infrastructure, fail, fail | fail, recovered pass, fail |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| i2-getproduct-p95 | fail, fail, fail | recovered pass, clean pass, clean pass |
| i2-latency-trend | recovered pass, fail, clean pass | clean pass, fail, clean pass |
| i2-triage-latency-alert | fail, fail, fail | fail, fail, fail |
| i2-verify-fix | recovered pass, clean pass, fail | clean pass, infrastructure, clean pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, fail, infrastructure |
| i4-count-lookups-and-checkouts | fail, fail, fail | fail, fail, fail |
| i4-diagnose-product-errors | fail, fail, fail | fail, fail, fail |
| i4-find-product-errors | recovered pass, clean pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i5-diagnose-checkout-outage | fail, fail, fail | fail, fail, infrastructure |
| i6-diagnose-shipping-slowdown | recovered pass, fail, recovered pass | fail, fail, fail |
| i7-release-check | fail, fail | fail, fail |
| i8-ad-failure-share | recovered pass, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| i8-diagnose-ad-errors | fail, fail, fail | fail, fail, fail |
| i8-verify-fix | infrastructure, fail, fail | recovered pass, clean pass, recovered pass |
| i9-ad-latency | clean pass, recovered pass, clean pass | fail, clean pass, clean pass |
| inspect-slowest-checkout | fail, recovered pass, infrastructure | fail, fail, fail |
| intl-order-shipping | recovered pass, fail, fail | recovered pass, recovered pass, fail |
| list-alert-rules | clean pass, fail, fail | fail, fail, fail |
| list-k8s-deployments | fail, fail, fail | fail, fail, fail |
| list-trace-services | fail, fail, fail | clean pass, recovered pass, recovered pass |
| map-checkout-dependencies | fail, fail, fail | fail, fail, fail |
| map-product-catalog-callers | fail, fail, fail | fail, fail, fail |
| order-value-by-currency | fail, recovered pass, fail | fail, fail, fail |
| s1-count-expired-cards | clean pass, clean pass, clean pass | infrastructure, clean pass, infrastructure |
| s1-explain-trace | recovered pass, fail, clean pass | fail, fail, infrastructure |
| s1-order-shipping | fail, fail, fail | fail, fail, fail |
| s1-user-checkout-failed | fail, recovered pass, fail | fail, recovered pass, recovered pass |
| usage-top-log-producers | recovered pass, recovered pass, recovered pass | recovered pass, fail, fail |
