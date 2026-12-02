| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 30% (58 of 192) | 5 / 53 | 37% | 70% | 0 | 9.0 | 15.0 | 192325 | 43.8 | $0.012 | $0.051 |
| sonnet | claude-sonnet-5-5 | 30% (58 of 192) | 4 / 54 | 37% | 69% | 0 | 8.0 | 11.0 | 92704 | 40.1 | $0.110 | $0.407 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 50% | 67% |
| capability:alert-inventory | 50% | 17% |
| capability:alert-triage | 11% | 22% |
| capability:attribute-aggregation | 0% | 0% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 0% | 0% |
| capability:before-after | 22% | 28% |
| capability:change-correlation | 7% | 0% |
| capability:change-detection | 100% | 100% |
| capability:content-search | 78% | 78% |
| capability:counting | 56% | 74% |
| capability:critical-path | 67% | 67% |
| capability:database | 56% | 33% |
| capability:deduplication | 83% | 83% |
| capability:dependency-failure | 0% | 0% |
| capability:dependency-mapping | 0% | 17% |
| capability:distinct-count | 33% | 67% |
| capability:error-analysis | 20% | 20% |
| capability:error-grouping | 33% | 100% |
| capability:group-by | 17% | 50% |
| capability:high-cardinality | 33% | 0% |
| capability:identifier-search | 25% | 25% |
| capability:impact-analysis | 0% | 0% |
| capability:inventory | 17% | 17% |
| capability:kubernetes | 0% | 0% |
| capability:latency-analysis | 67% | 33% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 20% | 20% |
| capability:metric-usage | 0% | 0% |
| capability:missing-telemetry | 0% | 0% |
| capability:multi-signal | 20% | 20% |
| capability:percentiles | 37% | 41% |
| capability:ranking | 67% | 33% |
| capability:ratios | 56% | 44% |
| capability:red-metrics | 11% | 78% |
| capability:relative-time | 20% | 0% |
| capability:release-check | 20% | 0% |
| capability:restarts | 0% | 0% |
| capability:root-cause | 22% | 17% |
| capability:schema-discovery | 0% | 0% |
| capability:segment-comparison | 17% | 33% |
| capability:slo | 67% | 0% |
| capability:trace-analysis | 67% | 67% |
| capability:trace-correlation | 42% | 25% |
| capability:trend | 100% | 100% |
| capability:usage | 100% | 33% |
| capability:version-comparison | 0% | 33% |
| difficulty:easy | 29% | 31% |
| difficulty:hard | 33% | 17% |
| difficulty:medium | 30% | 34% |
| incident:I1 | 29% | 21% |
| incident:I10 | 100% | 100% |
| incident:I11 | 25% | 25% |
| incident:I12 | 25% | 17% |
| incident:I13 | 22% | 11% |
| incident:I14 | 17% | 67% |
| incident:I2 | 73% | 53% |
| incident:I3 | 0% | 0% |
| incident:I4 | 44% | 33% |
| incident:I5 | 0% | 0% |
| incident:I6 | 17% | 0% |
| incident:I7 | 0% | 0% |
| incident:I8 | 8% | 50% |
| incident:I9 | 33% | 0% |
| incident:S1 | 47% | 53% |
| incident:none | 27% | 31% |
| set:public | 30% | 30% |
| signal:alerts | 22% | 33% |
| signal:kubernetes | 0% | 0% |
| signal:logs | 35% | 27% |
| signal:metrics | 0% | 0% |
| signal:traces | 29% | 30% |
| task_type:aggregation | 47% | 53% |
| task_type:investigation | 17% | 9% |
| task_type:lookup | 30% | 31% |
| task_type:verification | 25% | 42% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | fail, fail, recovered pass | fail, recovered pass, recovered pass |
| checkout-alert-firings | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| checkout-health | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| checkout-slowest-call | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| consumer-lag-alerts | fail, fail, fail | fail, fail, fail |
| discover-destination-attribute | fail, fail, fail | fail, fail, fail |
| discover-gc-metric | fail, fail, fail | fail, fail, fail |
| discover-order-attributes | fail, fail, fail | fail, fail, fail |
| find-order-by-tracking-id | fail, fail, fail | fail, fail, fail |
| i1-count-failures-by-message | recovered pass, fail, fail | recovered pass, recovered pass, recovered pass |
| i1-diagnose-checkout-failures | fail, recovered pass, fail | fail, fail, fail |
| i1-error-budget | fail, recovered pass, recovered pass | fail, fail, fail |
| i1-fix-release-check | recovered pass, fail, fail | fail, fail, fail |
| i1-release-check | recovered pass, recovered pass, fail | fail, fail, fail |
| i1-triage-checkout-alert | fail, fail, fail | fail, recovered pass, recovered pass |
| i1-verify-fix | fail, fail, fail | fail, fail, fail |
| i1-what-changed | fail, fail, fail | fail, fail, fail |
| i10-gc-passes | clean pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| i11-orders-despite-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-release-check | fail, fail, fail | fail, fail, fail |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | fail, fail, fail | fail, fail, fail |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, fail |
| i12-lag-trend | fail, fail, fail | fail, fail, fail |
| i12-queue-wait | fail, fail, fail | fail, fail, fail |
| i13-cache-hits | recovered pass, recovered pass, fail | fail, fail, recovered pass |
| i13-verify-fix | fail, fail, fail | fail, fail, fail |
| i13-what-changed | fail, fail, fail | fail, fail, fail |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, recovered pass |
| i14-frontend-health | fail, recovered pass, fail | recovered pass, recovered pass, recovered pass |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i2-getproduct-p95 | fail, recovered pass, fail | fail, fail, fail |
| i2-latency-trend | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i2-triage-latency-alert | fail, recovered pass, fail | fail, fail, fail |
| i2-verify-fix | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, fail |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, fail, fail |
| i4-count-lookups-and-checkouts | fail, fail, fail | fail, fail, fail |
| i4-diagnose-product-errors | fail, recovered pass, fail | fail, fail, fail |
| i4-find-product-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i5-diagnose-checkout-outage | fail, fail, fail | fail, fail, fail |
| i6-diagnose-shipping-slowdown | fail, fail, recovered pass | fail, fail, fail |
| i7-release-check | fail, fail, fail | fail, fail, fail |
| i8-ad-failure-share | fail, fail, recovered pass | recovered pass, recovered pass, recovered pass |
| i8-diagnose-ad-errors | fail, fail, fail | fail, fail, fail |
| i8-release-check | fail, fail, fail | fail, fail, fail |
| i8-verify-fix | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| i9-ad-cpu | fail, fail, fail | fail, fail, fail |
| i9-ad-latency | recovered pass, recovered pass, fail | fail, fail, fail |
| inspect-slowest-checkout | recovered pass, recovered pass, fail | fail, fail, fail |
| intl-order-shipping | fail, fail, fail | fail, fail, fail |
| list-alert-rules | clean pass, recovered pass, recovered pass | fail, fail, recovered pass |
| list-k8s-deployments | fail, fail, fail | fail, fail, fail |
| list-trace-services | fail, recovered pass, fail | fail, recovered pass, fail |
| map-checkout-dependencies | fail, fail, fail | fail, fail, recovered pass |
| map-product-catalog-callers | fail, fail, fail | fail, fail, fail |
| order-value-by-currency | fail, fail, fail | fail, fail, fail |
| s1-count-expired-cards | clean pass, fail, recovered pass | recovered pass, clean pass, recovered pass |
| s1-explain-trace | recovered pass, fail, recovered pass | recovered pass, recovered pass, fail |
| s1-order-shipping | fail, fail, fail | fail, fail, fail |
| s1-user-checkout-failed | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| usage-top-log-producers | recovered pass, recovered pass, recovered pass | recovered pass, fail, fail |
