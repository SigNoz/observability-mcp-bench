| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 75% (147 of 195) | 103 / 44 | 80% | 24% | 0 | 7.0 | 9.0 | 180228 | 22.9 | $0.011 | $0.016 |
| sonnet | claude-sonnet-5-5 | 76% (149 of 195) | 134 / 15 | 81% | 23% | 0 | 6.0 | 6.0 | 83897 | 19.9 | $0.105 | $0.161 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 83% | 50% |
| capability:alert-inventory | 100% | 50% |
| capability:alert-triage | 33% | 56% |
| capability:attribute-aggregation | 100% | 100% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 67% | 75% |
| capability:before-after | 72% | 78% |
| capability:change-correlation | 87% | 80% |
| capability:change-detection | 100% | 100% |
| capability:content-search | 100% | 100% |
| capability:counting | 93% | 100% |
| capability:critical-path | 100% | 0% |
| capability:database | 78% | 89% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 33% | 50% |
| capability:dependency-mapping | 100% | 100% |
| capability:distinct-count | 100% | 100% |
| capability:error-analysis | 67% | 60% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 100% | 100% |
| capability:high-cardinality | 0% | 0% |
| capability:identifier-search | 92% | 100% |
| capability:impact-analysis | 100% | 100% |
| capability:inventory | 83% | 67% |
| capability:kubernetes | 27% | 40% |
| capability:latency-analysis | 100% | 83% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 80% | 80% |
| capability:metric-usage | 100% | 100% |
| capability:missing-telemetry | 100% | 100% |
| capability:multi-signal | 39% | 56% |
| capability:percentiles | 89% | 89% |
| capability:ranking | 50% | 50% |
| capability:ratios | 67% | 89% |
| capability:red-metrics | 44% | 67% |
| capability:relative-time | 93% | 87% |
| capability:release-check | 93% | 87% |
| capability:restarts | 0% | 67% |
| capability:root-cause | 49% | 54% |
| capability:schema-discovery | 100% | 100% |
| capability:segment-comparison | 50% | 50% |
| capability:slo | 0% | 67% |
| capability:trace-analysis | 100% | 0% |
| capability:trace-correlation | 67% | 75% |
| capability:trend | 100% | 100% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 67% | 78% |
| difficulty:easy | 92% | 92% |
| difficulty:hard | 47% | 53% |
| difficulty:medium | 77% | 77% |
| incident:I1 | 75% | 83% |
| incident:I10 | 100% | 100% |
| incident:I11 | 75% | 67% |
| incident:I12 | 75% | 75% |
| incident:I13 | 56% | 67% |
| incident:I14 | 17% | 50% |
| incident:I2 | 87% | 93% |
| incident:I3 | 0% | 22% |
| incident:I4 | 56% | 67% |
| incident:I5 | 67% | 100% |
| incident:I6 | 100% | 67% |
| incident:I7 | 100% | 100% |
| incident:I8 | 67% | 67% |
| incident:I9 | 83% | 83% |
| incident:S1 | 93% | 80% |
| incident:none | 90% | 83% |
| set:public | 75% | 76% |
| signal:alerts | 61% | 61% |
| signal:kubernetes | 27% | 40% |
| signal:logs | 67% | 70% |
| signal:metrics | 53% | 60% |
| signal:traces | 77% | 78% |
| task_type:aggregation | 82% | 88% |
| task_type:investigation | 58% | 62% |
| task_type:lookup | 94% | 85% |
| task_type:verification | 58% | 67% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| checkout-alert-firings | clean pass, fail, clean pass | clean pass, clean pass, clean pass |
| checkout-health | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| checkout-slowest-call | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| consumer-lag-alerts | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| discover-destination-attribute | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| discover-gc-metric | recovered pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| discover-order-attributes | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| find-order-by-tracking-id | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-count-failures-by-message | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i1-error-budget | fail, fail, fail | clean pass, clean pass, fail |
| i1-fix-release-check | clean pass, clean pass, fail | clean pass, clean pass, clean pass |
| i1-release-check | clean pass, clean pass, clean pass | clean pass, fail, fail |
| i1-triage-checkout-alert | clean pass, unresolved, clean pass | clean pass, clean pass, recovered pass |
| i1-verify-fix | clean pass, recovered pass, clean pass | clean pass, recovered pass, fail |
| i1-what-changed | clean pass, fail, clean pass | recovered pass, clean pass, clean pass |
| i10-diagnose-ad-stalls | recovered pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| i10-gc-passes | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i11-orders-despite-errors | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i11-release-check | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | recovered pass, recovered pass, clean pass | clean pass, clean pass, fail |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i12-lag-trend | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i12-queue-wait | recovered pass, recovered pass, clean pass | clean pass, recovered pass, clean pass |
| i13-cache-hits | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| i13-verify-fix | fail, fail, fail | fail, clean pass, fail |
| i13-what-changed | recovered pass, fail, recovered pass | fail, recovered pass, recovered pass |
| i14-diagnose-traffic-jump | clean pass, fail, fail | clean pass, clean pass, clean pass |
| i14-frontend-health | fail, fail, fail | fail, fail, fail |
| i2-diagnose-slow-product-pages | clean pass, clean pass, recovered pass | clean pass, clean pass, recovered pass |
| i2-getproduct-p95 | clean pass, clean pass, clean pass | recovered pass, recovered pass, clean pass |
| i2-latency-trend | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i2-triage-latency-alert | fail, recovered pass, fail | fail, recovered pass, clean pass |
| i2-verify-fix | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, recovered pass, clean pass |
| i4-count-lookups-and-checkouts | clean pass, clean pass, fail | clean pass, clean pass, clean pass |
| i4-diagnose-product-errors | fail, fail, fail | fail, fail, fail |
| i4-find-product-errors | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | clean pass, fail, clean pass | clean pass, clean pass, clean pass |
| i6-diagnose-shipping-slowdown | clean pass, clean pass, recovered pass | fail, fail, clean pass |
| i7-release-check | clean pass, recovered pass, clean pass | clean pass, clean pass, recovered pass |
| i8-ad-failure-share | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | recovered pass, fail, fail | fail, fail, fail |
| i8-release-check | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i8-verify-fix | fail, clean pass, fail | clean pass, clean pass, fail |
| i9-ad-cpu | fail, recovered pass, recovered pass | clean pass, clean pass, fail |
| i9-ad-latency | clean pass, clean pass, clean pass | recovered pass, recovered pass, clean pass |
| inspect-slowest-checkout | fail, fail, fail | fail, fail, fail |
| intl-order-shipping | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| list-alert-rules | recovered pass, clean pass, clean pass | fail, fail, fail |
| list-k8s-deployments | fail, recovered pass, recovered pass | clean pass, clean pass, fail |
| list-trace-services | clean pass, clean pass, clean pass | clean pass, fail, clean pass |
| map-checkout-dependencies | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| map-product-catalog-callers | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| order-value-by-currency | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-count-expired-cards | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-explain-trace | clean pass, recovered pass, recovered pass | fail, fail, fail |
| s1-order-shipping | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-user-checkout-failed | clean pass, fail, recovered pass | recovered pass, clean pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
