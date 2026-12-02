-- Query these views for answer keys; raw MergeTree tables keep all receipts.
-- Windows are applied by answer-key queries as [start, end).
-- Every view dedupes with LIMIT 1 BY, not a window function: ClickHouse pushes a filter on a
-- LIMIT BY key (TimeUnix, MetricName, Timestamp, ServiceName) below the dedup, so a query reads
-- only its window instead of sorting the whole table.
-- A retransmitted span repeats its start and service, so they join the span's identity as keys
-- a window can filter on; among copies the longest Duration wins.
CREATE OR REPLACE VIEW otel.traces_dedup AS
SELECT * FROM otel.otel_traces
ORDER BY Duration DESC
LIMIT 1 BY TraceId, SpanId, Timestamp, ServiceName;

-- SHA256 covers every exported log field; maps are sorted before hashing. Rows dedupe on those
-- same fields, so equal hashes are equal keys.
CREATE OR REPLACE VIEW otel.logs_dedup AS
SELECT *, hex(SHA256(toJSONString(tuple(
    Timestamp,
    TraceId,
    SpanId,
    TraceFlags,
    SeverityText,
    SeverityNumber,
    ServiceName,
    Body,
    ResourceSchemaUrl,
    mapSort(ResourceAttributes),
    ScopeSchemaUrl,
    ScopeName,
    ScopeVersion,
    mapSort(ScopeAttributes),
    mapSort(LogAttributes),
    EventName
)))) AS ContentHash
FROM otel.otel_logs
LIMIT 1 BY Timestamp,
           TraceId,
           SpanId,
           TraceFlags,
           SeverityText,
           SeverityNumber,
           ServiceName,
           Body,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeSchemaUrl,
           ScopeName,
           ScopeVersion,
           mapSort(ScopeAttributes),
           mapSort(LogAttributes),
           EventName;

CREATE OR REPLACE VIEW otel.metrics_gauge_dedup AS
SELECT * FROM otel.otel_metrics_gauge
ORDER BY Value DESC
LIMIT 1 BY ServiceName,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeName,
           ScopeVersion,
           ScopeSchemaUrl,
           mapSort(ScopeAttributes),
           MetricName,
           MetricUnit,
           mapSort(Attributes),
           StartTimeUnix,
           TimeUnix;

CREATE OR REPLACE VIEW otel.metrics_sum_dedup AS
SELECT * FROM otel.otel_metrics_sum
ORDER BY Value DESC
LIMIT 1 BY ServiceName,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeName,
           ScopeVersion,
           ScopeSchemaUrl,
           mapSort(ScopeAttributes),
           MetricName,
           MetricUnit,
           mapSort(Attributes),
           StartTimeUnix,
           TimeUnix,
           AggregationTemporality,
           IsMonotonic;

CREATE OR REPLACE VIEW otel.metrics_histogram_dedup AS
SELECT * FROM otel.otel_metrics_histogram
ORDER BY Count DESC, Sum DESC
LIMIT 1 BY ServiceName,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeName,
           ScopeVersion,
           ScopeSchemaUrl,
           mapSort(ScopeAttributes),
           MetricName,
           MetricUnit,
           mapSort(Attributes),
           StartTimeUnix,
           TimeUnix,
           AggregationTemporality;

CREATE OR REPLACE VIEW otel.metrics_exp_histogram_dedup AS
SELECT * FROM otel.otel_metrics_exp_histogram
ORDER BY Count DESC, Sum DESC
LIMIT 1 BY ServiceName,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeName,
           ScopeVersion,
           ScopeSchemaUrl,
           mapSort(ScopeAttributes),
           MetricName,
           MetricUnit,
           mapSort(Attributes),
           StartTimeUnix,
           TimeUnix,
           AggregationTemporality;

CREATE OR REPLACE VIEW otel.metrics_summary_dedup AS
SELECT * FROM otel.otel_metrics_summary
ORDER BY Count DESC, Sum DESC
LIMIT 1 BY ServiceName,
           ResourceSchemaUrl,
           mapSort(ResourceAttributes),
           ScopeName,
           ScopeVersion,
           ScopeSchemaUrl,
           mapSort(ScopeAttributes),
           MetricName,
           MetricUnit,
           mapSort(Attributes),
           StartTimeUnix,
           TimeUnix;
