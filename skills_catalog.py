"""Agent Skills catalog: the data layer behind the Skills over MCP extension.

Walks a skills directory and produces the entry shapes `skills/list` and
`skills/get` return, plus the byte-level reads `resources/read` answers for
`skill://` URIs.

Deliberately free of any `mcp` import. A skill is a directory of files, and the
manifest over it is derived from those bytes, so the same directory and the same
derivation back any server that speaks the extension, in any language. Transport
belongs to the caller; this module only reads and hashes.

Layout, per the Agent Skills specification:

    <root>/<name>/SKILL.md          required, YAML frontmatter with name + description
    <root>/<name>/<anything else>   supporting files, addressed relative to the skill root

The final path segment of a skill's directory must equal its frontmatter `name`,
which is what makes `skill://<name>/<relative path>` unambiguous.
"""
from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

URI_SCHEME = "skill"

# The specification's per-skill ceilings. Servers SHOULD stay under both; a skill
# that exceeds either is served anyway but reported by `validate()`, since the
# limit is a portability guideline and the host is allowed to support more.
MAX_FILES_PER_SKILL = 512
MAX_BYTES_PER_SKILL = 16 * 1024 * 1024

# Directory entries that are never part of a skill, at any depth.
_EXCLUDED_NAMES = frozenset({"__pycache__", ".DS_Store"})

_MIME_TYPES = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".sh": "text/x-shellscript",
    ".py": "text/x-python",
    ".csv": "text/csv",
    ".html": "text/html",
    ".toml": "application/toml",
    ".sql": "application/sql",
    ".example": "text/plain",
}
_DEFAULT_MIME_TYPE = "application/octet-stream"


class SkillError(Exception):
    """A skill directory that cannot be served as written."""


@dataclass(frozen=True)
class SkillResource:
    """One file in a skill's manifest."""

    uri: str
    digest: str
    size: int

    def to_wire(self) -> dict[str, Any]:
        return {"uri": self.uri, "digest": self.digest, "size": self.size}


@dataclass(frozen=True)
class SkillEntry:
    """One skill: its `SKILL.md` URI, its frontmatter, and its complete manifest."""

    uri: str
    frontmatter: dict[str, Any]
    resources: tuple[SkillResource, ...]

    @property
    def name(self) -> str:
        return str(self.frontmatter["name"])

    @property
    def total_size(self) -> int:
        return sum(r.size for r in self.resources)

    def to_wire(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "frontmatter": dict(self.frontmatter),
            "resources": [r.to_wire() for r in self.resources],
        }


def skill_uri(name: str, relative_path: str = "") -> str:
    """Build the `skill://` URI for a path inside a skill, or the skill root."""
    base = f"{URI_SCHEME}://{name}"
    return f"{base}/{relative_path}" if relative_path else base


def _mime_type(path: Path) -> str:
    return _MIME_TYPES.get(path.suffix.lower(), _DEFAULT_MIME_TYPE)


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def _split_frontmatter(text: str) -> dict[str, Any]:
    """Parse the leading `---`-delimited YAML block of a SKILL.md.

    Every field is preserved as written: the extension requires the entry's
    frontmatter to match what a host parses out of the file byte-for-byte, so
    this must not normalize, drop, or reorder keys.
    """
    if not text.startswith("---"):
        raise SkillError("SKILL.md must begin with a YAML frontmatter block")
    # Split on the closing delimiter, which is the first line that is exactly `---`
    # after the opener.
    lines = text.split("\n")
    closing = next(
        (i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---"),
        None,
    )
    if closing is None:
        raise SkillError("SKILL.md frontmatter block is not closed with `---`")
    try:
        parsed = yaml.safe_load("\n".join(lines[1:closing]))
    except yaml.YAMLError as e:
        raise SkillError(f"SKILL.md frontmatter is not valid YAML: {e}") from e
    if not isinstance(parsed, dict):
        raise SkillError("SKILL.md frontmatter must be a YAML mapping")
    return parsed


def _walk_files(skill_dir: Path) -> list[Path]:
    """Every file in a skill directory, sorted, excluding dotfiles and junk.

    Sorted so a manifest is byte-stable across machines: hosts bind approval to
    the exact set of URIs and digests, and an unstable order would look like a
    changed skill.
    """
    found: list[Path] = []
    for path in sorted(skill_dir.rglob("*")):
        if any(part.startswith(".") or part in _EXCLUDED_NAMES for part in path.relative_to(skill_dir).parts):
            continue
        if path.is_file():
            found.append(path)
    return found


@dataclass(frozen=True)
class Catalog:
    """An immutable snapshot of a skills directory.

    Built once at startup. Digests are computed from the bytes read at build
    time, so a file edited underneath a running server would serve content that
    no longer matches its manifest; the host would reject it on verification.
    Reload by building a new catalog.
    """

    entries: tuple[SkillEntry, ...]
    _paths: dict[str, Path]
    _directories: frozenset[str]

    def __bool__(self) -> bool:
        return bool(self.entries)

    def list_wire(self) -> list[dict[str, Any]]:
        """Every entry, in the shape `skills/list` returns under `skills`."""
        return [e.to_wire() for e in self.entries]

    def get(self, uri: str) -> SkillEntry | None:
        """The entry whose `SKILL.md` is `uri`, or None."""
        return next((e for e in self.entries if e.uri == uri), None)

    def read(self, uri: str) -> dict[str, Any] | None:
        """One content block for `resources/read`, or None if the URI is unknown.

        Text decodes as UTF-8 into `text`; anything that does not is returned
        base64 in `blob`. The digest a host verifies is over the raw bytes
        either way.
        """
        path = self._paths.get(uri)
        if path is None:
            return None
        data = path.read_bytes()
        block: dict[str, Any] = {"uri": uri, "mimeType": _mime_type(path)}
        try:
            block["text"] = data.decode("utf-8")
        except UnicodeDecodeError:
            block["blob"] = base64.b64encode(data).decode("ascii")
        return block

    def read_directory(self, uri: str) -> list[dict[str, Any]] | None:
        """Direct children of a directory URI, or None if it is not one.

        Answered from the manifest rather than the filesystem, so it can never
        name a file outside what the host has already approved.
        """
        if uri not in self._directories:
            return None
        prefix = f"{uri}/"
        children: dict[str, dict[str, Any]] = {}
        for candidate in sorted(self._paths):
            if not candidate.startswith(prefix):
                continue
            remainder = candidate[len(prefix):]
            head, _, tail = remainder.partition("/")
            child_uri = f"{prefix}{head}"
            if tail:
                children.setdefault(
                    child_uri,
                    {"uri": child_uri, "name": head, "mimeType": "inode/directory"},
                )
            else:
                children[child_uri] = {
                    "uri": child_uri,
                    "name": head,
                    "mimeType": _mime_type(self._paths[candidate]),
                }
        return list(children.values())

    def resource_uris(self) -> tuple[str, ...]:
        """Every servable file URI. The set `resources/read` will answer for."""
        return tuple(sorted(self._paths))

    def validate(self) -> list[str]:
        """Advisory warnings: size ceilings the specification says to stay under."""
        warnings: list[str] = []
        for entry in self.entries:
            if len(entry.resources) > MAX_FILES_PER_SKILL:
                warnings.append(
                    f"skill {entry.name!r} has {len(entry.resources)} files, "
                    f"over the {MAX_FILES_PER_SKILL}-file guideline"
                )
            if entry.total_size > MAX_BYTES_PER_SKILL:
                warnings.append(
                    f"skill {entry.name!r} is {entry.total_size} bytes, "
                    f"over the {MAX_BYTES_PER_SKILL}-byte guideline"
                )
        return warnings


def _load_entry(skill_dir: Path) -> tuple[SkillEntry, dict[str, Path]]:
    manifest_path = skill_dir / "SKILL.md"
    if not manifest_path.is_file():
        raise SkillError(f"{skill_dir.name}: no SKILL.md")

    frontmatter = _split_frontmatter(manifest_path.read_text(encoding="utf-8"))
    for field in ("name", "description"):
        value = frontmatter.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SkillError(f"{skill_dir.name}: frontmatter `{field}` must be a non-empty string")

    name = frontmatter["name"]
    if name != skill_dir.name:
        raise SkillError(
            f"{skill_dir.name}: frontmatter name {name!r} must match the directory name, "
            "since it is what `skill://` URIs are built from"
        )

    resources: list[SkillResource] = []
    paths: dict[str, Path] = {}
    for path in _walk_files(skill_dir):
        relative = path.relative_to(skill_dir).as_posix()
        uri = skill_uri(name, relative)
        data = path.read_bytes()
        resources.append(SkillResource(uri=uri, digest=_digest(data), size=len(data)))
        paths[uri] = path

    entry = SkillEntry(
        uri=skill_uri(name, "SKILL.md"),
        frontmatter=frontmatter,
        resources=tuple(resources),
    )
    return entry, paths


def load_catalog(root: Path) -> Catalog:
    """Build a catalog from every skill directory under `root`.

    A directory with no SKILL.md is not a skill and is skipped silently, so the
    root can hold its own README. A directory that has a SKILL.md but is
    malformed raises: serving half a broken skill is worse than failing at
    startup where it is visible.
    """
    if not root.is_dir():
        return Catalog(entries=(), _paths={}, _directories=frozenset())

    entries: list[SkillEntry] = []
    paths: dict[str, Path] = {}
    for skill_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if skill_dir.name.startswith(".") or skill_dir.name in _EXCLUDED_NAMES:
            continue
        if not (skill_dir / "SKILL.md").is_file():
            continue
        entry, entry_paths = _load_entry(skill_dir)
        entries.append(entry)
        paths.update(entry_paths)

    directories: set[str] = set()
    for uri in paths:
        parent, _, _ = uri.rpartition("/")
        # Walk up to and including the skill root (`skill://<name>`), which is
        # itself a readable directory, then stop before the scheme.
        while parent.count("/") >= 2:
            directories.add(parent)
            parent, _, _ = parent.rpartition("/")

    return Catalog(
        entries=tuple(entries),
        _paths=paths,
        _directories=frozenset(directories),
    )
