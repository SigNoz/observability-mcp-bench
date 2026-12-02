#!/usr/bin/env python3
"""Live, deterministic plumbing checks, three settled five-minute parity windows. No models."""
import argparse
import copy
import hashlib
import json
import re
import signal
import time
import urllib.error
import urllib.request

import local_profile as profile

KINDS = ['gauge', 'sum', 'histogram', 'exp_histogram', 'summary']
CANARY = 'local-profile-canary'
CORE = {'checkout', 'payment', 'cart', 'product-catalog', 'recommendation', 'shipping',
        'currency', 'email', 'ad', 'frontend', 'load-generator', 'accounting', 'fraud-detection'}


def sql(stack, query):
    service = 'clickhouse' if stack == 'copy' else 'bench-signoz-telemetrystore-clickhouse-0-0'
    output = profile.run(profile.compose(stack, 'exec', '-T', service, 'clickhouse-client', '--query', query + ' FORMAT JSONEachRow'))
    return [json.loads(line) for line in output.splitlines() if line]


def api_sql(query, start, end):
    body = {'schemaVersion': 'v1', 'start': int(start * 1000), 'end': int(end * 1000),
            'requestType': 'raw', 'noCache': True,
            'compositeQuery': {'queries': [{'type': 'clickhouse_sql', 'spec': {'name': 'A', 'query': query}}]}}
    result = profile.http('POST', '/api/v5/query_range', body, api_key=profile.read_env()['SIGNOZ_API_KEY'])
    return [row['data'] for item in result['data']['data']['results'] for row in item.get('rows') or []]


def mcp(method, params=None, request_id=1):
    body = {'jsonrpc': '2.0', 'id': request_id, 'method': method}
    if params is not None:
        body['params'] = params
    request = urllib.request.Request(profile.MCP, data=json.dumps(body).encode(), headers={
        'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
        'MCP-Protocol-Version': '2025-11-25'})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read().decode()
        if response.headers.get('Content-Type', '').startswith('text/event-stream'):
            messages = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith('data: ')]
            value = next(m for m in messages if m.get('id') == request_id)
        else:
            value = json.loads(raw)
    assert 'error' not in value, value.get('error')
    return value['result']


def check_mcp(start, end, report):
    report['mcp_initialize'] = mcp('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
        'clientInfo': {'name': 'local-e2e', 'version': '1'}})
    build = report['mcp_build']
    if build['source'] == 'release':
        assert report['mcp_initialize']['serverInfo']['version'].lstrip('v') == build['version'].lstrip('v'), 'MCP runtime version differs from release pin'
    tools, cursor = [], None
    while True:
        page = mcp('tools/list', {'cursor': cursor} if cursor else {}, request_id=2)
        tools.extend(tool['name'] for tool in page['tools'])
        cursor = page.get('nextCursor')
        if not cursor:
            break
    report['mcp_tool_names'] = sorted(tools)
    required = {'signoz_list_services', 'signoz_search_logs', 'signoz_search_traces', 'signoz_list_metrics'}
    assert required <= set(tools), ('MCP tools missing', sorted(required - set(tools)))
    common = {'start': str(start * 1000), 'end': str(end * 1000),
              'searchContext': 'Verify that the local demo has services, logs, traces and metrics through the pinned MCP release.'}
    checks = report['mcp_checks'] = {}
    for name, arguments in [
        ('signoz_list_services', {'limit': '100'}),
        ('signoz_search_logs', {'service': 'checkout', 'limit': '5'}),
        ('signoz_search_traces', {'service': 'checkout', 'limit': '5'}),
        ('signoz_list_metrics', {'searchText': 'demo.payment.transactions', 'limit': '10'}),
    ]:
        arguments = dict(common, **arguments)
        result = mcp('tools/call', {'name': name, 'arguments': arguments}, request_id=3 + len(checks))
        check = checks[name] = {'arguments': arguments, 'result': result}
        assert not result.get('isError'), (name, result)
        payload = json.loads(next(b['text'] for b in result['content'] if b.get('type') == 'text'))
        if name == 'signoz_list_services':
            report['mcp'] = result
            report['mcp_service_names'] = sorted(row['serviceName'] for row in payload['data'])
            assert CORE <= set(report['mcp_service_names']), 'MCP omitted core demo services'
            check['row_count'] = len(payload['data'])
        elif name == 'signoz_list_metrics':
            names = [row['metricName'] for row in payload['data']['metrics']]
            assert 'demo.payment.transactions' in names, ('MCP omitted demo payment metric', names)
            check['metric_names'] = names
            check['row_count'] = len(names)
        else:
            rows = [row['data'] for item in payload['data']['data']['results'] for row in item.get('rows') or []]
            assert rows, ('MCP returned no demo rows', name)
            if name == 'signoz_search_traces':
                assert all(row['service.name'] == 'checkout' and row['trace_id'] for row in rows), rows
            else:
                assert all(row.get('body') for row in rows), rows
            check['row_count'] = len(rows)
        check['passed'] = True


def counters(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        lines = response.read().decode().splitlines()
    assert any(line.startswith('otelcol_receiver_accepted_spans') for line in lines), 'Missing collector receiver counters'
    interesting = ['receiver_refused_', 'exporter_enqueue_failed_', 'exporter_send_failed_', 'exporter_queue_size']
    return {line.rsplit(' ', 1)[0]: float(line.rsplit(' ', 1)[1]) for line in lines
            if line and not line.startswith('#') and any(term in line for term in interesting)}


def container_states():
    containers = [c for resources in profile.inventory().values() for c in resources['container']]
    output = profile.run(['docker', 'inspect', '--format',
                          '{{json .Name}} {{json .State}} {{.RestartCount}} {{.HostConfig.Memory}}', *containers])
    result = {}
    for line in output.splitlines():
        name, rest = line.split(' ', 1)
        state, restarts, memory_limit = rest.rsplit(' ', 2)
        state = json.loads(state)
        result[json.loads(name)] = {'status': state['Status'], 'oom_killed': state['OOMKilled'],
                                    'exit_code': state['ExitCode'], 'restarts': int(restarts),
                                    'started_at': state['StartedAt'], 'memory_limit_bytes': int(memory_limit)}
    return result


def archive_cleanup():
    dest = profile.LOCAL / 'archive-check.jsonl'
    profile.run(profile.compose('copy', 'cp', 'collector:/archive/telemetry.jsonl', dest))
    records = 0

    def scan(value):
        if isinstance(value, dict):
            key = value.get('key', '')
            assert not re.search(r'(^|[.])feature_flag[._]', key), key
            assert key not in ['demo.synthetic_request', 'user_agent.synthetic.type'], key
            assert all(event.get('name') not in ['feature_flag', 'feature_flag.evaluation']
                       for event in value.get('events', []))
            if key == 'service.name':
                assert value['value'].get('stringValue') not in ['flagd', 'flagd-ui']
            if key == 'rpc.service':
                assert not value['value'].get('stringValue', '').startswith('flagd.')
            if 'spanId' in value and 'name' in value:
                assert not re.search(r'(^|/|[.])flagd[.]', value['name'])
            for child in value.values():
                scan(child)
        elif isinstance(value, list):
            for child in value:
                scan(child)

    try:
        with dest.open() as archive:
            for line in archive:
                scan(json.loads(line))
                records += 1
    finally:
        dest.unlink(missing_ok=True)
    assert records > 0
    return {'batches_scanned': records, 'leaks': 0}


def attrs(values):
    return [{'key': key, 'value': {'stringValue': value}} for key, value in values.items()]


def error_probe():
    """Exercise a real application error without changing flags or stored state."""
    url = 'http://127.0.0.1:18081/api/products/invalid-product'
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            status = response.status
    except urllib.error.HTTPError as response:
        status = response.code
        response.close()
    assert status >= 400, ('invalid-product request unexpectedly succeeded', status)
    return {'at': time.time(), 'path': '/api/products/invalid-product', 'http_status': status}


def send_canary():
    now = time.time_ns()
    trace_id, span_id = f'{now:032x}', f'{now:016x}'[-16:]
    attributes = attrs({'service.name': CANARY, 'feature_flag.key': 'drop-me',
                        'demo.synthetic_request': 'drop-me', 'user_agent.synthetic.type': 'drop-me'})
    resource = {'attributes': attributes}
    scope = {'name': 'local-e2e', 'attributes': attrs({'feature_flag.scope': 'drop-me'})}
    span = {'traceId': trace_id, 'spanId': span_id, 'name': 'local-dedup',
            'startTimeUnixNano': str(now), 'endTimeUnixNano': str(now + 1000), 'kind': 2,
            'attributes': attrs({'feature_flag.span': 'drop-me', 'feature_flag_variant': 'drop-me'}),
            'events': [{'name': 'feature_flag.evaluation', 'timeUnixNano': str(now)},
                       {'name': 'exception', 'timeUnixNano': str(now),
                        'attributes': attrs({'exception.message': 'retained', 'feature_flag.event': 'drop-me'})}]}
    log = {'timeUnixNano': str(now), 'severityNumber': 9, 'severityText': 'INFO',
           'body': {'stringValue': 'local-dedup-' + trace_id},
           'attributes': attrs({'feature_flag.log': 'drop-me', 'feature_flag_provider_name': 'drop-me',
                                'user_agent.synthetic.type': 'drop-me'})}
    types = {'gauge': {'asDouble': 2.0}, 'sum': {'asDouble': 3.0},
             'histogram': {'count': '2', 'sum': 3.0, 'bucketCounts': ['1', '1'], 'explicitBounds': [1.5]},
             'exponentialHistogram': {'count': '2', 'sum': 3.0, 'scale': 0, 'zeroCount': '0',
                                      'positive': {'offset': 0, 'bucketCounts': ['2']}},
             'summary': {'count': '2', 'sum': 3.0, 'quantileValues': [{'quantile': .5, 'value': 1.5}]}}
    metrics = []
    for kind, values in types.items():
        data = {'dataPoints': [dict(values, startTimeUnixNano=str(now - 1000), timeUnixNano=str(now + delta),
                                    attributes=attrs({'feature_flag.point': 'drop-me'})) for delta in [0, 500]]}
        if kind in ['sum', 'histogram', 'exponentialHistogram']:
            data['aggregationTemporality'] = 2
        if kind == 'sum':
            data['isMonotonic'] = True
        metrics.append({'name': 'local.dedup.' + kind, kind: data})
    payloads = {'traces': {'resourceSpans': [{'resource': resource, 'scopeSpans': [{'scope': scope, 'spans': [span]}]}]},
                'logs': {'resourceLogs': [{'resource': resource, 'scopeLogs': [{'scope': scope, 'logRecords': [log]}]}]},
                'metrics': {'resourceMetrics': [{'resource': resource, 'scopeMetrics': [{'scope': scope, 'metrics': metrics}]}]}}
    for signal, payload in payloads.items():
        resource_key = next(iter(payload))
        for attempt in range(4):
            sent = copy.deepcopy(payload)
            if attempt == 1:
                sent[resource_key][0]['resource']['attributes'].reverse()
            if attempt == 2:
                sent[resource_key][0]['resource']['attributes'] = attrs({'service.name': 'flagd'})
            if attempt == 3:
                if signal == 'traces':
                    item = sent[resource_key][0]['scopeSpans'][0]['spans'][0]
                    item['name'] = 'grpc.flagd.evaluation.v2.Service/EventStream'
                    item['attributes'] += attrs({'rpc.service': 'flagd.evaluation.v2.Service'})
                elif signal == 'logs':
                    sent[resource_key][0]['scopeLogs'][0]['logRecords'][0]['attributes'] += attrs({'rpc.service': 'flagd.evaluation.v2.Service'})
                else:
                    for metric in sent[resource_key][0]['scopeMetrics'][0]['metrics']:
                        data = next(value for key,value in metric.items() if key != 'name')
                        for point in data['dataPoints']:
                            point['attributes'] += attrs({'rpc.service': 'flagd.evaluation.v2.Service'})
            request = urllib.request.Request('http://127.0.0.1:14318/v1/' + signal,
                                             data=json.dumps(sent).encode(), headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(request, timeout=10) as response:
                assert not json.load(response).get('partialSuccess')
    return {'trace_id': trace_id, 'span_id': span_id, 'timestamp_ns': now, 'log_body': log['body']['stringValue']}


def dedup(canary):
    tables = [('otel_traces', 'traces_dedup', f"TraceId='{canary['trace_id']}' AND SpanId='{canary['span_id']}'", 1),
              ('otel_logs', 'logs_dedup', f"Body='{canary['log_body']}'", 1)]
    tables += [('otel_metrics_' + kind, 'metrics_' + kind + '_dedup',
                f"ServiceName='{CANARY}' AND TimeUnix >= fromUnixTimestamp64Nano({canary['timestamp_ns']})", 2) for kind in KINDS]
    report = {}
    for raw, view, where, expected in tables:
        receipts = int(sql('copy', f'SELECT count() AS n FROM otel.{raw} WHERE {where}')[0]['n'])
        distinct = int(sql('copy', f'SELECT count() AS n FROM otel.{view} WHERE {where}')[0]['n'])
        assert (receipts, distinct) == (2 * expected, expected), (raw, receipts, distinct)
        report[view] = {'receipts': receipts, 'distinct': distinct}
    events = sql('copy', f"SELECT `Events.Name` AS names FROM otel.traces_dedup WHERE TraceId='{canary['trace_id']}'")[0]['names']
    assert events == ['exception'], events
    return report


def leaked_key(keys):
    return f"arrayExists(k -> match(k, '(^|[.])feature_flag[._]') OR k IN ('demo.synthetic_request', 'user_agent.synthetic.type'), {keys})"


def flag_names():
    flags = json.loads((profile.LOCAL / 'demo/src/flagd/demo.flagd.json').read_text())['flags']
    return '[' + ', '.join(f"'{name}'" for name in sorted(flags)) + ']'


def leaked_value(values):
    """Flag names inside values: a log line or error message can name the fault it came from."""
    return f"arrayExists(v -> multiSearchAnyCaseInsensitive(v, {flag_names()}), {values})"


def leaks():
    report = {}
    targets = [('copy', 'otel', 'otel_traces'), ('copy', 'otel', 'otel_logs')]
    targets += [('copy', 'otel', 'otel_metrics_' + kind) for kind in KINDS]
    targets += [('signoz', 'signoz_traces', 'distributed_signoz_index_v3'),
                ('signoz', 'signoz_logs', 'distributed_logs_v2'),
                ('signoz', 'signoz_metrics', 'distributed_time_series_v4')]
    for stack, database, table in targets:
        columns = sql(stack, f"SELECT name,type FROM system.columns WHERE database='{database}' AND table='{table}'")
        assert columns, (database, table)
        predicates = []
        names = {c['name'] for c in columns}
        for col in columns:
            name, kind = col['name'], col['type']
            if kind.startswith('Map('):
                predicates.append(leaked_key(f'mapKeys(`{name}`)'))
                if stack == 'copy':
                    predicates.append(leaked_value(f'mapValues(`{name}`)'))
                predicates.append(f"startsWith(toString(`{name}`['rpc.service']), 'flagd.')")
            elif kind.startswith('Array(Map('):
                predicates.append(f"arrayExists(m -> {leaked_key('mapKeys(m)')}, `{name}`)")
        if stack == 'copy':
            predicates.append("ServiceName IN ('flagd', 'flagd-ui')")
            for text in ['Body', 'StatusMessage', 'SpanName']:
                if text in names:
                    predicates.append(leaked_value(f'[`{text}`]'))
            if 'SpanName' in names:
                predicates.append("match(SpanName, '(^|/|[.])flagd[.]')")
            if 'Events.Name' in names:
                predicates.append("hasAny(`Events.Name`, ['feature_flag', 'feature_flag.evaluation'])")
        else:
            if 'name' in names:
                predicates.append("match(name, '(^|/|[.])flagd[.]')")
            for map_name in ['resources_string', 'attributes_string']:
                if map_name in names:
                    predicates.append(f"`{map_name}`['service.name'] IN ('flagd', 'flagd-ui')")
            if 'labels' in names:
                # Time-series labels are JSON, not a Map column in this release.
                predicates.append(leaked_key('JSONExtractKeys(labels)'))
                predicates.append("JSONExtractString(labels, 'service.name') IN ('flagd', 'flagd-ui')")
        assert predicates, (database, table, names)
        count = int(sql(stack, f'SELECT countIf({" OR ".join(predicates)}) AS n FROM {database}.{table}')[0]['n'])
        report[f'{stack}:{database}.{table}'] = count
        assert count == 0, (table, count)
    # The span detail model includes event/scope fields absent from the search index.
    model_leaks = int(sql('signoz', "SELECT countIf(match(model, '\\\"(?:[^\\\"]*[.])?(?:feature_flag[._][^\\\"]*|demo\\.synthetic_request|user_agent\\.synthetic\\.type)\\\"')) AS n FROM signoz_traces.distributed_signoz_spans")[0]['n'])
    report['signoz:full_span_models'] = model_leaks
    assert model_leaks == 0, ('full span models leaked keys', model_leaks)
    return report


def parity(start, windows):
    result = []
    for number in range(windows):
        left, right = start + number * 300, start + (number + 1) * 300
        canonical = sql('copy', f"""SELECT ServiceName AS service, count() AS spans, countIf(StatusCode='Error') AS errors
            FROM otel.traces_dedup WHERE Timestamp >= fromUnixTimestamp64Milli({left*1000})
            AND Timestamp < fromUnixTimestamp64Milli({right*1000}) AND ServiceName != '{CANARY}' GROUP BY service""")
        vendor = api_sql(f"""SELECT resources_string['service.name'] AS service, count() AS spans, countIf(status_code=2) AS errors
            FROM signoz_traces.distributed_signoz_index_v3 WHERE timestamp >= fromUnixTimestamp64Milli({left*1000})
            AND timestamp < fromUnixTimestamp64Milli({right*1000}) AND resources_string['service.name'] != '{CANARY}' GROUP BY service""", left, right)
        by_copy = {row['service']: row for row in canonical}
        by_vendor = {row['service']: row for row in vendor}
        rows = []
        for service in sorted(by_copy.keys() | by_vendor.keys()):
            a, b = by_copy.get(service, {}), by_vendor.get(service, {})
            entry = {'service': service, 'copy_spans': int(a.get('spans', 0)), 'signoz_spans': int(b.get('spans', 0)),
                     'copy_errors': int(a.get('errors', 0)), 'signoz_errors': int(b.get('errors', 0))}
            entry['span_delta'] = entry['signoz_spans'] - entry['copy_spans']
            entry['error_delta'] = entry['signoz_errors'] - entry['copy_errors']
            rows.append(entry)
        assert CORE <= by_copy.keys(), ('missing core trace services', sorted(CORE - by_copy.keys()))
        result.append({'start': left, 'end': right, 'services': rows,
                       'copy_spans': sum(r['copy_spans'] for r in rows), 'signoz_spans': sum(r['signoz_spans'] for r in rows),
                       'copy_errors': sum(r['copy_errors'] for r in rows), 'signoz_errors': sum(r['signoz_errors'] for r in rows)})
    return result


def check_signals():
    report = {}
    for stack, table, service_column in [
        ('copy', 'otel.traces_dedup', 'ServiceName'), ('copy', 'otel.logs_dedup', 'ServiceName'),
        ('copy', 'otel.metrics_sum_dedup', 'ServiceName'),
        ('signoz', 'signoz_traces.distributed_signoz_index_v3', "resources_string['service.name']"),
        ('signoz', 'signoz_logs.distributed_logs_v2', "resources_string['service.name']"),
        ('signoz', 'signoz_metrics.distributed_time_series_v4', "JSONExtractString(labels, 'service.name')")]:
        rows = sql(stack, f'SELECT {service_column} AS service, count() AS n FROM {table} GROUP BY service')
        demo = {r['service']: int(r['n']) for r in rows if r['service'] in CORE}
        assert demo, ('no demo signal', stack, table)
        report[f'{stack}:{table}'] = demo
    sample_count = int(sql('signoz', """SELECT count() AS n FROM signoz_metrics.distributed_samples_v4
        WHERE fingerprint IN (SELECT fingerprint FROM signoz_metrics.distributed_time_series_v4
        WHERE JSONExtractString(labels, 'service.name') IN ('checkout','payment','cart','product-catalog',
        'recommendation','shipping','currency','email','ad','frontend','load-generator','accounting','fraud-detection'))""")[0]['n'])
    assert sample_count > 0, 'SigNoz has metric metadata but no demo samples'
    report['signoz:demo_metric_samples'] = sample_count
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wait', action='store_true', help='Wait, sampling memory and collector counters every 30 seconds')
    parser.add_argument('--windows', type=int, default=3)
    parser.add_argument('--settle-seconds', type=int, default=120)
    parser.add_argument('--down', action='store_true', help='Always tear down the profile after this check')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, profile.interrupted)
    assert args.windows >= 2 and args.settle_seconds >= 60
    state = json.loads((profile.LOCAL / 'state.json').read_text())
    start = int(state['traffic_started_at']) + 1
    end = start + max(600, 300 * args.windows) + args.settle_seconds
    samples, counter_samples = [], []
    report = {'pins': profile.PINS, 'traffic_started_at': start,
              'resource_ledger': profile.inventory(),
              'mcp_build': state['mcp_build'],
              'mcp_binary_sha256': hashlib.sha256((profile.LOCAL / 'signoz-mcp-server').read_bytes()).hexdigest()}
    try:
        canary = send_canary()
        report['canary'] = canary
        report['containers_before'] = container_states()
        assert all(s['memory_limit_bytes'] > 0 for s in report['containers_before'].values())
        assert sum(s['memory_limit_bytes'] for s in report['containers_before'].values()) <= profile.memory_budget()
        report['clickhouse_server_settings'] = {
            stack: sql(stack, "SELECT name,value FROM system.server_settings WHERE name IN "
                       "('max_server_memory_usage','background_pool_size','background_schedule_pool_size')")
            for stack in ['copy', 'signoz']}
        for stack, rows in report['clickhouse_server_settings'].items():
            settings = {r['name']: int(r['value']) for r in rows}
            assert settings['background_pool_size'] <= 4 and settings['background_schedule_pool_size'] <= 8, stack
        probe_windows = set()
        report['error_probes'] = []
        while True:
            window = int((time.time() - start) // 300)
            if 0 <= window < args.windows and window not in probe_windows:
                report['error_probes'].append(error_probe())
                probe_windows.add(window)
            samples.append(profile.stats())
            counter_samples.append({name: counters(url) for name, url in [
                ('fanout', 'http://127.0.0.1:18888/metrics'), ('demo', 'http://127.0.0.1:18889/metrics')]})
            profile.write_json(profile.LOCAL / 'memory.json', samples)
            profile.write_json(profile.LOCAL / 'counters.json', counter_samples)
            remaining = max(0, int(end - time.time()))
            print(f'Settled-window deadline in {remaining}s; stack MiB: ' + str({k: round(v/1024**2, 1) for k,v in samples[-1]['stack_bytes'].items()}), flush=True)
            if remaining == 0:
                break
            if not args.wait:
                raise RuntimeError('Not enough traffic history; run again with --wait')
            time.sleep(min(30, remaining))
        report['signals'] = check_signals()
        report['agent_task_spans'] = int(sql('copy', "SELECT countIf(SpanName='user_ask_agent') AS n FROM otel.traces_dedup")[0]['n'])
        assert report['agent_task_spans'] == 0, 'Disabled agent task emitted spans'
        report['dedup'] = dedup(canary)
        report['leaks'] = leaks()
        report['archive_cleanup'] = archive_cleanup()
        report['parity'] = parity(start, args.windows)
        time.sleep(30)
        settled = parity(start, args.windows)
        report['parity_stable_after_30s'] = settled == report['parity']
        assert report['parity_stable_after_30s'], 'Window counts changed after settlement; allow a longer settle interval'
        samples.append(profile.stats())
        profile.write_json(profile.LOCAL / 'memory.json', samples)
        report['error_parity_exercised'] = any(w['copy_errors'] > 0 for w in report['parity'])
        assert report['error_parity_exercised'], 'No ERROR spans reached the parity windows after invalid-product probes'
        check_mcp(start, start + args.windows * 300, report)
        report['memory_peak_bytes'] = {stack: max(s['stack_bytes'].get(stack, 0) for s in samples) for stack in profile.PROJECTS}
        report['combined_memory_peak_bytes'] = max(sum(s['stack_bytes'].values()) for s in samples)
        report['counter_samples'] = counter_samples
        # Refusal, enqueue overflow, or canonical exporter failures invalidate a run.
        bad = {name: value for sample in counter_samples for signal in sample.values() for name, value in signal.items()
               if value and ('receiver_refused_' in name or 'enqueue_failed_' in name or
                             ('send_failed_' in name and ('canonical' in name or 'archive' in name)))}
        report['invalidating_counters'] = bad
        report['containers_after'] = container_states()
        bad_states = {n: s for n,s in report['containers_after'].items()
                      if s['oom_killed'] or s['restarts'] or
                      (s['status'] != 'running' and not (s['status'] == 'exited' and s['exit_code'] == 0 and
                                                       ('migrator' in n or 'user-scripts' in n)))}
        report['invalid_container_states'] = bad_states
        report['replaced_containers'] = [n for n,s in report['containers_before'].items()
                                         if report['containers_after'].get(n, {}).get('started_at') != s['started_at']]
        report['passed'] = not bad and not bad_states and not report['replaced_containers'] and all(not r['span_delta'] and not r['error_delta'] for w in report['parity'] for r in w['services'])
        profile.write_json(profile.ROOT / 'local/last-run.json', report)
        for window in report['parity']:
            print(f"Window [{window['start']},{window['end']}): spans {window['copy_spans']} / {window['signoz_spans']}, errors {window['copy_errors']} / {window['signoz_errors']}", flush=True)
        assert report['passed'], 'Parity or collector loss check failed; see environment/local/last-run.json'
        print('PASS: all three signals, seven dedup views, cleanup, exact span/error parity, and MCP demo data.', flush=True)
    except BaseException as error:
        report['passed'] = False
        report['failure'] = str(error)
        profile.write_json(profile.ROOT / 'local/last-run.json', report)
        raise
    finally:
        if args.down:
            profile.down()


if __name__ == '__main__':
    main()
