#!/usr/bin/env python3
"""Run the benchmark's Kubernetes workload on a local cluster, sending to the local copy.

The demo chart and the cluster collector come from helm/*.values.yaml, rendered offline with
the pinned Helm image and applied with kubectl. Both collectors export to the fan-out
collector in Docker (`host.docker.internal`), which writes our ClickHouse copy. With
`--with-signoz` the local profile's SigNoz and MCP server run too and the fan-out collector
feeds SigNoz, for agent sessions; without it they're left out to keep memory for the cluster.
Stdlib only.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import tarfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import local_profile as profile

ROOT = profile.ROOT
K8S = profile.LOCAL / 'k8s'
CHARTS = K8S / 'charts'
NAMESPACE = 'demo'
CONTEXT = 'docker-desktop'
CORALOGIX_ENDPOINTS = {
    region: f'ingress.{region}.coralogix.com:443'
    for region in ('ap1', 'ap2', 'ap3', 'eu1', 'eu2', 'us1', 'us2', 'us3')
}
HELM = 'alpine/helm:3.19.0'
CHART = '0.42.6'
CHART_SHA256 = 'e36bbd1053b7f367c8abfc156ddf7b6c665aaa33f6c0faebf86b8e06a6695294'
# The fan-out collector's OTLP port as published by the copy stack.
FANOUT = 'host.docker.internal:14317'
COPY = K8S / 'copy.json'
# The copy stack's Compose project. `prepare --project` gives a run its own project, so its
# containers and volumes (`<project>_archive`, `<project>_clickhouse-data`, ...) start empty and
# never touch another stack's; this default is the local profile's default copy. Only
# --with-signoz follows a pin set that names projects of its own (it records the copy's name).
DEFAULT_PROJECT = profile.DEFAULT_PROJECTS['copy']
PROJECT_NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,62}')
# ClickStack OSS (HyperDX 2.46.0) in one container: ClickHouse, the HyperDX app and its MCP server,
# an OTel collector and MongoDB. Its docs ask for at least 4 GB.
CLICKSTACK_IMAGE = ('clickhouse/clickstack-all-in-one@sha256:'
                    '6898de595c113c79b41ce32a53d71e58f24d4105ac3cbae578f190ebf86fdf46')
# Grafana OSS, one container each, pinned by multi-platform digest: Tempo 3.1.1, Loki 3.7.10,
# Mimir 3.2.6, Grafana 13.3.1 and the official MCP server v2.3.0. Their configs are in grafana/.
GRAFANA_IMAGES = {
    'tempo': 'grafana/tempo@sha256:64e2fbd56d9c2b3412a4b430a58ea59e91a670b1e75f920a0c702213ad145044',
    'loki': 'grafana/loki@sha256:b43c257ccfc925d4a50b8717cac61a3b51df8c48d01847936057e5c4075a24a7',
    'mimir': 'grafana/mimir@sha256:32d79dc873a804d4dbf2724afcbb7b141553b5ed9118f9295972c4bb2982d6fd',
    'grafana': 'grafana/grafana@sha256:0615ec4fbd4072004b7d86b46ded63013a74b7d6eb1119273dd89e8fa25c13cf',
    'mcp-grafana': 'grafana/mcp-grafana@sha256:c27248b5919d09d64ea273ca1b128b32902c6796f6e2dfcd11849d4f1363f9ed',
}
GRAFANA = 'http://127.0.0.1:18080'
# Read-only, without the Grafana Cloud apps (Incident, OnCall, Asserts) and the components this
# stack doesn't deploy (Pyroscope, the image renderer).
MCP_GRAFANA_FLAGS = ['--transport', 'streamable-http', '--address', '0.0.0.0:8000', '--disable-write',
                     '--disable-incident', '--disable-oncall', '--disable-asserts', '--disable-pyroscope',
                     '--disable-rendering',
                     # Host validation defaults to the container's own address; add the published port.
                     '--allowed-hosts', '127.0.0.1:18000,localhost:18000,127.0.0.1:8000,localhost:8000']


def kubectl(*args, stdin=None, timeout=600):
    command = ['kubectl', '--context', CONTEXT, *args]
    if stdin is None:
        return profile.run(command, timeout=timeout)
    done = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=timeout)
    if done.returncode:
        raise RuntimeError(f'kubectl {args[0]} failed: {done.stderr[-800:]}')
    return done.stdout


def project():
    """The copy stack's Compose project as `prepare` recorded it."""
    path = K8S / 'profile.json'
    return (json.loads(path.read_text()).get('project') if path.exists() else None) or DEFAULT_PROJECT


def copy_problems():
    """How the rendered copy stack disagrees with the project prepare recorded; empty when it
    agrees. A file naming another project's volumes or network (`bench-copy_archive` under a run's
    own project, say) would have Compose write to them, or `down -v` remove them."""
    if not COPY.exists():
        return []
    config, name = json.loads(COPY.read_text()), project()
    problems = [] if config.get('name') == name else [f'k8s/copy.json is rendered for {config.get("name")}']
    problems += [f'k8s/copy.json names volume {v.get("name")}' for k, v in config.get('volumes', {}).items()
                 if v.get('name') != f'{name}_{k}']
    network = config.get('networks', {}).get('default', {}).get('name')
    if network != f'{name}_default':
        problems.append(f'k8s/copy.json names network {network}')
    return problems


def check_copy():
    problems = copy_problems()
    if problems:
        raise RuntimeError(f'The prepared copy stack disagrees with its project {project()}: '
                           f'{"; ".join(problems)}. Nothing was run; prepare again.')


def check_prepared():
    """Every check `up` and `down` need, before either changes anything (kubectl or docker): the
    copy stack against its project, and with SigNoz the local profile's files and project too."""
    settings = json.loads((K8S / 'profile.json').read_text())
    signoz_project(settings)
    check_copy()
    if settings.get('signoz'):
        profile.check_rendered()
    return settings


def copy(*args, timeout=600):
    check_copy()
    return profile.run(['docker', 'compose', '--env-file', profile.ENV, '-p', project(),
                        '-f', COPY, *args], timeout=timeout)


def chart():
    package = CHARTS / f'opentelemetry-demo-{CHART}.tgz'
    if not package.exists() or hashlib.sha256(package.read_bytes()).hexdigest() != CHART_SHA256:
        CHARTS.mkdir(parents=True, exist_ok=True)
        url = ('https://github.com/open-telemetry/opentelemetry-helm-charts/releases/download/'
               f'opentelemetry-demo-{CHART}/opentelemetry-demo-{CHART}.tgz')
        data = urllib.request.urlopen(url, timeout=120).read()
        if hashlib.sha256(data).hexdigest() != CHART_SHA256:
            raise RuntimeError('Pinned chart digest differs from the official release')
        package.write_bytes(data)
    with tarfile.open(package) as archive:
        archive.extractall(CHARTS, filter='data')


def overrides(fork):
    """Values layered over helm/*.values.yaml for this cluster (JSON is valid YAML)."""
    endpoint = [{'name': 'FANOUT_OTLP_ENDPOINT', 'value': FANOUT}]
    # A kind node's kubelet serves a self-signed certificate without IP SANs, so the scrape by
    # node IP can't verify it. Local cluster only; a real cluster's kubelet CA must verify.
    kubelet = {'receivers': {'kubeletstats': {'insecure_skip_verify': True}}}
    demo = {'opentelemetry-collector': {'extraEnvs': endpoint, 'alternateConfig': kubelet}}
    if fork:
        manifest = json.loads((profile.LOCAL / 'demo-fork.json').read_text())
        demo['components'] = {
            name: {'imageOverride': {'repository': image.rsplit(':', 1)[0], 'tag': image.rsplit(':', 1)[1]}}
            for name, image in manifest['images'].items()}
    return {'demo': demo, 'cluster': {'extraEnvs': endpoint}}


def render(fork, release_values=None):
    """Render both releases; `release_values` adds a scripted release's component values."""
    chart()
    layers = overrides(fork)
    if release_values:
        for name, values in release_values['components'].items():
            layers['demo'].setdefault('components', {}).setdefault(name, {}).update(values)
    for name, path in [('demo', '/k8s/charts/opentelemetry-demo'),
                       ('cluster', '/k8s/charts/opentelemetry-demo/charts/opentelemetry-collector')]:
        profile.write_json(K8S / f'{name}.overrides.json', layers[name])
        release = 'demo' if name == 'demo' else 'cluster-telemetry'
        rendered = profile.run(['docker', 'run', '--rm', '-v', f'{ROOT}/helm:/helm:ro', '-v', f'{K8S}:/k8s:ro', HELM,
                                'template', release, path, '-n', NAMESPACE, '-f', f'/helm/{name}.values.yaml',
                                '-f', f'/k8s/{name}.overrides.json'])
        (K8S / f'{name}.yaml').write_text(rendered)


# A Sentry project's OTLP base: https://o<org>.ingest[.<region>].sentry.io/api/<project>/integration/otlp
SENTRY_OTLP = re.compile(r'^https://o\d+\.ingest(\.[a-z]{2})?\.sentry\.io/api/\d+/integration/otlp$')


def copy_stack(name=DEFAULT_PROJECT):
    """The copy stack as local_profile.py prepares it (ClickHouse and the fan-out collector, with
    its memory caps) under project `name`, for runs without SigNoz on a machine that hasn't
    prepared the local profile, whose memory check budgets for SigNoz and the compose demo too,
    or for a run with its own project."""
    config = json.loads(profile.run(['docker', 'compose', '-f', ROOT / 'compose.yaml', 'config', '--format', 'json']))
    config['name'] = name
    config['networks']['default']['name'] = f'{name}_default'
    for volume_name, volume in config.get('volumes', {}).items():
        volume['name'] = f'{name}_{volume_name}'
    clickhouse = config['services']['clickhouse']
    clickhouse['mem_limit'] = '2048m'
    clickhouse['volumes'].append({'type': 'bind', 'source': str(ROOT / 'local/copy-memory.xml'),
                                  'target': '/etc/clickhouse-server/config.d/zz-bench-memory.xml', 'read_only': True})
    for service in config['services'].values():
        service['memswap_limit'] = service['mem_limit']
    return config


def grafana_services(config, name=DEFAULT_PROJECT):
    """Add Tempo, Loki, Mimir, Grafana and mcp-grafana to the copy stack, and the collector's branch."""
    collector = config['services']['collector']
    collector['command'].append('--config=/etc/otelcol/vendors/grafana.yaml')
    collector.setdefault('environment', {}).update(
        TEMPO_OTLP_ENDPOINT='tempo:4317', TEMPO_OTLP_INSECURE='true',
        LOKI_OTLP_ENDPOINT='http://loki:3100/otlp', MIMIR_OTLP_ENDPOINT='http://mimir:9009/otlp')
    files = ROOT / 'grafana'

    def service(name, memory, cpus, port, mounts, environment=None, **extra):
        limit = f'{memory}m'
        return {'image': GRAFANA_IMAGES[name], 'mem_limit': limit, 'memswap_limit': limit, 'cpus': cpus,
                'restart': 'no', 'stop_grace_period': '30s', 'ports': [f'127.0.0.1:{port}'],
                # Every service here is a Go binary; a soft limit under the cap avoids OOM kills.
                'environment': {'GOMEMLIMIT': f'{memory * 4 // 5}MiB', **(environment or {})},
                'volumes': [{'type': 'volume', 'source': source, 'target': target} if ':' not in source
                            else {'type': 'bind', 'source': str(files / source.split(':')[1]), 'target': target,
                                  'read_only': True}
                            for source, target in mounts],
                'logging': {'driver': 'json-file', 'options': {'max-size': '10m', 'max-file': '3'}},
                **extra}

    # Mounts are (named volume, path) or ('grafana:<file under grafana/>', path), read-only.
    # Tempo, Loki and Mimir images have no shell; only Tempo's binary can probe itself, so `up`
    # also waits on each /ready from the host.
    services = {
        'tempo': service('tempo', 1536, 2, '13200:3200',
                         [('tempo-data', '/var/tempo'), ('grafana:tempo.yaml', '/etc/tempo/tempo.yaml')],
                         command=['-config.file=/etc/tempo/tempo.yaml'],
                         # Span metrics carry the generator's hostname as __metrics_gen_instance;
                         # a fixed one keeps their series across container recreation.
                         hostname='tempo',
                         healthcheck={'test': ['CMD', '/tempo', '-health'],
                                      'interval': '5s', 'timeout': '3s', 'retries': 60}),
        'loki': service('loki', 1024, 1, '13100:3100',
                        [('loki-data', '/loki'), ('grafana:loki.yaml', '/etc/loki/config.yaml')],
                        command=['-config.file=/etc/loki/config.yaml']),
        'mimir': service('mimir', 1536, 2, '19009:9009',
                         [('mimir-data', '/data'), ('grafana:mimir.yaml', '/etc/mimir/mimir.yaml')],
                         command=['-config.file=/etc/mimir/mimir.yaml']),
        'grafana': service('grafana', 1024, 1, '18080:3000',
                           [('grafana-data', '/var/lib/grafana'),
                            ('grafana:provisioning/datasources', '/etc/grafana/provisioning/datasources')], {
                               'GF_SECURITY_ADMIN_USER': 'admin',
                               # Compose fills both secrets in from the gitignored .env.local.
                               'GF_SECURITY_ADMIN_PASSWORD': '${GRAFANA_ADMIN_PASSWORD}',
                               'GF_SERVER_ROOT_URL': 'http://localhost:18080',
                               'GF_USERS_ALLOW_SIGN_UP': 'false',
                               'GF_ANALYTICS_REPORTING_ENABLED': 'false',
                               'GF_ANALYTICS_CHECK_FOR_UPDATES': 'false',
                               'GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES': 'false',
                               'GF_NEWS_NEWS_FEED_ENABLED': 'false',
                               # By default Grafana 13 fetches plugins from grafana.com at start and
                               # updates its bundled Tempo, Loki and Prometheus datasources, which
                               # would undo the image pin. Use the image's own plugins only.
                               'GF_PLUGINS_PREINSTALL_DISABLED': 'true'},
                           healthcheck={'test': ['CMD', 'wget', '-qO-', 'http://127.0.0.1:3000/api/health'],
                                        'interval': '5s', 'timeout': '3s', 'retries': 60}),
        'mcp-grafana': service('mcp-grafana', 256, 1, '18000:8000', [], {
            'GRAFANA_URL': 'http://grafana:3000',
            'GRAFANA_SERVICE_ACCOUNT_TOKEN': '${GRAFANA_SERVICE_ACCOUNT_TOKEN}',
            'GRAFANA_USAGE_STATS': 'disabled'},
            # The image's entrypoint selects SSE; replace it rather than append flags.
            entrypoint=['/app/mcp-grafana'], command=MCP_GRAFANA_FLAGS,
            healthcheck={'test': ['CMD', 'bash', '-ec', 'exec 3<>/dev/tcp/127.0.0.1/8000; printf "GET /healthz '
                                  'HTTP/1.0\\r\\nHost: 127.0.0.1:8000\\r\\n\\r\\n" >&3; head -n 1 <&3 | grep -q 200'],
                         'interval': '5s', 'timeout': '3s', 'retries': 30}),
    }
    config['services'].update(services)
    for volume in ('tempo-data', 'loki-data', 'mimir-data', 'grafana-data'):
        config.setdefault('volumes', {})[volume] = {'name': f'{name}_{volume}'}


def copy_config(local, signoz, name):
    """The copy stack to prepare and its project. SigNoz comes from the local profile, whose pin
    set may name the copy's project, so that name is recorded, the one its containers and volumes
    carry. Another vendor reuses the local profile's copy only under the default project."""
    if signoz:
        return local, local['name']
    if local is not None and name == DEFAULT_PROJECT and local['name'] == DEFAULT_PROJECT:
        return local, name
    return copy_stack(name), name


def prepare(fork, signoz=False, dash0=None, clickstack=False, sentry=None, grafana=False, datadog=None,
            name=DEFAULT_PROJECT, coralogix=False):
    if coralogix and (signoz or dash0 or clickstack or sentry or grafana or datadog or name == DEFAULT_PROJECT):
        raise RuntimeError('Coralogix needs a separate --project with no other vendor')
    if coralogix and coralogix not in CORALOGIX_ENDPOINTS:
        raise RuntimeError('unsupported Coralogix region')
    if signoz and (dash0 or clickstack or sentry or grafana or datadog):
        raise RuntimeError('Run other vendors without SigNoz: SigNoz comes from the local profile')
    if clickstack and grafana:
        raise RuntimeError('Run ClickStack and Grafana separately: both publish port 18080')
    if not PROJECT_NAME.fullmatch(name) or (name != DEFAULT_PROJECT and name in profile.PROJECTS.values()):
        raise RuntimeError(f'{name!r} is not a project name of its own: lowercase letters, digits, - and _, '
                           f'and none of {", ".join(sorted(set(profile.PROJECTS.values()) - {DEFAULT_PROJECT}))}')
    if signoz and name != DEFAULT_PROJECT:
        raise RuntimeError(f'--with-signoz uses the local profile\'s {profile.PROJECTS["copy"]} stack; drop --project')
    K8S.mkdir(parents=True, exist_ok=True)
    local_copy = profile.LOCAL / 'copy.json'
    if signoz and not local_copy.exists():
        raise RuntimeError('Run local_profile.py prepare first; --with-signoz reuses its stacks')
    # The copy stack without SigNoz's branch or the MCP server: nothing reads them here. A project
    # of its own always gets a new copy stack, never the local profile's volumes.
    config, name = copy_config(json.loads(local_copy.read_text()) if local_copy.exists() else None,
                               signoz, name)
    config['services'].pop('mcp', None)
    collector = config['services']['collector']
    collector['command'] = [arg for arg in collector['command'] if 'vendors/' not in arg]
    for key in ('SIGNOZ_OTLP_ENDPOINT', 'SIGNOZ_OTLP_INSECURE'):
        collector.get('environment', {}).pop(key, None)
    if dash0:
        collector['command'].append('--config=/etc/otelcol/vendors/dash0.yaml')
        collector.setdefault('environment', {}).update(
            DASH0_OTLP_ENDPOINT=f"ingress.{dash0['region']}.aws.dash0.com:4317",
            DASH0_DATASET=dash0['dataset'],
            # Compose fills it in from the shell at `up`, so the token is never in a file.
            DASH0_AUTH_TOKEN='${DASH0_AUTH_TOKEN}')
    if coralogix:
        collector['command'].append('--config=/etc/otelcol/vendors/coralogix.yaml')
        collector.setdefault('environment', {}).update(
            CORALOGIX_OTLP_ENDPOINT=CORALOGIX_ENDPOINTS[coralogix],
            CORALOGIX_SEND_KEY='${CORALOGIX_SEND_KEY}')
    if datadog:
        collector['command'].append('--config=/etc/otelcol/vendors/datadog.yaml')
        collector.setdefault('environment', {}).update(
            **{f'DATADOG_{signal.upper()}_ENDPOINT': f"https://otlp.{datadog['site']}/v1/{signal}"
               for signal in ('traces', 'logs', 'metrics')},
            # Compose fills it in from the shell at `up`, so the key is never in a file.
            DATADOG_API_KEY='${DATADOG_API_KEY}')
    if sentry:
        if not SENTRY_OTLP.fullmatch(sentry):
            raise RuntimeError(f'{sentry} is not a Sentry project OTLP base (.../api/<project>/integration/otlp)')
        collector['command'].append('--config=/etc/otelcol/vendors/sentry.yaml')
        collector.setdefault('environment', {}).update(
            SENTRY_TRACES_ENDPOINT=f'{sentry}/v1/traces', SENTRY_LOGS_ENDPOINT=f'{sentry}/v1/logs',
            # `sentry sentry_key=<public key>`; compose fills it in from the shell at `up`.
            SENTRY_AUTH_HEADER='${SENTRY_AUTH_HEADER}')
    if clickstack:
        collector['command'].append('--config=/etc/otelcol/vendors/clickstack.yaml')
        collector.setdefault('environment', {}).update(
            CLICKSTACK_OTLP_ENDPOINT='clickstack:4317', CLICKSTACK_OTLP_INSECURE='true',
            # The key ClickStack generates at first start, from its UI; never in a file.
            CLICKSTACK_INGESTION_API_KEY='${CLICKSTACK_INGESTION_API_KEY}')
        config['services']['clickstack'] = {
            'image': CLICKSTACK_IMAGE, 'mem_limit': '5g', 'cpus': 3, 'restart': 'no',
            'stop_grace_period': '60s',
            # The UI with its MCP endpoint, and the API that manages alerts.
            'ports': ['127.0.0.1:18080:8080', '127.0.0.1:18001:8000'],
            # Alerts need a webhook; allowing only localhost keeps firing alerts from sending anything.
            'environment': {'WEBHOOK_HOSTNAME_ALLOWLIST': 'localhost'},
            'volumes': [{'type': 'volume', 'source': 'clickstack-db', 'target': '/data/db'},
                        {'type': 'volume', 'source': 'clickstack-clickhouse', 'target': '/var/lib/clickhouse'}],
            'networks': {'default': {'aliases': ['clickstack']}},
        }
        for volume in ('clickstack-db', 'clickstack-clickhouse'):
            config.setdefault('volumes', {})[volume] = {'name': f'{name}_{volume}'}
    if grafana:
        grafana_services(config, name)
        env = profile.read_env()
        if 'GRAFANA_ADMIN_PASSWORD' not in env:
            env['GRAFANA_ADMIN_PASSWORD'] = secrets.token_urlsafe(24)
            profile.save_env(env)
    if not profile.ENV.exists():
        # Compose is always given the env file; a checkout that never ran local_profile.py or
        # Grafana has none.
        profile.save_env({})
    profile.write_json(COPY, config)
    profile.write_json(K8S / 'profile.json', {'fork': fork, 'signoz': signoz, 'dash0': dash0,
                                              'clickstack': clickstack, 'sentry': sentry, 'grafana': grafana,
                                              'datadog': datadog, 'coralogix': coralogix, 'project': name})
    render(fork)
    print(f'Rendered the demo and cluster collector for {CONTEXT}{" with the demo fork" if fork else ""}'
          f'{", with SigNoz" if signoz else ""}{", with Grafana" if grafana else ""}'
          f'{", with Datadog" if datadog else ""}; copy stack project {name}.', flush=True)


def secret_manifest():
    password = base64.b64encode(secrets.token_urlsafe(24).encode()).decode()
    return json.dumps({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque',
                       'metadata': {'name': 'astronomy-db', 'namespace': NAMESPACE},
                       'data': {'password': password}})


def rollouts(timeout=900):
    deadline = time.time() + timeout
    for kind in ('deployment', 'daemonset', 'statefulset'):
        names = kubectl('-n', NAMESPACE, 'get', kind, '-o', 'name').split()
        for name in names:
            left = max(30, int(deadline - time.time()))
            kubectl('-n', NAMESPACE, 'rollout', 'status', name, f'--timeout={left}s', timeout=left + 30)


def grafana_api(method, path, payload=None):
    password = profile.read_env()['GRAFANA_ADMIN_PASSWORD']
    auth = base64.b64encode(f'admin:{password}'.encode()).decode()
    request = urllib.request.Request(GRAFANA + path, method=method,
                                     data=json.dumps(payload).encode() if payload is not None else None,
                                     headers={'Content-Type': 'application/json', 'Authorization': 'Basic ' + auth})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def provision_grafana_token():
    """An Editor service account and token for mcp-grafana, saved to the gitignored .env.local."""
    name = 'mcp-grafana'
    found = grafana_api('GET', '/api/serviceaccounts/search?' + urllib.parse.urlencode({'query': name}))
    account = next((a for a in found['serviceAccounts'] if a['name'] == name), None)
    if account is None:
        account = grafana_api('POST', '/api/serviceaccounts', {'name': name, 'role': 'Editor'})
    # Token names are unique per account, and an earlier token can't be read back.
    token = grafana_api('POST', f'/api/serviceaccounts/{account["id"]}/tokens', {'name': f'{name}-{int(time.time())}'})
    env = profile.read_env()
    env['GRAFANA_SERVICE_ACCOUNT_TOKEN'] = token['key']
    profile.save_env(env)
    print('Provisioned the Grafana service-account token into gitignored .env.local (0600).', flush=True)


def grafana_up():
    print('Starting the copy\'s ClickHouse, then Tempo, Loki and Mimir...', flush=True)
    copy('up', '-d', '--wait', '--wait-timeout', '300', 'clickhouse', timeout=900)
    copy('up', '-d', '--wait', '--wait-timeout', '300', 'tempo', 'loki', 'mimir', timeout=900)
    for port in (13200, 13100, 19009):
        profile.wait_http(f'http://127.0.0.1:{port}/ready')
    print('Starting Grafana...', flush=True)
    copy('up', '-d', '--wait', '--wait-timeout', '300', 'grafana', timeout=900)
    profile.wait_http(GRAFANA + '/api/health')
    if 'GRAFANA_SERVICE_ACCOUNT_TOKEN' not in profile.read_env():
        provision_grafana_token()


def signoz_project(settings):
    """With SigNoz the copy is the local profile's: refuse a project recorded for another pin set
    than the one the local profile has prepared, before anything is run."""
    if settings.get('signoz') and settings.get('project') != profile.PROJECTS['copy']:
        raise RuntimeError(f"profile.json records the copy project {settings.get('project')}, but the local "
                           f"profile's pin set names {profile.PROJECTS['copy']}; prepare both again")


def up():
    if not (K8S / 'demo.yaml').exists():
        raise RuntimeError('Run prepare first')
    settings = check_prepared()
    if settings.get('dash0') and not os.environ.get('DASH0_AUTH_TOKEN'):
        raise RuntimeError('Set DASH0_AUTH_TOKEN to a Dash0 ingest token for the collector')
    if settings.get('coralogix') and not os.environ.get('CORALOGIX_SEND_KEY'):
        raise RuntimeError('Set CORALOGIX_SEND_KEY to a SendData key for the collector')
    if region := settings.get('coralogix'):
        env = json.loads(COPY.read_text())['services']['collector']['environment']
        if region not in CORALOGIX_ENDPOINTS or env.get('CORALOGIX_OTLP_ENDPOINT') != CORALOGIX_ENDPOINTS[region]:
            raise RuntimeError('Collector region differs from prepared Coralogix region')
    if settings.get('datadog') and not os.environ.get('DATADOG_API_KEY'):
        raise RuntimeError('Set DATADOG_API_KEY to a Datadog API key for the collector')
    if settings.get('sentry') and not os.environ.get('SENTRY_AUTH_HEADER', '').startswith('sentry sentry_key='):
        raise RuntimeError("Set SENTRY_AUTH_HEADER to 'sentry sentry_key=<the project DSN's public key>'")
    if settings.get('clickstack') and not os.environ.get('CLICKSTACK_INGESTION_API_KEY'):
        raise RuntimeError('Set CLICKSTACK_INGESTION_API_KEY to the key in ClickStack (Team Settings → API Keys); '
                           f'start it alone first with: docker compose -p {project()} -f .local/k8s/copy.json up -d clickstack')
    if settings.get('signoz'):
        profile.up(include_demo=False)
    else:
        if settings.get('grafana'):
            grafana_up()
        print('Starting the copy: ClickHouse and the fan-out collector...', flush=True)
        services = ['clickhouse', *(['clickstack'] if settings.get('clickstack') else []),
                    *(['mcp-grafana'] if settings.get('grafana') else []), 'collector']
        copy('up', '-d', '--wait', '--wait-timeout', '300', *services, timeout=900)
        profile.wait_http('http://127.0.0.1:13133/')
        if settings.get('grafana'):
            profile.wait_http('http://127.0.0.1:18000/healthz')
    print(f'Installing the demo and cluster collector in namespace {NAMESPACE}...', flush=True)
    kubectl('apply', '-f', '-', stdin=kubectl('create', 'namespace', NAMESPACE, '--dry-run=client', '-o', 'json'))
    if not kubectl('-n', NAMESPACE, 'get', 'secret', 'astronomy-db', '--ignore-not-found', '-o', 'name').strip():
        # Passed on stdin, so the password never appears in a process list or file.
        kubectl('apply', '-f', '-', stdin=secret_manifest())
    configmap = kubectl('-n', NAMESPACE, 'create', 'configmap', 'locust-without-agent',
                        f'--from-file=without-agent.py={ROOT / "helm/without-agent.py"}', '--dry-run=client', '-o', 'json')
    kubectl('apply', '-f', '-', stdin=configmap)
    kubectl('-n', NAMESPACE, 'apply', '-f', K8S / 'demo.yaml', '-f', K8S / 'cluster.yaml', timeout=300)
    rollouts()
    # Checkout's Kafka producer (Sarama, acks off) connects at start. Started beside a broker
    # that is still starting, it returns each order's success only when the next order is sent:
    # publishes then take 15 s at the median and most checkouts time out (504) until checkout is
    # restarted. Restart it once Kafka is up.
    kubectl('-n', NAMESPACE, 'rollout', 'restart', 'deployment/checkout')
    kubectl('-n', NAMESPACE, 'rollout', 'status', 'deployment/checkout', '--timeout=300s', timeout=330)
    print('Healthy: demo and collectors running; telemetry flows to the copy.', flush=True)


def down():
    settings = check_prepared()
    for name in ('cluster', 'demo'):
        if (K8S / f'{name}.yaml').exists():
            # Cluster-scoped RBAC from the charts isn't removed with the namespace.
            kubectl('-n', NAMESPACE, 'delete', '-f', K8S / f'{name}.yaml', '--ignore-not-found', '--wait=false', timeout=300)
    kubectl('delete', 'namespace', NAMESPACE, '--ignore-not-found', '--timeout=300s', timeout=360)
    if settings.get('signoz'):
        profile.down()
    elif COPY.exists():
        copy('down', '-v', '--remove-orphans', '--timeout', '40', timeout=600)
    print('Removed the namespace, cluster-scoped objects and the copy stack.', flush=True)


def status():
    print(kubectl('-n', NAMESPACE, 'get', 'pods', '-o', 'wide'))


def render_release(path):
    """Re-render the demo with a scripted release's values, for the actuator to apply."""
    fork = json.loads((K8S / 'profile.json').read_text())['fork']
    render(fork, json.loads(Path(path).read_text()))
    print(K8S / 'demo.yaml')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'up', 'down', 'status', 'render'])
    parser.add_argument('--demo-fork', action='store_true', help='Use images built by demo_fork.py')
    parser.add_argument('--with-signoz', action='store_true', help='Also run SigNoz and the MCP server')
    parser.add_argument('--with-dash0', action='store_true',
                        help='Also send the telemetry to Dash0 (DASH0_AUTH_TOKEN at up)')
    parser.add_argument('--dash0-region', default='eu-west-1', help="Dash0's AWS region")
    parser.add_argument('--dash0-dataset', default='default', help='The Dash0 dataset to write to')
    parser.add_argument('--with-clickstack', action='store_true',
                        help='Also run ClickStack and send it the telemetry (CLICKSTACK_INGESTION_API_KEY at up)')
    parser.add_argument('--with-sentry', metavar='OTLP_BASE',
                        help="Also send traces and logs to this Sentry project's OTLP base, "
                             'https://o<org>.ingest.<region>.sentry.io/api/<project>/integration/otlp '
                             '(SENTRY_AUTH_HEADER at up)')
    parser.add_argument('--with-grafana', action='store_true',
                        help='Also run Grafana, Tempo, Loki, Mimir and mcp-grafana, and send them the telemetry')
    parser.add_argument('--with-coralogix', choices=tuple(CORALOGIX_ENDPOINTS),
                        help='Send cleaned telemetry to this region (CORALOGIX_SEND_KEY at up)')
    parser.add_argument('--with-datadog', action='store_true',
                        help="Also send the telemetry to Datadog's OTLP intake (DATADOG_API_KEY at up)")
    parser.add_argument('--datadog-site', default='datadoghq.com', help="The Datadog org's site",
                        choices=['datadoghq.com', 'us3.datadoghq.com', 'us5.datadoghq.com', 'datadoghq.eu',
                                 'ap1.datadoghq.com', 'ap2.datadoghq.com', 'uk1.datadoghq.com'])
    parser.add_argument('--project', default=DEFAULT_PROJECT,
                        help="prepare: the copy stack's Compose project, which names its containers and "
                             f'volumes; a new name starts from empty volumes (default {DEFAULT_PROJECT})')
    parser.add_argument('values', nargs='?', help='render: release values JSON from the actuator')
    args = parser.parse_args()
    dash0 = {'region': args.dash0_region, 'dataset': args.dash0_dataset} if args.with_dash0 else None
    datadog = {'site': args.datadog_site} if args.with_datadog else None
    commands = {'prepare': lambda: prepare(args.demo_fork, args.with_signoz, dash0, args.with_clickstack,
                                           args.with_sentry, args.with_grafana, datadog, args.project, args.with_coralogix),
                'up': up, 'down': down,
                'status': status,
                'render': lambda: render_release(args.values)}
    commands[args.command]()


if __name__ == '__main__':
    main()
