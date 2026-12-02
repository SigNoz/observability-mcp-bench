| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 72% (140 of 195) | 28 / 112 | 77% | 26% | 0 | 9.0 | 13.0 | 174387 | 33.7 | $0.010 | $0.017 |
| sonnet | claude-sonnet-5-5 | 74% (144 of 195) | 40 / 104 | 78% | 26% | 0 | 7.0 | 8.0 | 81392 | 28.1 | $0.082 | $0.129 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 50% | 50% |
| capability:alert-inventory | 50% | 50% |
| capability:alert-triage | 22% | 33% |
| capability:attribute-aggregation | 83% | 100% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 67% | 58% |
| capability:before-after | 67% | 100% |
| capability:change-correlation | 53% | 87% |
| capability:change-detection | 100% | 100% |
| capability:content-search | 100% | 89% |
| capability:counting | 89% | 85% |
| capability:critical-path | 100% | 100% |
| capability:database | 67% | 67% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 33% | 50% |
| capability:dependency-mapping | 83% | 100% |
| capability:distinct-count | 100% | 100% |
| capability:error-analysis | 47% | 60% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 100% | 100% |
| capability:high-cardinality | 0% | 0% |
| capability:identifier-search | 92% | 75% |
| capability:impact-analysis | 100% | 67% |
| capability:inventory | 100% | 100% |
| capability:kubernetes | 33% | 33% |
| capability:latency-analysis | 92% | 67% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 67% | 80% |
| capability:metric-usage | 0% | 0% |
| capability:missing-telemetry | 100% | 100% |
| capability:multi-signal | 44% | 33% |
| capability:percentiles | 81% | 85% |
| capability:ranking | 75% | 67% |
| capability:ratios | 89% | 89% |
| capability:red-metrics | 44% | 33% |
| capability:relative-time | 87% | 60% |
| capability:release-check | 87% | 60% |
| capability:restarts | 0% | 0% |
| capability:root-cause | 41% | 46% |
| capability:schema-discovery | 100% | 100% |
| capability:segment-comparison | 50% | 25% |
| capability:slo | 67% | 100% |
| capability:trace-analysis | 100% | 100% |
| capability:trace-correlation | 100% | 100% |
| capability:trend | 100% | 100% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 67% | 100% |
| difficulty:easy | 88% | 92% |
| difficulty:hard | 61% | 56% |
| difficulty:medium | 69% | 71% |
| incident:I1 | 71% | 92% |
| incident:I10 | 83% | 67% |
| incident:I11 | 75% | 67% |
| incident:I12 | 67% | 75% |
| incident:I13 | 67% | 67% |
| incident:I14 | 17% | 0% |
| incident:I2 | 80% | 80% |
| incident:I3 | 0% | 0% |
| incident:I4 | 67% | 67% |
| incident:I5 | 67% | 100% |
| incident:I6 | 100% | 67% |
| incident:I7 | 100% | 100% |
| incident:I8 | 50% | 75% |
| incident:I9 | 83% | 83% |
| incident:S1 | 93% | 80% |
| incident:none | 85% | 85% |
| set:public | 72% | 74% |
| signal:alerts | 28% | 33% |
| signal:kubernetes | 33% | 33% |
| signal:logs | 65% | 62% |
| signal:metrics | 43% | 40% |
| signal:traces | 76% | 77% |
| task_type:aggregation | 86% | 86% |
| task_type:investigation | 54% | 53% |
| task_type:lookup | 83% | 83% |
| task_type:verification | 67% | 100% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| checkout-alert-firings | fail, fail, fail | fail, fail, fail |
| checkout-health | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| checkout-slowest-call | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, fail |
| consumer-lag-alerts | fail, fail, fail | fail, fail, fail |
| discover-destination-attribute | clean pass, clean pass, recovered pass | clean pass, clean pass, recovered pass |
| discover-gc-metric | clean pass, recovered pass, recovered pass | recovered pass, clean pass, clean pass |
| discover-order-attributes | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| find-order-by-tracking-id | recovered pass, recovered pass, infrastructure | clean pass, recovered pass, recovered pass |
| i1-count-failures-by-message | clean pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| i1-diagnose-checkout-failures | recovered pass, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-error-budget | recovered pass, fail, clean pass | recovered pass, recovered pass, recovered pass |
| i1-fix-release-check | recovered pass, recovered pass, clean pass | recovered pass, clean pass, fail |
| i1-release-check | clean pass, recovered pass, recovered pass | fail, recovered pass, clean pass |
| i1-triage-checkout-alert | fail, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-verify-fix | clean pass, fail, fail | recovered pass, recovered pass, recovered pass |
| i1-what-changed | recovered pass, fail, clean pass | recovered pass, recovered pass, recovered pass |
| i10-diagnose-ad-stalls | fail, recovered pass, recovered pass | fail, fail, recovered pass |
| i10-gc-passes | clean pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-orders-despite-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-release-check | clean pass, recovered pass, recovered pass | recovered pass, recovered pass, fail |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | fail, recovered pass, fail | fail, fail, fail |
| i12-duplicate-events | recovered pass, recovered pass, recovered pass | recovered pass, clean pass, recovered pass |
| i12-lag-trend | recovered pass, recovered pass, fail | recovered pass, recovered pass, clean pass |
| i12-queue-wait | recovered pass, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass | recovered pass, fail, recovered pass |
| i13-verify-fix | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-what-changed | fail, fail, fail | clean pass, fail, fail |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, fail |
| i14-frontend-health | fail, recovered pass, fail | fail, fail, fail |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, clean pass |
| i2-getproduct-p95 | recovered pass, recovered pass, fail | recovered pass, recovered pass, clean pass |
| i2-latency-trend | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| i2-triage-latency-alert | recovered pass, fail, fail | fail, fail, fail |
| i2-verify-fix | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, fail, fail |
| i4-count-lookups-and-checkouts | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i4-diagnose-product-errors | fail, fail, fail | fail, fail, fail |
| i4-find-product-errors | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | recovered pass, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| i6-diagnose-shipping-slowdown | recovered pass, recovered pass, recovered pass | fail, fail, recovered pass |
| i7-release-check | recovered pass, recovered pass, clean pass | recovered pass, clean pass, recovered pass |
| i8-ad-failure-share | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i8-diagnose-ad-errors | recovered pass, fail, fail | recovered pass, recovered pass, recovered pass |
| i8-release-check | recovered pass, fail, fail | fail, fail, fail |
| i8-verify-fix | fail, recovered pass, fail | recovered pass, recovered pass, recovered pass |
| i9-ad-cpu | recovered pass, recovered pass, fail | clean pass, fail, recovered pass |
| i9-ad-latency | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| inspect-slowest-checkout | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| intl-order-shipping | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| list-alert-rules | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| list-k8s-deployments | recovered pass, recovered pass, clean pass | clean pass, recovered pass, clean pass |
| list-trace-services | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | recovered pass, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| map-product-catalog-callers | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| order-value-by-currency | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| s1-count-expired-cards | recovered pass, clean pass, recovered pass | recovered pass, recovered pass, clean pass |
| s1-explain-trace | clean pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| s1-order-shipping | recovered pass, fail, recovered pass | infrastructure, fail, fail |
| s1-user-checkout-failed | recovered pass, recovered pass, clean pass | recovered pass, recovered pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
