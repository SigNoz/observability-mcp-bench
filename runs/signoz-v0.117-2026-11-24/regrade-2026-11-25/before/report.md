# SigNoz v0.117.0 with MCP v0.1.0

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 62% (121 of 195) | 97 / 24 | 67% | 36% | 0 | 7.0 | 9.0 | 120994 | 30.9 | $0.009 | $0.018 |
| sonnet | claude-sonnet-5-5 | 66% (128 of 195) | 112 / 16 | 71% | 34% | 0 | 5.0 | 6.0 | 58433 | 25.4 | $0.085 | $0.166 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 0% | 0% |
| capability:alert-inventory | 0% | 0% |
| capability:alert-triage | 11% | 44% |
| capability:attribute-aggregation | 83% | 100% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 33% | 67% |
| capability:before-after | 50% | 61% |
| capability:change-correlation | 60% | 73% |
| capability:change-detection | 100% | 33% |
| capability:content-search | 89% | 100% |
| capability:counting | 78% | 89% |
| capability:critical-path | 100% | 33% |
| capability:database | 67% | 56% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 50% | 67% |
| capability:dependency-mapping | 100% | 100% |
| capability:distinct-count | 100% | 100% |
| capability:error-analysis | 47% | 40% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 100% | 100% |
| capability:high-cardinality | 0% | 0% |
| capability:identifier-search | 75% | 75% |
| capability:impact-analysis | 100% | 67% |
| capability:inventory | 83% | 100% |
| capability:kubernetes | 27% | 40% |
| capability:latency-analysis | 67% | 83% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 60% | 60% |
| capability:metric-usage | 0% | 0% |
| capability:missing-telemetry | 100% | 67% |
| capability:multi-signal | 39% | 44% |
| capability:percentiles | 59% | 52% |
| capability:ranking | 42% | 50% |
| capability:ratios | 89% | 100% |
| capability:red-metrics | 33% | 44% |
| capability:relative-time | 67% | 53% |
| capability:release-check | 67% | 53% |
| capability:restarts | 0% | 0% |
| capability:root-cause | 41% | 49% |
| capability:schema-discovery | 100% | 100% |
| capability:segment-comparison | 25% | 50% |
| capability:slo | 100% | 100% |
| capability:trace-analysis | 100% | 33% |
| capability:trace-correlation | 67% | 100% |
| capability:trend | 100% | 33% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 100% | 100% |
| difficulty:easy | 76% | 76% |
| difficulty:hard | 44% | 61% |
| difficulty:medium | 61% | 62% |
| incident:I1 | 67% | 79% |
| incident:I10 | 83% | 83% |
| incident:I11 | 58% | 75% |
| incident:I12 | 50% | 50% |
| incident:I13 | 33% | 89% |
| incident:I14 | 0% | 17% |
| incident:I2 | 67% | 40% |
| incident:I3 | 0% | 0% |
| incident:I4 | 67% | 67% |
| incident:I5 | 100% | 100% |
| incident:I6 | 67% | 83% |
| incident:I7 | 100% | 67% |
| incident:I8 | 67% | 50% |
| incident:I9 | 67% | 100% |
| incident:S1 | 80% | 67% |
| incident:none | 71% | 75% |
| set:public | 62% | 66% |
| signal:alerts | 6% | 22% |
| signal:kubernetes | 27% | 40% |
| signal:logs | 56% | 65% |
| signal:metrics | 33% | 37% |
| signal:traces | 67% | 71% |
| task_type:aggregation | 74% | 79% |
| task_type:investigation | 47% | 56% |
| task_type:lookup | 76% | 69% |
| task_type:verification | 33% | 50% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| checkout-alert-firings | fail, fail, fail | fail, fail, fail |
| checkout-health | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| checkout-slowest-call | fail, clean pass, fail | fail, fail, fail |
| consumer-lag-alerts | fail, fail, fail | fail, fail, fail |
| discover-destination-attribute | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| discover-gc-metric | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| discover-order-attributes | clean pass, recovered pass, clean pass | recovered pass, clean pass, clean pass |
| find-order-by-tracking-id | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-count-failures-by-message | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-diagnose-checkout-failures | recovered pass, fail, clean pass | clean pass, clean pass, clean pass |
| i1-error-budget | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-fix-release-check | fail, clean pass, fail | fail, fail, clean pass |
| i1-release-check | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i1-triage-checkout-alert | clean pass, fail, fail | clean pass, recovered pass, clean pass |
| i1-verify-fix | fail, fail, fail | fail, fail, fail |
| i1-what-changed | recovered pass, clean pass, clean pass | recovered pass, clean pass, clean pass |
| i10-diagnose-ad-stalls | clean pass, fail, clean pass | fail, recovered pass, clean pass |
| i10-gc-passes | clean pass, clean pass, clean pass | clean pass, clean pass, recovered pass |
| i11-orders-despite-errors | clean pass, fail, fail | clean pass, clean pass, clean pass |
| i11-release-check | clean pass, clean pass, clean pass | clean pass, clean pass, fail |
| i11-triage-cart-alert | fail, fail, fail | fail, clean pass, fail |
| i11-what-changed | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i12-lag-trend | fail, clean pass, fail | fail, fail, fail |
| i12-queue-wait | fail, clean pass, clean pass | clean pass, clean pass, recovered pass |
| i13-cache-hits | fail, clean pass, clean pass | clean pass, clean pass, clean pass |
| i13-verify-fix | fail, fail, fail | clean pass, clean pass, clean pass |
| i13-what-changed | clean pass, fail, fail | fail, clean pass, clean pass |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, recovered pass |
| i14-frontend-health | fail, fail, fail | fail, fail, fail |
| i2-diagnose-slow-product-pages | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i2-getproduct-p95 | clean pass, recovered pass, clean pass | clean pass, fail, clean pass |
| i2-latency-trend | recovered pass, clean pass, recovered pass | fail, clean pass, fail |
| i2-triage-latency-alert | fail, fail, fail | fail, fail, fail |
| i2-verify-fix | fail, fail, clean pass | fail, fail, fail |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | fail, fail, fail |
| i4-count-lookups-and-checkouts | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i4-diagnose-product-errors | fail, fail, fail | fail, fail, fail |
| i4-find-product-errors | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| i5-diagnose-checkout-outage | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i6-diagnose-shipping-slowdown | clean pass, fail, fail | clean pass, clean pass, fail |
| i7-release-check | clean pass, clean pass, clean pass | clean pass, clean pass, fail |
| i8-ad-failure-share | clean pass, clean pass, clean pass | recovered pass, clean pass, clean pass |
| i8-diagnose-ad-errors | clean pass, fail, clean pass | fail, fail, fail |
| i8-release-check | fail, fail, fail | fail, fail, unresolved |
| i8-verify-fix | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i9-ad-cpu | clean pass, clean pass, fail | clean pass, clean pass, clean pass |
| i9-ad-latency | clean pass, clean pass, fail | clean pass, clean pass, clean pass |
| inspect-slowest-checkout | fail, clean pass, fail | clean pass, clean pass, clean pass |
| intl-order-shipping | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| list-alert-rules | fail, fail, fail | fail, fail, fail |
| list-k8s-deployments | fail, clean pass, clean pass | recovered pass, clean pass, clean pass |
| list-trace-services | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-product-catalog-callers | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| order-value-by-currency | clean pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| s1-count-expired-cards | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| s1-explain-trace | recovered pass, recovered pass, recovered pass | clean pass, fail, fail |
| s1-order-shipping | fail, fail, fail | fail, fail, fail |
| s1-user-checkout-failed | clean pass, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| usage-top-log-producers | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
