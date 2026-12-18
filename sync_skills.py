"""Vendor skills from an upstream repository into `skills/`.

Some skills are authored here; others are copied in from another repository at
a pinned commit. `skills_upstream.json` records which, and this script is the
only thing that should write them.

**Why vendored rather than a submodule.** The wheel packages whatever is in
`skills/` at build time. A submodule's files exist only after
`git submodule update --init`, so a build that skips it would produce a
release with an empty catalog and no error. Files committed here cannot fail
that way.

Usage:

    python sync_skills.py              # copy upstream at the pinned ref into skills/
    python sync_skills.py --check      # fail if skills/ differs from that ref
    python sync_skills.py --update     # move the pin to upstream HEAD, then copy

`--check` is what CI runs. It compares the file manifests the server would
serve, so a difference here is exactly a difference a connected client would
see.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import skills_catalog

REPO_ROOT = Path(__file__).resolve().parent
PIN_FILE = REPO_ROOT / "skills_upstream.json"
SKILLS_DIR = REPO_ROOT / "skills"


class SyncError(Exception):
    """The upstream checkout or the pin file cannot be used as written."""


def _run(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SyncError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def load_pin() -> dict:
    pin = json.loads(PIN_FILE.read_text(encoding="utf-8"))
    for field in ("repository", "ref", "source_path", "skills"):
        if field not in pin:
            raise SyncError(f"{PIN_FILE.name} is missing `{field}`")
    if not isinstance(pin["skills"], list) or not pin["skills"]:
        raise SyncError(f"{PIN_FILE.name} `skills` must be a non-empty list")
    return pin


def write_pin(pin: dict) -> None:
    PIN_FILE.write_text(json.dumps(pin, indent=2) + "\n", encoding="utf-8")


def resolve_head(repository: str) -> str:
    """The commit `main` points at upstream right now."""
    out = _run(["git", "ls-remote", repository, "refs/heads/main"])
    if not out:
        raise SyncError(f"{repository} has no main branch")
    return out.split()[0]


def fetch_upstream(repository: str, ref: str, into: Path) -> Path:
    """Check out exactly `ref`, shallow.

    Fetching the commit directly rather than cloning a branch keeps the pin
    honest: a moved branch cannot change what this produces.
    """
    into.mkdir(parents=True, exist_ok=True)
    _run(["git", "init", "--quiet"], cwd=into)
    _run(["git", "remote", "add", "origin", repository], cwd=into)
    _run(["git", "fetch", "--quiet", "--depth", "1", "origin", ref], cwd=into)
    _run(["git", "checkout", "--quiet", "FETCH_HEAD"], cwd=into)
    return into


def manifest_of(skills_root: Path, names: list[str]) -> dict[str, dict[str, str]]:
    """{skill name: {uri: digest}} for the named skills, or {} where absent.

    Derived through the catalog rather than by walking files, so the comparison
    covers exactly what the server would serve and ignores anything the catalog
    excludes.
    """
    catalog = skills_catalog.load_catalog(skills_root)
    by_name = {e.name: e for e in catalog.entries}
    return {
        name: {r.uri: r.digest for r in by_name[name].resources}
        for name in names
        if name in by_name
    }


def copy_skills(source_root: Path, names: list[str]) -> None:
    for name in names:
        source = source_root / name
        if not source.is_dir():
            raise SyncError(f"upstream has no skill directory {name!r}")
        if not (source / "SKILL.md").is_file():
            raise SyncError(f"upstream {name!r} has no SKILL.md")
        destination = SKILLS_DIR / name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(source, destination)


def report_differences(local: dict, upstream: dict, names: list[str]) -> list[str]:
    problems: list[str] = []
    for name in names:
        here, there = local.get(name), upstream.get(name)
        if here is None:
            problems.append(f"{name}: vendored copy is missing")
            continue
        if there is None:
            problems.append(f"{name}: not present upstream at the pinned ref")
            continue
        for uri in sorted(set(here) | set(there)):
            if uri not in here:
                problems.append(f"{name}: {uri} missing locally")
            elif uri not in there:
                problems.append(f"{name}: {uri} not in upstream")
            elif here[uri] != there[uri]:
                problems.append(f"{name}: {uri} differs")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(prog="sync_skills")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--check",
        action="store_true",
        help="Verify skills/ matches upstream at the pinned ref. Writes nothing.",
    )
    group.add_argument(
        "--update",
        action="store_true",
        help="Move the pin to upstream HEAD before copying.",
    )
    args = parser.parse_args()

    pin = load_pin()
    names = pin["skills"]

    if args.update:
        pin["ref"] = resolve_head(pin["repository"])
        print(f"Pinning {pin['repository']} at {pin['ref']}")

    with tempfile.TemporaryDirectory() as tmp:
        checkout = fetch_upstream(pin["repository"], pin["ref"], Path(tmp) / "upstream")
        source_root = checkout / pin["source_path"]
        if not source_root.is_dir():
            raise SyncError(f"upstream has no {pin['source_path']!r} directory")

        if args.check:
            problems = report_differences(
                manifest_of(SKILLS_DIR, names), manifest_of(source_root, names), names
            )
            if problems:
                print(
                    f"skills/ does not match {pin['repository']} at {pin['ref']}:",
                    file=sys.stderr,
                )
                for problem in problems:
                    print(f"  {problem}", file=sys.stderr)
                print("\nRun `python sync_skills.py` to update them.", file=sys.stderr)
                return 1
            print(f"{len(names)} vendored skills match the pinned ref.")
            return 0

        copy_skills(source_root, names)

    if args.update:
        write_pin(pin)

    # Load what was just written: upstream shipping something the catalog
    # rejects should fail here, not at the next server start.
    catalog = skills_catalog.load_catalog(SKILLS_DIR)
    served = {e.name for e in catalog.entries}
    missing = [n for n in names if n not in served]
    if missing:
        raise SyncError(f"copied but not loadable: {', '.join(missing)}")
    for warning in catalog.validate():
        print(f"Warning: {warning}", file=sys.stderr)

    print(f"Vendored {len(names)} skills; {len(served)} in the catalog.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SyncError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
