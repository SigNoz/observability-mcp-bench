| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 63% (122 of 195) | 65 / 57 | 69% | 37% | 0 | 9.0 | 15.0 | 159927 | 29.6 | $0.010 | $0.023 |
| sonnet | claude-sonnet-5-5 | 74% (144 of 195) | 93 / 51 | 78% | 25% | 0 | 7.0 | 10.0 | 83374 | 24.8 | $0.096 | $0.159 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 83% | 83% |
| capability:alert-inventory | 100% | 83% |
| capability:alert-triage | 11% | 22% |
| capability:attribute-aggregation | 83% | 67% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 42% | 42% |
| capability:before-after | 44% | 72% |
| capability:change-correlation | 53% | 93% |
| capability:change-detection | 100% | 0% |
| capability:content-search | 100% | 100% |
| capability:counting | 85% | 100% |
| capability:critical-path | 100% | 100% |
| capability:database | 33% | 33% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 17% | 50% |
| capability:dependency-mapping | 33% | 83% |
| capability:distinct-count | 100% | 100% |
| capability:error-analysis | 53% | 47% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 83% | 67% |
| capability:high-cardinality | 33% | 0% |
| capability:identifier-search | 67% | 75% |
| capability:impact-analysis | 100% | 100% |
| capability:inventory | 83% | 67% |
| capability:kubernetes | 27% | 40% |
| capability:latency-analysis | 75% | 83% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 67% | 80% |
| capability:metric-usage | 100% | 100% |
| capability:missing-telemetry | 67% | 100% |
| capability:multi-signal | 39% | 61% |
| capability:percentiles | 74% | 81% |
| capability:ranking | 42% | 75% |
| capability:ratios | 89% | 89% |
| capability:red-metrics | 56% | 67% |
| capability:relative-time | 73% | 80% |
| capability:release-check | 73% | 80% |
| capability:restarts | 0% | 100% |
| capability:root-cause | 31% | 44% |
| capability:schema-discovery | 89% | 67% |
| capability:segment-comparison | 42% | 50% |
| capability:slo | 67% | 100% |
| capability:trace-analysis | 100% | 100% |
| capability:trace-correlation | 58% | 100% |
| capability:trend | 100% | 0% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 56% | 100% |
| difficulty:easy | 71% | 75% |
| difficulty:hard | 39% | 61% |
| difficulty:medium | 67% | 78% |
| incident:I1 | 54% | 88% |
| incident:I10 | 83% | 100% |
| incident:I11 | 75% | 75% |
| incident:I12 | 75% | 75% |
| incident:I13 | 67% | 89% |
| incident:I14 | 33% | 50% |
| incident:I2 | 60% | 40% |
| incident:I3 | 0% | 33% |
| incident:I4 | 44% | 67% |
| incident:I5 | 33% | 100% |
| incident:I6 | 67% | 67% |
| incident:I7 | 67% | 100% |
| incident:I8 | 50% | 58% |
| incident:I9 | 83% | 83% |
| incident:S1 | 73% | 80% |
| incident:none | 75% | 81% |
| set:public | 63% | 74% |
| signal:alerts | 50% | 56% |
| signal:kubernetes | 27% | 40% |
| signal:logs | 53% | 65% |
| signal:metrics | 50% | 60% |
| signal:traces | 61% | 74% |
| task_type:aggregation | 81% | 89% |
| task_type:investigation | 43% | 62% |
| task_type:lookup | 74% | 70% |
| task_type:verification | 42% | 83% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, clean pass |
| checkout-alert-firings | fail, clean pass, clean pass | clean pass, clean pass, clean pass |
| checkout-health | recovered pass, clean pass, clean pass | clean pass, recovered pass, recovered pass |
| checkout-slowest-call | fail, fail, clean pass | clean pass, clean pass, clean pass |
| consumer-lag-alerts | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| discover-destination-attribute | clean pass, recovered pass, fail | fail, fail, fail |
| discover-gc-metric | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| discover-order-attributes | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| find-order-by-tracking-id | recovered pass, fail, clean pass | recovered pass, recovered pass, recovered pass |
| i1-count-failures-by-message | clean pass, clean pass, clean pass | clean pass, clean pass, recovered pass |
| i1-diagnose-checkout-failures | clean pass, fail, recovered pass | clean pass, clean pass, clean pass |
| i1-error-budget | fail, recovered pass, clean pass | recovered pass, recovered pass, clean pass |
| i1-fix-release-check | clean pass, fail, recovered pass | clean pass, clean pass, clean pass |
| i1-release-check | clean pass, fail, clean pass | recovered pass, clean pass, fail |
| i1-triage-checkout-alert | fail, fail, recovered pass | recovered pass, fail, recovered pass |
| i1-verify-fix | fail, fail, fail | clean pass, fail, clean pass |
| i1-what-changed | fail, fail, clean pass | clean pass, clean pass, clean pass |
| i10-diagnose-ad-stalls | recovered pass, recovered pass, fail | clean pass, clean pass, clean pass |
| i10-gc-passes | clean pass, clean pass, recovered pass | recovered pass, clean pass, recovered pass |
| i11-orders-despite-errors | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| i11-release-check | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | recovered pass, recovered pass, clean pass | recovered pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | clean pass, clean pass, clean pass | recovered pass, recovered pass, recovered pass |
| i12-lag-trend | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i12-queue-wait | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-verify-fix | recovered pass, fail, fail | fail, clean pass, recovered pass |
| i13-what-changed | recovered pass, fail, clean pass | clean pass, clean pass, clean pass |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, fail |
| i14-frontend-health | clean pass, recovered pass, fail | clean pass, clean pass, clean pass |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i2-getproduct-p95 | fail, fail, fail | fail, fail, fail |
| i2-latency-trend | recovered pass, clean pass, clean pass | fail, fail, fail |
| i2-triage-latency-alert | fail, fail, fail | fail, fail, fail |
| i2-verify-fix | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | clean pass, clean pass, clean pass |
| i4-count-lookups-and-checkouts | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| i4-diagnose-product-errors | recovered pass, fail, fail | fail, fail, fail |
| i4-find-product-errors | recovered pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | fail, clean pass, fail | clean pass, recovered pass, recovered pass |
| i6-diagnose-shipping-slowdown | recovered pass, fail, fail | recovered pass, fail, fail |
| i7-release-check | fail, clean pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i8-ad-failure-share | recovered pass, recovered pass, clean pass | clean pass, fail, clean pass |
| i8-diagnose-ad-errors | fail, fail, fail | recovered pass, fail, fail |
| i8-release-check | recovered pass, clean pass, fail | fail, clean pass, fail |
| i8-verify-fix | fail, fail, clean pass | recovered pass, clean pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, fail | fail, clean pass, clean pass |
| i9-ad-latency | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | fail, clean pass, fail | clean pass, clean pass, recovered pass |
| intl-order-shipping | clean pass, clean pass, recovered pass | recovered pass, clean pass, clean pass |
| list-alert-rules | clean pass, clean pass, recovered pass | recovered pass, clean pass, fail |
| list-k8s-deployments | clean pass, fail, recovered pass | recovered pass, fail, fail |
| list-trace-services | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | fail, recovered pass, fail | recovered pass, recovered pass, clean pass |
| map-product-catalog-callers | fail, clean pass, fail | clean pass, fail, clean pass |
| order-value-by-currency | recovered pass, recovered pass, fail | recovered pass, fail, fail |
| s1-count-expired-cards | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-explain-trace | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| s1-order-shipping | fail, fail, fail | fail, fail, fail |
| s1-user-checkout-failed | recovered pass, clean pass, clean pass | recovered pass, recovered pass, recovered pass |
| usage-top-log-producers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
