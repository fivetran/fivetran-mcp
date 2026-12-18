"""The vendoring pin and the drift comparison.

No network: fetching upstream is `sync_skills`'s one external dependency and
is covered by the CI job that actually runs `--check`. What is worth pinning
here is that the pin file agrees with the tree, and that the comparison
reports every way the two can diverge.
"""
import json
from pathlib import Path

import pytest

import skills_catalog
import sync_skills
from sync_skills import SyncError, load_pin, manifest_of, report_differences

REPO_ROOT = Path(__file__).resolve().parent.parent


# --- the pin ---------------------------------------------------------------


def test_pin_file_parses():
    pin = load_pin()
    assert pin["repository"].startswith("https://")
    assert len(pin["ref"]) == 40, "ref should be a full commit sha, not a branch"
    assert pin["skills"]


def test_every_pinned_skill_is_present_and_loadable():
    """The committed tree holds what the pin claims, so the wheel ships it."""
    pin = load_pin()
    catalog = skills_catalog.load_catalog(REPO_ROOT / "skills")
    served = {e.name for e in catalog.entries}

    missing = [name for name in pin["skills"] if name not in served]
    assert not missing, f"pinned but not in the catalog: {missing}"


def test_locally_authored_skills_are_not_in_the_pin():
    """Anything the pin lists is overwritten by a sync, so ours must not be."""
    pin = load_pin()
    assert "fivetran-mdls-aws" not in pin["skills"]


@pytest.mark.parametrize("field", ["repository", "ref", "source_path", "skills"])
def test_pin_requires_every_field(tmp_path: Path, monkeypatch, field: str):
    pin = load_pin()
    del pin[field]
    broken = tmp_path / "skills_upstream.json"
    broken.write_text(json.dumps(pin), encoding="utf-8")
    monkeypatch.setattr(sync_skills, "PIN_FILE", broken)

    with pytest.raises(SyncError, match=field):
        load_pin()


def test_pin_rejects_an_empty_skill_list(tmp_path: Path, monkeypatch):
    pin = load_pin()
    pin["skills"] = []
    broken = tmp_path / "skills_upstream.json"
    broken.write_text(json.dumps(pin), encoding="utf-8")
    monkeypatch.setattr(sync_skills, "PIN_FILE", broken)

    with pytest.raises(SyncError, match="non-empty list"):
        load_pin()


# --- drift reporting -------------------------------------------------------


def _manifest(**files: str) -> dict[str, dict[str, str]]:
    return {"demo": dict(files)}


def test_identical_manifests_report_nothing():
    manifest = _manifest(**{"skill://demo/SKILL.md": "sha256:aaa"})
    assert report_differences(manifest, manifest, ["demo"]) == []


def test_changed_file_is_reported():
    local = _manifest(**{"skill://demo/SKILL.md": "sha256:aaa"})
    upstream = _manifest(**{"skill://demo/SKILL.md": "sha256:bbb"})
    assert report_differences(local, upstream, ["demo"]) == ["demo: skill://demo/SKILL.md differs"]


def test_added_and_removed_files_are_reported():
    local = _manifest(**{"skill://demo/SKILL.md": "sha256:aaa"})
    upstream = _manifest(**{
        "skill://demo/SKILL.md": "sha256:aaa",
        "skill://demo/extra.md": "sha256:ccc",
    })

    assert report_differences(local, upstream, ["demo"]) == [
        "demo: skill://demo/extra.md missing locally"
    ]
    assert report_differences(upstream, local, ["demo"]) == [
        "demo: skill://demo/extra.md not in upstream"
    ]


def test_missing_skill_on_either_side_is_reported():
    manifest = _manifest(**{"skill://demo/SKILL.md": "sha256:aaa"})
    assert report_differences({}, manifest, ["demo"]) == ["demo: vendored copy is missing"]
    assert report_differences(manifest, {}, ["demo"]) == [
        "demo: not present upstream at the pinned ref"
    ]


def test_manifest_of_skips_names_that_are_absent(tmp_path: Path):
    assert manifest_of(tmp_path, ["nope"]) == {}
