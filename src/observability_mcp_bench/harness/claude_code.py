"""The pinned Claude Code release, installed where nothing but this benchmark updates it."""

from __future__ import annotations

import base64
import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

VERSION = "2.1.330"
# npm's dist.integrity for each platform package of VERSION, checked before anything runs.
INTEGRITY = {
    "darwin-arm64": (
        "sha512-rgzAjrRJJsIdZXGF9CCFFbURxKuJNobRr+krV3dNmqNJWIws74rLD0CABe4+nXlx/9WwRECTrveprWB96"
        "mubqw=="
    ),
    "linux-arm64": (
        "sha512-V4yanAY5EA5UpwwRPtjSfqDbNqAlUJeVn3NYZw2AgmRHjdpSsLtHAzbxRXfkAnbjwTXzE0uedjQxUY02A"
        "RPcsA=="
    ),
    "linux-x64": (
        "sha512-9Gn+V7DtJ8M1nztP9CeDVl9g3RtrepI7rOFTyPRRnZe8D6zebIHKmC7OvBauucuAP0X0k85SDN/LPVZyj"
        "sGezQ=="
    ),
}
# A shared install (Homebrew, the native installer) updates itself or with the system, which
# silently breaks the pin; this copy changes only when VERSION does.
ROOT = Path.home() / ".local" / "share" / "observability-mcp-bench" / "claude-code"


def pinned_binary(root: Path = ROOT) -> Path:
    return root / VERSION / "claude"


def platform_key() -> str:
    machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    return f"{sys.platform}-{machine}"


def install(root: Path = ROOT) -> Path:
    """Download, verify and install the pinned binary; reuses a verified existing install."""
    binary = pinned_binary(root)
    if binary.is_file():
        return check_version(binary)
    key = platform_key()
    if key not in INTEGRITY:
        raise RuntimeError(f"no pinned Claude Code {VERSION} package for {key}")
    package = f"claude-code-{key}"
    url = f"https://registry.npmjs.org/@anthropic-ai/{package}/-/{package}-{VERSION}.tgz"
    with urllib.request.urlopen(url, timeout=600) as response:
        data = response.read()
    digest = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if digest != INTEGRITY[key]:
        raise RuntimeError(f"{package} {VERSION} failed its integrity check")
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=binary.parent) as work:
        staged = Path(work) / "claude"
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            member = archive.extractfile("package/claude")
            if member is None:
                raise RuntimeError(f"{package} {VERSION} has no package/claude")
            with staged.open("wb") as out:
                shutil.copyfileobj(member, out)
        staged.chmod(0o755)
        check_version(staged)
        staged.replace(binary)
    return binary


def check_version(binary: Path) -> Path:
    output = subprocess.run(
        [str(binary), "--version"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
        env=dict(os.environ, DISABLE_AUTOUPDATER="1"),
    ).stdout
    if output.split()[:1] != [VERSION]:
        raise RuntimeError(f"{binary} reports {output.strip()!r}, not {VERSION}")
    return binary
