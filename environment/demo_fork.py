#!/usr/bin/env python3
"""Build the benchmark's demo fork: the pinned demo with demo-fork/*.patch applied. Stdlib only."""
import argparse
import hashlib
import io
import os
import tarfile
import tempfile
from pathlib import Path

import local_profile as profile

ROOT = Path(__file__).resolve().parent
PATCHES = sorted((ROOT / 'demo-fork').glob('*.patch'))
MANIFEST = profile.LOCAL / 'demo-fork.json'
# Agents see image names and tags in rollout events and resource attributes, so neither names the
# benchmark.
IMAGE = 'opentelemetry-demo'


def version():
    """The demo version plus a hash of the patches, so any patch change gets new tags."""
    digest = hashlib.sha256(b''.join(p.read_bytes() for p in PATCHES)).hexdigest()[:8]
    return f'{profile.PINS["demo_version"]}-{digest}'


def services():
    """Compose services whose source the patches touch (src/<service>/...)."""
    return sorted({line.split('/')[2] for patch in PATCHES for line in patch.read_text().splitlines()
                   if line.startswith('+++ b/src/')})


def patched_source(work):
    data = profile.download(
        f'https://codeload.github.com/open-telemetry/opentelemetry-demo/tar.gz/{profile.PINS["demo_sha"]}')
    assert hashlib.sha256(data).hexdigest() == profile.PINS['demo_archive_sha256']
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(work, filter='data')
    source = work / f'opentelemetry-demo-{profile.PINS["demo_sha"]}'
    # The work directory sits inside this repository; stop git from applying against it.
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(work))
    # git writes patched files under the caller's umask; under 077 they're 0600 and owned by
    # root in the image, which a non-root image (payment, uid 65532) can't read.
    previous = os.umask(0o022)
    try:
        for patch in PATCHES:
            profile.run(['git', 'apply', '--check', patch], cwd=source, env=env)
            profile.run(['git', 'apply', patch], cwd=source, env=env)
    finally:
        os.umask(previous)
    return source


def build():
    tag = version()
    with tempfile.TemporaryDirectory(prefix='.demo-fork-', dir=profile.LOCAL) as work:
        source = patched_source(Path(work))
        # The demo's own compose definitions build each image (context, Dockerfile, build args);
        # the Kafka services (accounting, fraud-detection) are only in its full overlay.
        env = dict(os.environ, IMAGE_NAME=IMAGE, DEMO_VERSION=tag, IMAGE_VERSION=tag)
        profile.run(['docker', 'compose', '--env-file', source / '.env', '-f', source / 'compose.yaml',
                     '-f', source / 'compose.full.yaml', 'build', *services()], cwd=source, env=env, timeout=3600)
    images = {name: f'{IMAGE}:{tag}-{name}' for name in services()}
    profile.write_json(MANIFEST, {
        'version': tag,
        'patches': [p.name for p in PATCHES],
        'images': images,
        'image_ids': {name: profile.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', image]).strip()
                      for name, image in images.items()},
    })
    print(f'Built {len(images)} fork images at {tag}: {", ".join(images)}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['build', 'version'])
    args = parser.parse_args()
    if args.command == 'version':
        print(version(), *services())
        return
    profile.LOCAL.mkdir(exist_ok=True)
    build()


if __name__ == '__main__':
    main()
