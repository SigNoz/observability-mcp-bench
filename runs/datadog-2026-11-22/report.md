| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 71% (126 of 195) | 94 / 32 | 76% | 29% | 0 | 8.0 | 11.0 | 273868 | 39.0 | $0.014 | $0.024 |
| sonnet | claude-sonnet-5-5 | 71% (130 of 195) | 97 / 33 | 75% | 28% | 0 | 6.0 | 6.0 | 116356 | 32.3 | $0.133 | $0.212 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 100% | 100% |
| capability:alert-inventory | 100% | 83% |
| capability:alert-triage | 44% | 33% |
| capability:attribute-aggregation | 83% | 100% |
| capability:attribute-extraction | 67% | 100% |
| capability:attribute-lookup | 42% | 67% |
| capability:before-after | 78% | 72% |
| capability:change-correlation | 53% | 60% |
| capability:change-detection | 100% | 100% |
| capability:content-search | 100% | 89% |
| capability:counting | 93% | 81% |
| capability:critical-path | 100% | 33% |
| capability:database | 78% | 67% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 33% | 33% |
| capability:dependency-mapping | 100% | 100% |
| capability:distinct-count | 33% | 0% |
| capability:error-analysis | 53% | 73% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 83% | 100% |
| capability:high-cardinality | 0% | 100% |
| capability:identifier-search | 75% | 75% |
| capability:impact-analysis | 100% | – |
| capability:inventory | 67% | 50% |
| capability:kubernetes | 27% | 20% |
| capability:latency-analysis | 83% | 88% |
| capability:log-search | 67% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 80% | 80% |
| capability:metric-usage | 100% | 67% |
| capability:missing-telemetry | 100% | 100% |
| capability:multi-signal | 50% | 50% |
| capability:percentiles | 78% | 81% |
| capability:ranking | 54% | 58% |
| capability:ratios | 100% | 78% |
| capability:red-metrics | 22% | 33% |
| capability:relative-time | 77% | 83% |
| capability:release-check | 77% | 83% |
| capability:restarts | 0% | 67% |
| capability:root-cause | 44% | 51% |
| capability:schema-discovery | 89% | 100% |
| capability:segment-comparison | 33% | 21% |
| capability:slo | 100% | 67% |
| capability:trace-analysis | 100% | 33% |
| capability:trace-correlation | 88% | 75% |
| capability:trend | 100% | 100% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 89% | 100% |
| difficulty:easy | 75% | 76% |
| difficulty:hard | 51% | 43% |
| difficulty:medium | 75% | 77% |
| incident:I1 | 77% | 79% |
| incident:I10 | 100% | 100% |
| incident:I11 | 67% | 67% |
| incident:I12 | 75% | 75% |
| incident:I13 | 56% | 56% |
| incident:I14 | 0% | 0% |
| incident:I2 | 87% | 67% |
| incident:I3 | 0% | 22% |
| incident:I4 | 56% | 89% |
| incident:I5 | 67% | 67% |
| incident:I6 | 67% | 75% |
| incident:I7 | 100% | 100% |
| incident:I8 | 67% | 67% |
| incident:I9 | 100% | 67% |
| incident:S1 | 80% | 67% |
| incident:none | 80% | 81% |
| set:public | 71% | 71% |
| signal:alerts | 72% | 61% |
| signal:kubernetes | 27% | 20% |
| signal:logs | 56% | 63% |
| signal:metrics | 53% | 47% |
| signal:traces | 72% | 71% |
| task_type:aggregation | 81% | 79% |
| task_type:investigation | 51% | 56% |
| task_type:lookup | 87% | 83% |
| task_type:verification | 67% | 58% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | fail, fail, clean pass | fail, fail, fail |
| checkout-alert-firings | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| checkout-health | fail, clean pass, recovered pass | clean pass, clean pass, clean pass |
| checkout-slowest-call | recovered pass, recovered pass, fail | clean pass, clean pass, clean pass |
| consumer-lag-alerts | clean pass, clean pass, clean pass | clean pass, fail, clean pass |
| discover-destination-attribute | recovered pass, clean pass, infrastructure | clean pass, clean pass, clean pass |
| discover-gc-metric | clean pass, clean pass, clean pass | recovered pass, clean pass, clean pass |
| discover-order-attributes | clean pass, fail, clean pass | clean pass, clean pass, clean pass |
| find-order-by-tracking-id | recovered pass, clean pass, clean pass | clean pass, fail, fail |
| i1-count-failures-by-message | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | recovered pass, clean pass, clean pass | clean pass, recovered pass, clean pass |
| i1-error-budget | clean pass, clean pass, clean pass | clean pass, clean pass, fail |
| i1-fix-release-check | clean pass, infrastructure, fail | fail, clean pass, clean pass |
| i1-release-check | fail, clean pass, clean pass | clean pass, recovered pass, recovered pass |
| i1-triage-checkout-alert | clean pass, infrastructure, clean pass | clean pass, recovered pass, recovered pass |
| i1-verify-fix | fail, infrastructure, fail | fail, fail, fail |
| i1-what-changed | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i10-diagnose-ad-stalls | clean pass, clean pass, clean pass | recovered pass, recovered pass, recovered pass |
| i10-gc-passes | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i11-orders-despite-errors | clean pass, clean pass, infrastructure | clean pass, infrastructure, clean pass |
| i11-release-check | infrastructure, infrastructure, clean pass | infrastructure, infrastructure, infrastructure |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | fail, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i12-lag-trend | clean pass, clean pass, recovered pass | recovered pass, clean pass, clean pass |
| i12-queue-wait | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-cache-hits | infrastructure, clean pass, clean pass | fail, clean pass, clean pass |
| i13-verify-fix | clean pass, recovered pass, fail | clean pass, clean pass, clean pass |
| i13-what-changed | fail, fail, fail | fail, fail, fail |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, infrastructure |
| i14-frontend-health | fail, fail, fail | fail, fail, fail |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| i2-getproduct-p95 | recovered pass, clean pass, recovered pass | recovered pass, recovered pass, clean pass |
| i2-latency-trend | infrastructure, infrastructure, recovered pass | clean pass, clean pass, clean pass |
| i2-triage-latency-alert | fail, clean pass, fail | fail, fail, fail |
| i2-verify-fix | clean pass, recovered pass, infrastructure | fail, recovered pass, fail |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, clean pass, clean pass |
| i4-count-lookups-and-checkouts | clean pass, clean pass, clean pass | recovered pass, recovered pass, fail |
| i4-diagnose-product-errors | fail, fail, fail | infrastructure, infrastructure, clean pass |
| i4-find-product-errors | fail, clean pass, clean pass | clean pass, recovered pass, recovered pass |
| i5-diagnose-checkout-outage | clean pass, clean pass, fail | clean pass, fail, recovered pass |
| i6-diagnose-shipping-slowdown | fail, recovered pass, fail | infrastructure, fail, recovered pass |
| i7-release-check | infrastructure, infrastructure, clean pass | infrastructure, infrastructure, clean pass |
| i8-ad-failure-share | clean pass, clean pass, recovered pass | clean pass, recovered pass, clean pass |
| i8-diagnose-ad-errors | fail, fail, fail | fail, fail, fail |
| i8-release-check | recovered pass, recovered pass, fail | fail, recovered pass, recovered pass |
| i8-verify-fix | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, clean pass | fail, clean pass, fail |
| i9-ad-latency | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | recovered pass, fail, infrastructure | fail, fail, recovered pass |
| intl-order-shipping | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| list-alert-rules | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| list-k8s-deployments | fail, clean pass, fail | fail, fail, fail |
| list-trace-services | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | recovered pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| map-product-catalog-callers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| order-value-by-currency | clean pass, clean pass, fail | recovered pass, recovered pass, clean pass |
| s1-count-expired-cards | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-explain-trace | clean pass, clean pass, clean pass | clean pass, fail, fail |
| s1-order-shipping | fail, fail, fail | clean pass, fail, recovered pass |
| s1-user-checkout-failed | clean pass, clean pass, clean pass | recovered pass, clean pass, clean pass |
| usage-top-log-producers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
