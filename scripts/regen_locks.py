#!/usr/bin/env python3
"""Check or refresh the protocol release locks and bilingual installation pins."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Also support Python's isolated mode. Avoid caching an old lock block before
# rewriting it, even when two same-sized edits happen in the same second.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_docs as docs

ROOT = Path(__file__).resolve().parents[1]
BEGIN = "# BEGIN GENERATED LOCKS"
END = "# END GENERATED LOCKS"


def compute() -> dict:
    """Require the same source files and structural checks as the validator."""
    texts = {name: docs.read_protocol_file(ROOT / name) for name in docs.DOCUMENTS}
    versions = {docs.extract_version(text) for text in texts.values()}
    if len(versions) != 1 or None in versions:
        raise ValueError("Both templates need the same valid version marker")
    version = versions.pop()
    docs.check_published_version(ROOT, texts, version)

    locks = {}
    for language, (name, text) in enumerate(texts.items()):
        if len(text.encode()) > docs.MAX_BYTES:
            raise ValueError(f"{name} exceeds {docs.MAX_BYTES} bytes")
        doc = docs.Document(text)
        errors = docs.validate_structure(doc, language)
        if errors:
            raise ValueError("\n".join(errors))
        locks[name], _ = docs.contract_digests(doc, language, check=False)
    return {
        "RELEASE_LOCK_VERSION": version,
        "PROTOCOL_CONTENT_DIGESTS": {name: data["content"] for name, data in locks.items()},
        "AUTHORITATIVE_LINE_DIGESTS": {name: data["lines"] for name, data in locks.items()},
        "DIRECTORY_TREE_DIGESTS": {name: data["tree"] for name, data in locks.items()},
    }


def render_validator(source: str, locks: dict) -> str:
    if source.count(BEGIN) != 1 or source.count(END) != 1 or source.index(BEGIN) >= source.index(END):
        raise ValueError("Expected one generated lock block in validate_docs.py")
    body = "\n".join(f"{key} = {json.dumps(value, indent=4)}" for key, value in locks.items())
    return source.partition(BEGIN)[0] + BEGIN + "\n" + body + "\n" + END + source.partition(END)[2]


def render_readme(source: str, name: str, locks: dict) -> str:
    old, new = docs.RELEASE_LOCK_VERSION, locks["RELEASE_LOCK_VERSION"]
    url = "https://raw.githubusercontent.com/yeasy/agentgo/v"
    for previous, updated, expected in (
        (f"{url}{old}/{name}", f"{url}{new}/{name}", 4),
        (f"`v{old}`", f"`v{new}`", 1),
        (f"`AGENTS.md v{old}`", f"`AGENTS.md v{new}`", 1),
        (docs.PROTOCOL_CONTENT_DIGESTS[name], locks["PROTOCOL_CONTENT_DIGESTS"][name], 3),
    ):
        source = source.replace(previous, updated)
        if source.count(updated) != expected:
            raise ValueError(f"Review the README installation pins for {name}: expected {expected} × {updated}")
    return source


def write_changes(changes: dict[Path, str]) -> None:
    # Prepare all files before replacing any. Keep the old lock available
    # until both READMEs are in place, so an interrupted update is retryable.
    pending = {}
    try:
        for path, new in changes.items():
            if not os.access(path, os.W_OK):
                raise PermissionError(f"{path.name} is read-only")
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", mode="w",
                                             encoding="utf-8", delete=False) as out:
                pending[path] = Path(out.name)
                out.write(new)
            shutil.copymode(path, pending[path])
        for path, temporary in pending.items():
            temporary.replace(path)
            print(f"Updated {path.name}")
    finally:
        for temporary in pending.values():
            temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check only (default)")
    mode.add_argument("--write", action="store_true", help="refresh the validator and both READMEs")
    args = parser.parse_args()
    try:
        locks = compute()
        # Prepare and verify every replacement before writing any files.
        changes = {}
        for filename in ("README.md", "README.zh-CN.md", "scripts/validate_docs.py"):
            path = ROOT / filename
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"{filename} must be a regular file")
            source = path.read_text(encoding="utf-8")
            if filename.startswith("scripts/"):
                new = render_validator(source, locks)
            else:
                new = render_readme(source, filename.replace("README", "AGENTS"), locks)
            if source != new:
                changes[path] = new
        if changes and not args.write:
            print("Stale release locks in " + ", ".join(p.name for p in changes)
                  + ". Review both templates, then run with --write.", file=sys.stderr)
            return 1
        write_changes(changes)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: release locks and installation pins match v{locks['RELEASE_LOCK_VERSION']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
