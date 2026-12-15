# Coralogix CLI 0.1.38

> **Configuration.** Claude Code used the signed cx CLI through a local launcher. Clean and recovered passes reflect command outcomes. Pass rates weight questions equally and omit infrastructure failures. The CLI could query earlier team data. Timed attempts ran together. Post-run attempts ran one at a time. JSON escaping can interfere with quote verification. Four eligible Haiku attempts and seven eligible Sonnet attempts remained unresolved and count as non-passes.

| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds | Median cost | Cost per correct answer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | claude-haiku-5-5 | 67% (127 of 184) | 21 / 106 | 73% | 28% | 0 | 13.5 | 22.0 | 376778 | 50.6 | $0.018 | $0.038 |
| sonnet | claude-sonnet-5-5 | 67% (129 of 188) | 41 / 88 | 74% | 27% | 0 | 9.0 | 11.0 | 132172 | 29.7 | $0.153 | $0.265 |

| Tag | haiku | sonnet |
|---|---|---|
| capability:alert-history | 100% | 100% |
| capability:alert-inventory | 100% | 100% |
| capability:alert-triage | 0% | 11% |
| capability:attribute-aggregation | 100% | 100% |
| capability:attribute-extraction | 100% | 100% |
| capability:attribute-lookup | 67% | 67% |
| capability:before-after | 56% | 78% |
| capability:change-correlation | 60% | 73% |
| capability:change-detection | 67% | 0% |
| capability:content-search | 100% | 100% |
| capability:counting | 89% | 89% |
| capability:critical-path | 100% | 100% |
| capability:database | 44% | 44% |
| capability:deduplication | 100% | 100% |
| capability:dependency-failure | 33% | 17% |
| capability:dependency-mapping | 67% | 100% |
| capability:distinct-count | 100% | 100% |
| capability:error-analysis | 47% | 60% |
| capability:error-grouping | 100% | 100% |
| capability:group-by | 100% | 100% |
| capability:high-cardinality | 0% | 0% |
| capability:identifier-search | 100% | 100% |
| capability:impact-analysis | 100% | 100% |
| capability:inventory | 50% | 50% |
| capability:kubernetes | 27% | 27% |
| capability:latency-analysis | 56% | 44% |
| capability:log-search | 100% | 100% |
| capability:memory | 0% | 0% |
| capability:messaging | 67% | 80% |
| capability:metric-usage | 100% | 100% |
| capability:missing-telemetry | 0% | 0% |
| capability:multi-signal | 47% | 47% |
| capability:percentiles | 89% | 74% |
| capability:ranking | 75% | 67% |
| capability:ratios | 100% | 89% |
| capability:red-metrics | 56% | 11% |
| capability:relative-time | 27% | 53% |
| capability:release-check | 27% | 53% |
| capability:restarts | 67% | 67% |
| capability:root-cause | 22% | 31% |
| capability:schema-discovery | 100% | 100% |
| capability:segment-comparison | 33% | 25% |
| capability:slo | 100% | 67% |
| capability:trace-analysis | 100% | 100% |
| capability:trace-correlation | 75% | 75% |
| capability:trend | 67% | 0% |
| capability:usage | 100% | 100% |
| capability:version-comparison | 89% | 100% |
| difficulty:easy | 78% | 78% |
| difficulty:hard | 33% | 28% |
| difficulty:medium | 72% | 75% |
| incident:I1 | 50% | 67% |
| incident:I10 | 100% | 100% |
| incident:I11 | 75% | 75% |
| incident:I12 | 75% | 75% |
| incident:I13 | 56% | 56% |
| incident:I14 | 33% | 17% |
| incident:I2 | 53% | 47% |
| incident:I3 | 22% | 22% |
| incident:I4 | 33% | 33% |
| incident:I5 | 67% | 33% |
| incident:I6 | 50% | 50% |
| incident:I7 | 0% | 0% |
| incident:I8 | 58% | 75% |
| incident:I9 | 83% | 83% |
| incident:S1 | 100% | 100% |
| incident:none | 90% | 85% |
| set:public | 67% | 67% |
| signal:alerts | 50% | 56% |
| signal:kubernetes | 27% | 27% |
| signal:logs | 56% | 56% |
| signal:metrics | 48% | 48% |
| signal:traces | 65% | 66% |
| task_type:aggregation | 88% | 75% |
| task_type:investigation | 38% | 43% |
| task_type:lookup | 87% | 89% |
| task_type:verification | 42% | 67% |

| Question | haiku | sonnet |
|---|---|---|
| cart-distinct-users | infrastructure, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| checkout-alert-firings | recovered pass, clean pass, recovered pass | clean pass, clean pass, recovered pass |
| checkout-health | recovered pass, recovered pass, recovered pass | fail, fail, fail |
| checkout-slowest-call | recovered pass, recovered pass, recovered pass | fail, clean pass, clean pass |
| consumer-lag-alerts | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| discover-destination-attribute | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, recovered pass |
| discover-gc-metric | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| discover-order-attributes | recovered pass, recovered pass, recovered pass | clean pass, recovered pass, clean pass |
| find-order-by-tracking-id | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-count-failures-by-message | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-diagnose-checkout-failures | fail, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i1-error-budget | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, fail |
| i1-fix-release-check | recovered pass, fail, fail | infrastructure, infrastructure, fail |
| i1-release-check | infrastructure, infrastructure, unresolved | recovered pass, recovered pass, recovered pass |
| i1-triage-checkout-alert | fail, fail, fail | unresolved, recovered pass, fail |
| i1-verify-fix | infrastructure, fail, fail | recovered pass, fail, fail |
| i1-what-changed | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| i10-gc-passes | clean pass, recovered pass, clean pass | clean pass, clean pass, recovered pass |
| i11-orders-despite-errors | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i11-release-check | recovered pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| i11-triage-cart-alert | fail, fail, fail | fail, fail, fail |
| i11-what-changed | recovered pass, recovered pass, clean pass | recovered pass, recovered pass, recovered pass |
| i12-diagnose-fraud-backlog | fail, fail, fail | fail, fail, fail |
| i12-duplicate-events | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i12-lag-trend | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i12-queue-wait | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-cache-hits | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i13-verify-fix | recovered pass, unresolved, fail | recovered pass, unresolved, unresolved |
| i13-what-changed | fail, recovered pass, fail | fail, fail, recovered pass |
| i14-diagnose-traffic-jump | fail, fail, fail | recovered pass, fail, unresolved |
| i14-frontend-health | recovered pass, clean pass, fail | fail, fail, fail |
| i2-diagnose-slow-product-pages | recovered pass, unresolved, recovered pass | unresolved, clean pass, unresolved |
| i2-getproduct-p95 | recovered pass, fail, recovered pass | clean pass, recovered pass, recovered pass |
| i2-latency-trend | clean pass, recovered pass, fail | fail, fail, fail |
| i2-triage-latency-alert | fail, fail, fail | fail, fail, fail |
| i2-verify-fix | fail, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i3-diagnose-confirmation-warnings | fail, fail, fail | fail, fail, fail |
| i3-memory-growth | fail, fail, fail | fail, fail, fail |
| i3-pod-restarts | recovered pass, recovered pass, fail | fail, recovered pass, recovered pass |
| i4-count-lookups-and-checkouts | fail, fail, fail | fail, fail, fail |
| i4-diagnose-product-errors | fail, fail, fail | fail, fail, fail |
| i4-find-product-errors | clean pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i5-diagnose-checkout-outage | recovered pass, fail, recovered pass | fail, fail, recovered pass |
| i6-diagnose-shipping-slowdown | fail, fail, unresolved | fail, fail, fail |
| i7-release-check | infrastructure, infrastructure, fail | fail, infrastructure, infrastructure |
| i8-ad-failure-share | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| i8-diagnose-ad-errors | recovered pass, fail, recovered pass | fail, recovered pass, fail |
| i8-release-check | infrastructure, infrastructure, fail | fail, recovered pass, recovered pass |
| i8-verify-fix | fail, clean pass, recovered pass | recovered pass, recovered pass, recovered pass |
| i9-ad-cpu | clean pass, fail, recovered pass | unresolved, recovered pass, recovered pass |
| i9-ad-latency | recovered pass, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| inspect-slowest-checkout | clean pass, recovered pass, recovered pass | clean pass, clean pass, recovered pass |
| intl-order-shipping | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| list-alert-rules | clean pass, clean pass, clean pass | recovered pass, recovered pass, clean pass |
| list-k8s-deployments | fail, fail, fail | fail, fail, fail |
| list-trace-services | clean pass, clean pass, clean pass | clean pass, clean pass, clean pass |
| map-checkout-dependencies | fail, fail, recovered pass | clean pass, recovered pass, recovered pass |
| map-product-catalog-callers | recovered pass, recovered pass, recovered pass | clean pass, clean pass, clean pass |
| order-value-by-currency | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| s1-count-expired-cards | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, clean pass |
| s1-explain-trace | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| s1-order-shipping | recovered pass, recovered pass, recovered pass | recovered pass, recovered pass, recovered pass |
| s1-user-checkout-failed | recovered pass, recovered pass, recovered pass | recovered pass, clean pass, clean pass |
| usage-top-log-producers | recovered pass, recovered pass, clean pass | clean pass, clean pass, clean pass |
