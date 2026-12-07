"""Fail if Bref has a stable release newer than the tag pinned in
hooks/pre_prompt.py. Run weekly by .github/workflows/bref-release.yml.

Usage: uv run python scripts/check_bref_release.py
"""

import json
import os
import re
import sys
import urllib.request

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PRE_PROMPT = os.path.join("hooks", "pre_prompt.py")
LATEST_RELEASE_URL = "https://api.github.com/repos/brefphp/bref/releases/latest"

_PIN = re.compile(r'populate_layer_choices\(\s*"refs/tags/([^"]+)"\s*\)')


def pinned_tag(pre_prompt_source: str) -> str:
    match = _PIN.search(pre_prompt_source)
    if not match:
        raise ValueError(f"No populate_layer_choices(\"refs/tags/...\") pin in {PRE_PROMPT}")
    return match.group(1)


def parse_version(tag: str) -> tuple:
    return tuple(int(part) for part in tag.lstrip("v").split("."))


def latest_release() -> str:
    """Latest stable (non-prerelease, non-draft) Bref release tag."""
    request = urllib.request.Request(
        LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"}
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())["tag_name"]


def _read_pre_prompt() -> str:
    with open(os.path.join(PROJECT_ROOT, PRE_PROMPT)) as f:
        return f.read()


def main() -> int:
    pinned = pinned_tag(_read_pre_prompt())
    latest = latest_release()
    if parse_version(latest) > parse_version(pinned):
        print(
            f"Bref {latest} is out; the template pins {pinned}.\n"
            f'Update populate_layer_choices("refs/tags/{pinned}") in {PRE_PROMPT} '
            f'to "refs/tags/{latest}" so generated projects use matching layer versions.'
        )
        return 1
    print(f"Bref pin {pinned} is current (latest release: {latest}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
