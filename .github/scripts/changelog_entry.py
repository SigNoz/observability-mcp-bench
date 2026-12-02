"""Add a release's entry to CHANGELOG.md from the commits since the last release tag.

Run from the repository root before the release's tag exists: `changelog_entry.py 1.1.0`.
Commits are grouped by their conventional-commit type. Stdlib only."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

CHANGELOG = Path("CHANGELOG.md")
STABLE_TAG = re.compile(r"v\d+\.\d+\.\d+")
SUBJECT = re.compile(r"(?P<type>[A-Za-z]+)(\([^)]+\))?(?P<breaking>!)?: (?P<text>.+)")
PULL_REQUEST = re.compile(r"\s*\(#(\d+)\)$")
# Section titles in the order they are written; commits of another type go under "Other".
SECTIONS = {
    "breaking": "Breaking changes",
    "feat": "Added",
    "fix": "Fixed",
    "refactor": "Changed",
    "docs": "Documentation",
    "ci": "CI",
    "other": "Other",
}
OTHER_TYPES = {"chore", "test", "build"}


def git(*args: str) -> list[str]:
    done = subprocess.run(["git", *args], check=True, capture_output=True, text=True)
    return done.stdout.splitlines()


def previous_tag() -> str | None:
    """The newest `vX.Y.Z` tag; tags with a suffix, such as `-rc.1`, are not releases."""
    tags = git("tag", "--list", "v[0-9]*.[0-9]*.[0-9]*", "--sort=-v:refname")
    return next((tag for tag in tags if STABLE_TAG.fullmatch(tag)), None)


def entry_line(subject: str, repository: str) -> tuple[str, str]:
    """A commit subject as its section and its changelog line, linking the squash-merge PR."""
    link = ""
    while found := PULL_REQUEST.search(subject):
        if not link:
            number = found.group(1)
            link = f" ([#{number}]({repository}/pull/{number}))"
        subject = subject[: found.start()]
    parsed = SUBJECT.fullmatch(subject)
    if parsed is None:
        return "other", f"- {subject}{link}"
    kind = parsed["type"].lower()
    if parsed["breaking"]:
        section = "breaking"
    elif kind in SECTIONS:
        section = kind
    elif kind in OTHER_TYPES:
        section = "other"
    else:
        # An unknown type keeps its prefix, so the line still says what it was.
        return "other", f"- {subject}{link}"
    return section, f"- {parsed['text']}{link}"


def entry(version: str, subjects: list[str], repository: str, today: str) -> str:
    lines: dict[str, list[str]] = {section: [] for section in SECTIONS}
    for subject in subjects:
        section, line = entry_line(subject, repository)
        lines[section].append(line)
    text = f"## [{version}] - {today}\n"
    for section, title in SECTIONS.items():
        if lines[section]:
            text += f"\n### {title}\n" + "\n".join(lines[section]) + "\n"
    return text


def insert(changelog: str, new: str, link: str, version: str) -> str:
    """Put the entry above the newest one and its link after the last line."""
    first = re.search(r"(?m)^## \[", changelog)
    if first:
        changelog = changelog[: first.start()] + new + "\n" + changelog[first.start() :]
    else:
        changelog = changelog.rstrip("\n") + "\n\n" + new
    if not re.search(rf"(?m)^\[{re.escape(version)}\]:", changelog):
        changelog = changelog.rstrip("\n")
        # Links form one block at the end; the first one starts it after a blank line.
        last = changelog.rsplit("\n", 1)[-1]
        changelog += ("\n" if re.match(r"\[[^\]]+\]: ", last) else "\n\n") + link + "\n"
    return changelog


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: changelog_entry.py <version without a leading v>", file=sys.stderr)
        return 2
    version = sys.argv[1]
    changelog = CHANGELOG.read_text()
    if re.search(rf"(?m)^## \[{re.escape(version)}\]", changelog):
        print(f"CHANGELOG.md already has an entry for {version}; nothing to do")
        return 0
    repository = "https://github.com/" + os.environ["GITHUB_REPOSITORY"]
    previous = previous_tag()
    # The release's tag does not exist yet, so the range ends at HEAD.
    subjects = git("log", f"{previous}..HEAD" if previous else "HEAD", "--format=%s", "--no-merges")
    link = (
        f"[{version}]: {repository}/compare/{previous}...v{version}"
        if previous
        else f"[{version}]: {repository}/releases/tag/v{version}"
    )
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    new = entry(version, subjects, repository, today)
    CHANGELOG.write_text(insert(changelog, new, link, version))
    print(f"added the {version} entry: {len(subjects)} commits since {previous or 'the first'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
