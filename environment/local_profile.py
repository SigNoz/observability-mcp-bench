#!/usr/bin/env python3
"""Disposable laptop pipeline. Stdlib only; every mutable artifact stays in environment/."""
import argparse
import hashlib
import io
import json
import os
import platform
import re
import secrets
import signal
import subprocess
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / '.local'
DEFAULT_PINS = ROOT / 'local/pins.json'
# `prepare --pins` records the set it prepared here, so later commands check against the same one.
PREPARED_PINS = LOCAL / 'pins.json'
PINS = json.loads((PREPARED_PINS if PREPARED_PINS.exists() else DEFAULT_PINS).read_text())
ENV = ROOT / '.env.local'
ADMIN_EMAIL = 'admin@astronomy-shop.example'
DEFAULT_PROJECTS = {'copy': 'bench-copy', 'signoz': 'bench-signoz', 'demo': 'bench-demo'}


def projects(pins):
    """The three stacks' Compose projects. A pin set may name its own (`projects` in its
    pins.json, the SigNoz one equal to its casting's `metadata.name`), so a run starts from volumes
    of its own and leaves another run's stopped stack as it is. Without that key they are the
    defaults the profile has always used."""
    return {**DEFAULT_PROJECTS, **pins.get('projects', {})}


PROJECTS = projects(PINS)
SIGNOZ = 'http://127.0.0.1:18080'
MCP = 'http://127.0.0.1:18000/mcp'
MEMORY_MIB = {
    'ad': 320, 'cart': 192, 'checkout': 64, 'currency': 32, 'email': 128,
    'frontend': 320, 'frontend-proxy': 96, 'image-provider': 128,
    'load-generator': 384, 'payment': 160, 'product-catalog': 64, 'quote': 64,
    'recommendation': 320, 'shipping': 48, 'flagd': 96, 'astronomy-db': 160,
    'valkey-cart': 32, 'otel-collector': 384, 'accounting': 192,
    'fraud-detection': 320, 'kafka': 704,
}


def memory_budget():
    """Bytes the containers' memory caps may add up to: Docker's VM memory less 512 MiB for the
    VM itself."""
    return int(run(['docker', 'info', '--format', '{{.MemTotal}}']).strip()) - 512 * 1024**2


def run(args, *, cwd=ROOT, env=None, timeout=600):
    process = subprocess.Popen([str(a) for a in args], cwd=cwd, env=env,
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        raise
    if process.returncode:
        error = '\n'.join(line for line in stderr.splitlines()
                          if ' Downloading ' not in line and ' Extracting ' not in line)[-3000:]
        for value in read_env().values():
            if value:
                error = error.replace(value, '[REDACTED]')
        print(error, flush=True)
        raise RuntimeError(f'{Path(str(args[0])).name} {args[1]} failed (exit {process.returncode}); inspect locally')
    return stdout


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def read_env():
    return dict(line.split('=', 1) for line in ENV.read_text().splitlines()
                if line and not line.startswith('#')) if ENV.exists() else {}


def save_env(values):
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(''.join(f'{key}={value}\n' for key, value in values.items()))


def network(stack='copy'):
    """A stack's default network. The copy's is the pipeline SigNoz's ingester and the demo join."""
    return f'{PROJECTS[stack]}_default'


def signoz_service():
    """SigNoz's own service, which Foundry names after the casting."""
    return f'{PROJECTS["signoz"]}-signoz-0'


def rendered_problems(stack):
    """How the stack's rendered file disagrees with the pin set's projects; empty when it agrees.
    A file rendered for another pin set (a hand re-prepare, one that failed part-way, a `.local`
    from another checkout) names other volumes: Compose run with this project on it would write
    to, or `down -v` remove, another run's."""
    path = LOCAL / f'{stack}.json'
    if not path.exists():
        return []
    config, project = json.loads(path.read_text()), PROJECTS[stack]
    problems = [] if config.get('name') == project else [f'{path.name} is rendered for {config.get("name")}']
    networks = config.get('networks', {})
    if stack == 'copy':
        problems += [f'{path.name} names volume {v.get("name")}' for k, v in config.get('volumes', {}).items()
                     if v.get('name') != f'{project}_{k}']
        if networks.get('default', {}).get('name') != network():
            problems.append(f'{path.name} names network {networks.get("default", {}).get("name")}')
    else:
        # SigNoz's volumes and networks carry its casting's name; both stacks join the copy's network.
        own = [v.get('name', '') for v in config.get('volumes', {}).values()] if stack == 'signoz' else []
        own += [v.get('name', '') for k, v in networks.items() if k != 'pipeline']
        problems += [f'{path.name} names {name}' for name in own if not name.startswith(project + ('-' if stack == 'signoz' else '_'))]
        if networks.get('pipeline', {}).get('name') != network():
            problems.append(f'{path.name} joins {networks.get("pipeline", {}).get("name")}, not {network()}')
    return problems


def check_rendered(*stacks):
    problems = [p for stack in stacks or PROJECTS for p in rendered_problems(stack)]
    if problems:
        raise RuntimeError(f'The prepared files disagree with the pin set\'s projects {PROJECTS}: '
                           f'{"; ".join(problems)}. Nothing was run; prepare again.')


def compose(stack, *args):
    check_rendered(stack)
    return ['docker', 'compose', '--env-file', ENV, '-p', PROJECTS[stack],
            '-f', LOCAL / f'{stack}.json', *args]


def ids(kind):
    args = ['docker', kind, 'ls', '-q'] if kind != 'container' else ['docker', 'ps', '-aq']
    return sorted(run(args).split())


def snapshot():
    return {kind: ids(kind) for kind in ['container', 'volume', 'network']}


def download(url):
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def prepare_mcp(mcp_repo, source, ref):
    binary = LOCAL / 'signoz-mcp-server'
    if source == 'release':
        if ref:
            raise ValueError('--mcp-ref requires --mcp-source source')
        release = LOCAL / 'releases' / PINS['mcp_version']
        release.mkdir(parents=True, exist_ok=True)
        asset = 'signoz-mcp-server_linux_arm64.tar.gz'
        checksums = f'signoz-mcp-server_{PINS["mcp_version"].lstrip("v")}_checksums.txt'
        run(['gh', 'release', 'download', '-R', 'SigNoz/signoz-mcp-server', PINS['mcp_version'],
             '--pattern', asset, '--pattern', checksums, '--dir', release, '--skip-existing'])
        assert hashlib.sha256((release / checksums).read_bytes()).hexdigest() == PINS['mcp_checksums_sha256'], 'MCP checksum manifest changed'
        published = dict((name, digest) for digest, name in
                         (line.split() for line in (release / checksums).read_text().splitlines()))
        digest = hashlib.sha256((release / asset).read_bytes()).hexdigest()
        assert digest == published[asset] == PINS['mcp_linux_arm64_sha256'], 'MCP release archive checksum mismatch'
        with tarfile.open(release / asset) as archive:
            binary.write_bytes(archive.extractfile('signoz-mcp-server_linux_arm64/bin/signoz-mcp-server').read())
        assert hashlib.sha256(binary.read_bytes()).hexdigest() == PINS['mcp_linux_arm64_binary_sha256'], 'MCP release binary checksum mismatch'
        provenance = {'source': 'release', 'version': PINS['mcp_version'], 'commit': PINS['mcp_sha'],
                      'asset': asset, 'archive_sha256': digest}
        print(f'Installed verified MCP {PINS["mcp_version"]} official Linux/arm64 release.', flush=True)
    else:
        commit = run(['git', 'rev-parse', '--verify', (ref or PINS['mcp_sha']) + '^{commit}'], cwd=mcp_repo).strip()
        mcp_src = LOCAL / ('mcp-src-' + commit)
        if not mcp_src.exists():
            mcp_src.mkdir()
            archive = subprocess.run(['git', 'archive', commit], cwd=mcp_repo, check=True, capture_output=True).stdout
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(mcp_src, filter='data')
        build_env = dict(os.environ, CGO_ENABLED='0', GOOS='linux', GOARCH='arm64', GOTOOLCHAIN='local')
        print(f'Building MCP source {commit} with native Go (linux/arm64)...', flush=True)
        run(['go', 'build', '-p', '2', '-trimpath', '-ldflags',
             '-s -w -X github.com/SigNoz/signoz-mcp-server/pkg/version.Version=' + commit,
             '-o', binary, './cmd/server'], cwd=mcp_src, env=build_env)
        provenance = {'source': 'source', 'commit': commit}
    binary.chmod(0o755)
    provenance['binary_sha256'] = hashlib.sha256(binary.read_bytes()).hexdigest()
    write_json(LOCAL / 'mcp-build.json', provenance)


def prepare(mcp_repo, mcp_source=None, mcp_ref=None, demo_fork=False, pins=DEFAULT_PINS):
    global PINS
    LOCAL.mkdir(exist_ok=True)
    new_pins = json.loads(Path(pins).read_text())
    if any(run(['docker', 'ps', '-q', '--filter', f'label=com.docker.compose.project={p}']).strip()
           for p in {*PROJECTS.values(), *projects(new_pins).values()}):
        raise RuntimeError('A profile stack is already running; use status/check/down before preparing again')
    PINS = new_pins
    PROJECTS.update(projects(PINS))
    env = read_env()
    env.setdefault('BENCH_ROOT_PASSWORD', secrets.token_urlsafe(30) + 'aZ9')
    save_env(env)
    demo = LOCAL / 'demo'
    if not demo.exists():
        data = download(f'https://codeload.github.com/open-telemetry/opentelemetry-demo/tar.gz/{PINS["demo_sha"]}')
        assert hashlib.sha256(data).hexdigest() == PINS['demo_archive_sha256']
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(LOCAL, filter='data')
        (LOCAL / f'opentelemetry-demo-{PINS["demo_sha"]}').rename(demo)
    foundry = LOCAL / f'foundryctl-{PINS["foundry_version"]}'
    if not foundry.exists():
        assert platform.system() == 'Darwin' and platform.machine() == 'arm64', 'This verified profile targets Apple Silicon'
        data = download(f'https://github.com/SigNoz/foundry/releases/download/{PINS["foundry_version"]}/foundry_darwin_arm64.tar.gz')
        assert hashlib.sha256(data).hexdigest() == PINS['foundry_darwin_arm64_sha256']
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            member = next(m for m in archive.getmembers() if Path(m.name).name == 'foundryctl')
            foundry.write_bytes(archive.extractfile(member).read())
        foundry.chmod(0o755)
    # Foundry before v0.3 has no update notifier to turn off.
    quiet = ['--no-ledger', *(['--no-updater'] if '--no-updater' in run([foundry, '--help']) else [])]
    assert f'Version:  {PINS["foundry_version"]}' in run([foundry, 'version', *quiet]), 'Cached Foundry version differs from pins'
    run([foundry, 'forge', *quiet, '-f', ROOT / PINS.get('casting', 'local/casting.yaml'), '-p', LOCAL / 'pours'])
    signoz_file = LOCAL / 'pours/deployment/compose.yaml'
    signoz = json.loads(run(['docker', 'compose', '-f', signoz_file, 'config', '--no-interpolate', '--format', 'json']))
    if signoz.get('name') != PROJECTS['signoz']:
        raise RuntimeError(f'The casting is named {signoz.get("name")}, but the pins name the SigNoz project '
                           f'{PROJECTS["signoz"]}; they must agree')
    for name, service in signoz['services'].items():
        if isinstance(service.get('environment'), list):
            service['environment'] = dict(item.split('=', 1) for item in service['environment'])
        if isinstance(service.get('networks'), list):
            service['networks'] = dict.fromkeys(service['networks'])
        limit = 768
        # A run of several hours outgrows 2.5 GiB and a 256 MiB keeper: inserts time out, the
        # keeper's session expires, and SigNoz drops and duplicates data.
        if 'telemetrystore-clickhouse-0-0' in name:
            limit = 4608
            # ClickHouse reads overrides from the directory named after its main config file,
            # which Foundry calls config.yaml before v0.3 and config-0-0.yaml since.
            overrides = PurePosixPath(service['environment']['CLICKHOUSE_CONFIG']).with_suffix('.d')
            service['volumes'].append({'type': 'bind', 'source': str(ROOT / 'local/signoz-memory.xml'),
                                      'target': str(overrides / 'bench-memory.xml'), 'read_only': True})
        elif 'keeper' in name:
            limit = 1024
        elif 'migrator' in name:
            limit = 512
        elif 'user-scripts' in name:
            limit = 128
        service['mem_limit'] = f'{limit}m'
        service['memswap_limit'] = f'{limit}m'
        service['cpus'] = 2
        service['stop_grace_period'] = '40s'
        service['logging'] = {'driver': 'json-file', 'options': {'max-size': '5m', 'max-file': '2'}}
        if name.endswith('signoz-0'):
            service['image'] = PINS['signoz_image']
            service['ports'] = ['127.0.0.1:18080:8080']
            service['environment']['GOMEMLIMIT'] = '600MiB'
            service['networks']['pipeline'] = None
        if name == 'ingester' or 'migrator' in name:
            service['image'] = PINS['signoz_collector_image']
        if name == 'ingester':
            service['command'][-1] = service['command'][-1].replace(
                '/signoz-otel-collector --config=', 'exec /signoz-otel-collector --config=')
            service['environment']['GOMEMLIMIT'] = '600MiB'
            service['ports'] = []
            service['networks']['pipeline'] = {'aliases': ['signoz-ingester']}
            service['healthcheck'] = {'test': ['CMD', 'bash', '-ec', 'exec 3<>/dev/tcp/127.0.0.1/13133; printf "GET / HTTP/1.0\\r\\nHost: localhost\\r\\n\\r\\n" >&3; head -n 1 <&3 | grep -q 200'],
                                      'interval': '5s', 'timeout': '3s', 'retries': 60}
    signoz['networks']['pipeline'] = {'external': True, 'name': network()}
    write_json(LOCAL / 'signoz.json', signoz)
    copy = json.loads(run(['docker', 'compose', '-f', ROOT / 'compose.yaml', 'config', '--format', 'json']))
    copy['name'] = PROJECTS['copy']
    copy['networks']['default']['name'] = network()
    for name, volume in copy.get('volumes', {}).items():
        volume['name'] = f'{PROJECTS["copy"]}_{name}'
    ch = copy['services']['clickhouse']
    ch['mem_limit'] = '2048m'
    ch['volumes'].append({'type': 'bind', 'source': str(ROOT / 'local/copy-memory.xml'),
                          'target': '/etc/clickhouse-server/config.d/zz-bench-memory.xml', 'read_only': True})
    collector = copy['services']['collector']
    collector['command'].append('--config=/etc/otelcol/vendors/signoz.yaml')
    collector['environment'].update(SIGNOZ_OTLP_ENDPOINT='signoz-ingester:4317', SIGNOZ_OTLP_INSECURE='true')
    copy['services']['mcp'] = {
        'image': 'busybox:1.37.0', 'command': ['/opt/signoz-mcp-server'],
        'volumes': [{'type': 'bind', 'source': str(LOCAL / 'signoz-mcp-server'), 'target': '/opt/signoz-mcp-server', 'read_only': True}],
        'mem_limit': '512m', 'cpus': 1, 'stop_grace_period': '30s',
        'ports': ['127.0.0.1:18000:8000'],
        'environment': {'TRANSPORT_MODE': 'http', 'MCP_SERVER_PORT': '8000',
                        'SIGNOZ_URL': f'http://{signoz_service()}:8080',
                        'SIGNOZ_API_KEY': '${SIGNOZ_API_KEY}', 'OAUTH_ENABLED': 'false',
                        'SIGNOZ_DOCS_REFRESH_INTERVAL': '0', 'SIGNOZ_DOCS_FULL_REFRESH_INTERVAL': '0',
                        'GOMEMLIMIT': '400MiB', 'LOG_LEVEL': 'warn'},
        'networks': {'default': None},
        'healthcheck': {'test': ['CMD', 'wget', '-qO-', 'http://127.0.0.1:8000/healthz'],
                        'interval': '5s', 'timeout': '3s', 'retries': 30},
    }
    for service in copy['services'].values():
        service['memswap_limit'] = service['mem_limit']
    write_json(LOCAL / 'copy.json', copy)
    demo_env = dict(os.environ, DEMO_VERSION='3.1.0', IMAGE_VERSION='3.1.0',
                    COLLECTOR_CONTRIB_IMAGE='otel/opentelemetry-collector-contrib:0.163.2',
                    ENVOY_PORT='8080')
    config = json.loads(run(['docker', 'compose', '--env-file', demo / '.env', '-f', demo / 'compose.yaml',
                             '-f', demo / 'compose.full.yaml', 'config', '--format', 'json'], env=demo_env))
    for removed in ['flagd-ui', 'telemetry-docs']:
        del config['services'][removed]
    for name, service in config['services'].items():
        assert name in MEMORY_MIB, name
        service.pop('container_name', None)
        service.pop('build', None)
        service['ports'] = []
        service['restart'] = 'no'
        service['stop_grace_period'] = '30s'
        service['mem_limit'] = f'{MEMORY_MIB[name]}m'
        service['memswap_limit'] = service['mem_limit']
        service['deploy'] = {'resources': {'limits': {'memory': service['mem_limit']}}}
        for removed in ['flagd-ui', 'telemetry-docs']:
            service.get('depends_on', {}).pop(removed, None)
        service.setdefault('environment', {})['OTEL_METRIC_EXPORT_INTERVAL'] = '10000'
        if name in ['checkout', 'product-catalog']:
            service['environment']['GOMEMLIMIT'] = '48MiB'
        if service['image'].startswith('ghcr.io/open-telemetry/demo:'):
            assert service['image'] == f'ghcr.io/open-telemetry/demo:3.1.0-{name}'
    if demo_fork:
        # Images from demo_fork.py: the pinned demo with environment/demo-fork/*.patch applied.
        fork = json.loads((LOCAL / 'demo-fork.json').read_text())
        import demo_fork  # imports this module, so only once it's loaded
        if fork['version'] != demo_fork.version():
            raise RuntimeError(f'The demo fork was built as {fork["version"]}, not {demo_fork.version()}; '
                               'rebuild it with python3 environment/demo_fork.py build')
        for name, image in fork['images'].items():
            config['services'][name]['image'] = image
        config['x-demo-fork'] = fork['version']
        print(f'Demo fork {fork["version"]} for: {", ".join(fork["images"])}', flush=True)
    config['name'] = PROJECTS['demo']
    config['networks'] = {'default': {'name': network('demo')},
                           'pipeline': {'external': True, 'name': network()}}
    config['services']['frontend-proxy']['ports'] = ['127.0.0.1:18081:8080']
    load = config['services']['load-generator']
    load['environment'].update(LOCUST_BROWSER_TRAFFIC_ENABLED='false', LOCUST_BROWSER_USER_WEIGHT='0',
                               LOCUST_USERS='5', LOCUST_HEADLESS='false', LOCUST_AUTOSTART='true',
                               LOCUST_LOCUSTFILE='/usr/src/app/without-agent.py')
    load.setdefault('volumes', []).append({'type': 'bind', 'source': str(ROOT / 'helm/without-agent.py'),
                                          'target': '/usr/src/app/without-agent.py', 'read_only': True})
    # The wrapper is also selected explicitly; the image's ENTRYPOINT owns its Locust options.
    load['command'] = ['--locustfile=/usr/src/app/without-agent.py']
    dc = config['services']['otel-collector']
    dc['command'] = ['--config=/etc/otelcol/bench.yaml']
    dc['volumes'] = [{'type': 'bind', 'source': str(ROOT / 'local/demo-collector.yaml'),
                      'target': '/etc/otelcol/bench.yaml', 'read_only': True}]
    dc['environment']['GOMEMLIMIT'] = '280MiB'
    dc['networks'] = {'default': None, 'pipeline': None}
    dc['ports'] = ['127.0.0.1:18889:8888', '127.0.0.1:13134:13133']
    write_json(LOCAL / 'demo.json', config)
    prepare_mcp(mcp_repo, mcp_source or ('release' if 'mcp_version' in PINS else 'source'), mcp_ref)
    write_json(PREPARED_PINS, PINS)
    limits = {stack: sum(memory_bytes(s['mem_limit']) for s in c['services'].values())
              for stack, c in [('copy', copy), ('signoz', signoz), ('demo', config)]}
    budget = memory_budget()
    assert sum(limits.values()) <= budget, (limits, budget)
    print('Container caps in MiB:', {k: v // 1024**2 for k, v in limits.items()},
          f'of {budget // 1024**2}', flush=True)


def memory_bytes(value):
    if isinstance(value, int):
        return value
    units = {'m': 1024**2, 'g': 1024**3, 'MiB': 1024**2, 'GiB': 1024**3,
             'KiB': 1024, 'B': 1, 'kB': 1000, 'MB': 1000**2, 'GB': 1000**3}
    for suffix in sorted(units, key=len, reverse=True):
        if value.strip().endswith(suffix):
            return int(float(value.strip()[:-len(suffix)]) * units[suffix])
    return int(value)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


def http(method, path, payload=None, *, bearer=None, api_key=None):
    headers = {'Content-Type': 'application/json'}
    if bearer:
        headers['Authorization'] = 'Bearer ' + bearer
    if api_key:
        headers['SIGNOZ-API-KEY'] = api_key
    request = urllib.request.Request(SIGNOZ + path, data=json.dumps(payload).encode() if payload is not None else None,
                                     headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
        return json.loads(body) if body else None


def wait_http(url, timeout=300):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise TimeoutError(f'Health deadline exceeded: {url}')


def personal_access_token(bearer):
    """A new ADMIN personal access token that never expires, for releases whose keys are tokens of a
    user rather than of a service account (v0.117.0). A token's value is shown only at creation, so a
    restored SigNoz that already has one gets another under a dated name."""
    for name in ('mcp-server', time.strftime('mcp-server-%Y%m%d-%H%M%S', time.gmtime())):
        try:
            return http('POST', '/api/v1/pats', {'name': name, 'role': 'ADMIN', 'expiresInDays': 0}, bearer=bearer)['data']['token']
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
    raise RuntimeError('Could not create a personal access token for the MCP server')


def no_service_account_table(error):
    """Whether SigNoz answered as v0.117.0 does, which routes service accounts but has no table for
    them: 500 with "no such table: service_account". Any other failure is not that release's."""
    detail = error.read().decode(errors='replace')
    return error.code == 500 and re.search(r'no such table: service_account\b', detail) is not None


def provision_key():
    env = read_env()
    context = http('GET', '/api/v2/sessions/context?' + urllib.parse.urlencode({'email': ADMIN_EMAIL, 'ref': SIGNOZ}))
    org = context['data']['orgs'][0]['id']
    token = http('POST', '/api/v2/sessions/email_password',
                 {'email': ADMIN_EMAIL, 'password': env['BENCH_ROOT_PASSWORD'], 'orgId': org})['data']['accessToken']
    try:
        accounts = http('GET', '/api/v1/service_accounts', bearer=token)['data']
    except urllib.error.HTTPError as error:
        # v0.117.0 routes service accounts but has no table for them (500, "no such table:
        # service_account"): its keys are personal access tokens of the admin user, role ADMIN.
        # Any other failure, a passing 500 included, stops the bring-up as before.
        if not no_service_account_table(error):
            raise
        print('GET /api/v1/service_accounts: 500, no service_account table; creating an ADMIN personal access token instead', flush=True)
        env['SIGNOZ_API_KEY'] = personal_access_token(token)
        save_env(env)
        print('Provisioned local API key into gitignored .env.local (0600).', flush=True)
        return
    account = next((a for a in accounts if a['name'] == 'mcp-server'), None)
    if account is None:
        account = http('POST', '/api/v1/service_accounts', {'name': 'mcp-server'}, bearer=token)['data']
    granted = lambda: {r['name'] for r in http('GET', f'/api/v1/service_accounts/{account["id"]}/roles', bearer=token)['data'] or []}
    if 'signoz-admin' not in granted():
        role = next(r for r in http('GET', '/api/v1/roles', bearer=token)['data'] if r['name'] == 'signoz-admin')
        # Older releases attach roles under the account, and answer the newer
        # route with the web app (200, HTML); the account's role list says which one took.
        for path, body in (('/api/v1/service_account_roles', {'serviceAccountId': account['id'], 'roleId': role['id']}),
                           (f'/api/v1/service_accounts/{account["id"]}/roles', {'id': role['id']})):
            try:
                http('POST', path, body, bearer=token)
            except (urllib.error.HTTPError, json.JSONDecodeError) as error:
                print(f'POST {path}: {type(error).__name__}; trying the next route', flush=True)
            if 'signoz-admin' in granted():
                break
        else:
            raise RuntimeError('Could not give the MCP service account the signoz-admin role')
    keys = f'/api/v1/service_accounts/{account["id"]}/keys'
    try:
        key = http('POST', keys, {'name': 'mcp-server', 'expiresAt': 0}, bearer=token)['data']
    except urllib.error.HTTPError as error:
        # A restored SigNoz keeps the key an earlier bring-up made, whose value .env.local no longer holds.
        if error.code != 409:
            raise
        # Key names allow only lowercase letters, digits and hyphens.
        name = time.strftime('mcp-server-%Y%m%d-%H%M%S', time.gmtime())
        key = http('POST', keys, {'name': name, 'expiresAt': 0}, bearer=token)['data']
    env['SIGNOZ_API_KEY'] = key['key']
    save_env(env)
    print('Provisioned local service-account key into gitignored .env.local (0600).', flush=True)


def up(include_demo=True):
    """Start the copy, SigNoz and the MCP server, then the demo unless another one (such as
    k8s_profile.py's) sends the telemetry."""
    if not (LOCAL / 'copy.json').exists():
        raise RuntimeError('Run prepare first')
    check_rendered()
    if (LOCAL / 'state.json').exists():
        print('Existing profile state found; health-checking/reusing its resources.', flush=True)
    else:
        if any(values for resources in inventory().values() for values in resources.values()):
            raise RuntimeError('Profile-named resources exist without an ownership ledger; inspect them before reusing')
        write_json(LOCAL / 'state.json', {'baseline': snapshot(), 'started_at': time.time(), 'projects': PROJECTS})
    try:
        print('Starting canonical ClickHouse and its pipeline network...', flush=True)
        run(compose('copy', 'up', '-d', '--wait', '--wait-timeout', '120', 'clickhouse'))
        print('Starting official SigNoz deployment and migrations...', flush=True)
        # The generated deployment has no startup dependencies for the migration job.
        names = json.loads((LOCAL / 'signoz.json').read_text())['services']
        store = next(n for n in names if n.endswith('clickhouse-0-0'))
        run(compose('signoz', 'up', '-d', '--wait', '--wait-timeout', '240', store), timeout=900)
        migrator = next(n for n in names if n.endswith('migrator'))
        run(compose('signoz', 'up', '-d', migrator))
        mid = run(compose('signoz', 'ps', '-aq', migrator)).strip()
        exit_code = run(['docker', 'wait', mid], timeout=600).strip()
        assert exit_code == '0', 'SigNoz schema migration failed'
        run(compose('signoz', 'up', '-d', '--wait', '--wait-timeout', '300', signoz_service(), 'ingester'))
        wait_http(SIGNOZ + '/api/v1/health')
        assert http('GET', '/api/v1/version').get('version', '').lstrip('v') == PINS['signoz_version'].lstrip('v'), 'SigNoz version differs from pins'
        if 'SIGNOZ_API_KEY' not in read_env():
            provision_key()
        run(compose('copy', 'up', '-d', 'collector', 'mcp'))
        wait_http('http://127.0.0.1:13133/')
        wait_http('http://127.0.0.1:18000/healthz')
        if include_demo:
            print('Starting all 21 demo services, including Kafka consumers...', flush=True)
            run(compose('demo', 'up', '-d', '--no-build', '--wait', '--wait-timeout', '300'), timeout=3600)
            wait_http('http://127.0.0.1:13134/')
            wait_http('http://127.0.0.1:18081/')
        state = json.loads((LOCAL / 'state.json').read_text())
        state.setdefault('traffic_started_at', time.time())
        state['resources'] = inventory()
        state['binary_sha256'] = hashlib.sha256((LOCAL / 'signoz-mcp-server').read_bytes()).hexdigest()
        state['mcp_build'] = json.loads((LOCAL / 'mcp-build.json').read_text())
        write_json(LOCAL / 'state.json', state)
        print(f'Healthy: {"shop :18081, " if include_demo else ""}SigNoz :18080, MCP :18000/mcp.', flush=True)
    except BaseException:
        # Stop rather than `down -v`: the copy's volumes hold telemetry that answer keys are
        # computed from. `down` remains the explicit teardown.
        print('Bring-up failed; stopping owned stacks and keeping their volumes.', flush=True)
        for stack in ['demo', 'signoz', 'copy']:
            if (LOCAL / f'{stack}.json').exists():
                try:
                    run(compose(stack, 'stop', '--timeout', '40'), timeout=300)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
        raise


def inventory():
    result = {}
    for stack, project in PROJECTS.items():
        result[stack] = {kind: run(['docker', kind, 'ls', '-q', '--filter', f'label=com.docker.compose.project={project}']).split()
                         for kind in ['volume', 'network']}
        result[stack]['container'] = run(['docker', 'ps', '-aq', '--filter', f'label=com.docker.compose.project={project}']).split()
        if result[stack]['container']:
            mounts = run(['docker', 'inspect', '--format', '{{json .Mounts}}', *result[stack]['container']])
            attached = {mount['Name'] for line in mounts.splitlines() for mount in json.loads(line)
                        if mount['Type'] == 'volume'}
            result[stack]['volume'] = sorted(set(result[stack]['volume']) | attached)
    return result


def stats():
    samples = []
    totals = {}
    for stack, resources in inventory().items():
        if not resources['container']:
            continue
        raw = run(['docker', 'stats', '--no-stream', '--format', '{{json .}}', *resources['container']])
        for line in raw.splitlines():
            item = json.loads(line)
            item['stack'] = stack
            item['memory_bytes'] = memory_bytes(item['MemUsage'].split('/')[0].strip())
            samples.append(item)
            totals[stack] = totals.get(stack, 0) + item['memory_bytes']
    return {'at': time.time(), 'stack_bytes': totals, 'containers': samples}


def down():
    check_rendered()
    created = inventory()
    for stack in ['demo', 'signoz', 'copy']:
        if stack == 'signoz' and (LOCAL / 'copy.json').exists():
            try:
                run(compose('copy', 'stop', '--timeout', '40', 'collector', 'mcp'), timeout=120)
            except RuntimeError:
                pass
        if (LOCAL / f'{stack}.json').exists():
            try:
                run(compose(stack, 'down', '-v', '--remove-orphans', '--timeout', '40'), timeout=600)
            except (RuntimeError, subprocess.TimeoutExpired):
                pass  # The inventory below is the authoritative cleanup check.
    remaining = inventory()
    assert not any(ids for stack in remaining.values() for ids in stack.values()), remaining
    state_file = LOCAL / 'state.json'
    if state_file.exists():
        state = json.loads(state_file.read_text())
        current = snapshot()
        extras = {k: sorted(set(current[k]) - set(state['baseline'][k])) for k in current}
        owned_left = {kind: sorted(set(current[kind]) & {item for resources in created.values()
                                                       for item in resources[kind]}) for kind in current}
        # Foreign concurrent work is reported rather than removed.
        write_json(LOCAL / 'cleanup.json', {'at': time.time(), 'created_resources': created,
                                           'remaining_owned': remaining, 'new_since_baseline': extras,
                                           'baseline_preserved': all(set(state['baseline'][k]) <= set(current[k]) for k in current)})
        assert not any(owned_left.values()), owned_left
        state_file.unlink()
    env = read_env()
    env.pop('SIGNOZ_API_KEY', None)
    save_env(env)
    print('Cleanup complete: no owned containers, volumes, or networks remain.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'up', 'down', 'status', 'stats'])
    parser.add_argument('--mcp-repo', type=Path, default=ROOT.parent.parent / 'signoz-mcp-server')
    parser.add_argument('--mcp-source', choices=['release', 'source'],
                        help='Default: release when the pin set names an MCP release (mcp_version), '
                             'otherwise source, built at the pin set\'s mcp_sha')
    parser.add_argument('--mcp-ref', help='Commit, tag or branch to build with --mcp-source source')
    parser.add_argument('--demo-fork', action='store_true', help='Use images built by demo_fork.py')
    parser.add_argument('--pins', type=Path, default=DEFAULT_PINS,
                        help='Pin set to prepare, such as local/signoz-v0.151.0-20261123/pins.json '
                             '(default: local/pins.json)')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupted)
    if args.command == 'prepare':
        prepare(args.mcp_repo, args.mcp_source, args.mcp_ref, args.demo_fork,
                args.pins if args.pins.exists() else ROOT / args.pins)
    elif args.command == 'up':
        up()
    elif args.command == 'down':
        down()
    elif args.command == 'stats':
        print(json.dumps(stats(), indent=2))
    else:
        print(json.dumps(inventory(), indent=2))


if __name__ == '__main__':
    main()
