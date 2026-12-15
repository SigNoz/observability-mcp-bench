# Coralogix hosted MCP

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 70% (122 of 174) | 12 / 110 | 75% | 29% | 0 | 11.0 | 16.0 | 259520 | 43.3 | $0.013 | $0.025 |
| sonnet | claude-sonnet-5-5 | 71% (124 of 174) | 43 / 81 | 75% | 27% | 0 | 6.0 | 7.0 | 93028 | 27.3 | $0.112 | $0.173 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-triage | 0% | 33% |
| capability:attribute-aggregation | 100% | 100% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 58% | 83% |
| capability:before-after | 67% | 67% |
| capability:change-correlation | 67% | 53% |
| capability:content-search | 100% | 100% |
| capability:counting | 86% | 90% |
| capability:critical-path | 100% | 100% |
| capability:database | 56% | 33% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 50% | 50% |
| capability:dependency-mapping | 100% | 100% |
| capability:error-analysis | 60% | 67% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 100% | 100% |
| capability:high-cardinality | 0% | 67% |
| capability:identifier-search | 92% | 100% |
| capability:impact-analysis | 67% | 100% |
| capability:inventory | 50% | 100% |
| capability:kubernetes | 20% | 53% |
| capability:latency-analysis | 83% | 75% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 80% | 80% |
| capability:missing-telemetry | 100% | 67% |
| capability:multi-signal | 50% | 61% |
| capability:percentiles | 92% | 67% |
| capability:ranking | 67% | 42% |
| capability:ratios | 100% | 100% |
| capability:red-metrics | 56% | 33% |
| capability:relative-time | 73% | 53% |
| capability:release-check | 73% | 53% |
| capability:restarts | 0% | 100% |
| capability:root-cause | 36% | 49% |
| capability:schema-discovery | 100% | 100% |
| capability:segment-comparison | 58% | 50% |
| capability:trace-analysis | 100% | 100% |
| capability:trace-correlation | 67% | 58% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 100% | 89% |
| difficulty:easy | 82% | 76% |
| difficulty:hard | 39% | 33% |
| difficulty:medium | 74% | 82% |
| incident:I1 | 62% | 57% |
| incident:I10 | 100% | 100% |
| incident:I11 | 67% | 75% |
| incident:I12 | 75% | 75% |
| incident:I13 | 56% | 78% |
| incident:I14 | 50% | 50% |
| incident:I2 | 67% | 50% |
| incident:I3 | 0% | 33% |
| incident:I4 | 33% | 67% |
| incident:I5 | 100% | 100% |
| incident:I6 | 67% | 67% |
| incident:I7 | 100% | 67% |
| incident:I8 | 75% | 75% |
| incident:I9 | 100% | 67% |
| incident:S1 | 93% | 100% |
| incident:none | 85% | 79% |
| set:public | 70% | 71% |
| signal:alerts | 0% | 33% |
| signal:kubernetes | 20% | 53% |
| signal:logs | 64% | 70% |
| signal:metrics | 44% | 63% |
| signal:traces | 73% | 70% |
| task_type:aggregation | 85% | 79% |
| task_type:investigation | 51% | 53% |
| task_type:lookup | 88% | 93% |
| task_type:verification | 58% | 75% |

| Question | haiku | sonnet |
|---|---|---|
| checkout-health | fail, recovered pass, recovered pass | fail, fail, fail |
| checkout-slowest-call | recovered pass, recovered pass, recovered pass | clean pass, fail, recovered pass |
| discover-destination-attribute | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| discover-gc-metric | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| discover-order-attributes | recovered pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| find-order-by-tracking-id | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i1-count-failures-by-message | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-diagnose-checkout-failures | recovered pass, recovered pass, recovered pass | fail, clean pass, recovered pass |
| i1-fix-release-check | recovered pass, recovered pass, recovered pass | fail, recovered pass, fail |
| i1-release-check | fail, fail, recovered pass | recovered pass, fail, fail |
| i1-triage-checkout-alert | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| i1-verify-fix | fail, fail, fail | fail, fail, fail |
| i1-what-changed | recovered pass, recovered pass, recovered pass | recovered pass, fail, clean pass |
| i10-diagnose-ad-stalls | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| i10-gc-passes | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-orders-despite-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-release-check | recovered pass, fail, recovered pass | recovered pass, clean pass, recovered pass |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i12-lag-trend | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i12-queue-wait | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-verify-fix | recovered pass, fail, fail | recovered pass, clean pass, recovered pass |
| i13-what-changed | recovered pass, fail, fail | recovered pass, fail, fail |
| i14-diagnose-traffic-jump | fail, fail, fail | fail, fail, fail |
| i14-frontend-health | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i2-diagnose-slow-product-pages | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| i2-getproduct-p95 | fail, recovered pass, recovered pass | fail, fail, fail |
| i2-triage-latency-alert | fail, fail, fail | fail, fail, fail |
| i2-verify-fix | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, clean pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| i4-count-lookups-and-checkouts | fail, fail, fail | recovered pass, fail, fail |
| i4-diagnose-product-errors | fail, fail, fail | fail, recovered pass, recovered pass |
| i4-find-product-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i5-diagnose-checkout-outage | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i6-diagnose-shipping-slowdown | fail, fail, recovered pass | fail, fail, clean pass |
| i7-release-check | recovered pass, recovered pass, recovered pass | fail, recovered pass, clean pass |
| i8-ad-failure-share | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | recovered pass, fail, fail | recovered pass, fail, recovered pass |
| i8-release-check | fail, recovered pass, recovered pass | clean pass, fail, fail |
| i8-verify-fix | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i9-ad-cpu | recovered pass, recovered pass, recovered pass | fail, recovered pass, recovered pass |
| i9-ad-latency | recovered pass, recovered pass, recovered pass | clean pass, clean pass, fail |
| inspect-slowest-checkout | recovered pass, recovered pass, fail | fail, fail, fail |
| intl-order-shipping | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| list-k8s-deployments | fail, fail, fail | recovered pass, recovered pass, recovered pass |
| list-trace-services | clean pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-product-catalog-callers | clean pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
| s1-count-expired-cards | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| s1-explain-trace | recovered pass, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| s1-order-shipping | recovered pass, fail, recovered pass | clean pass, clean pass, recovered pass |
| s1-user-checkout-failed | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| usage-top-log-producers | recovered pass, clean pass, recovered pass | clean pass, clean pass, clean pass |
