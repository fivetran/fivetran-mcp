"""Catalog layer: directory walk, manifest derivation, and URI addressing.

These tests pin the wire-visible shapes rather than the implementation, since
the same shapes have to come out of a reimplementation in another language.
"""
import hashlib
from pathlib import Path

import pytest

import skills_catalog
from skills_catalog import SkillError, load_catalog, skill_uri

REPO_SKILLS = Path(__file__).resolve().parent.parent / "skills"


def write_skill(root: Path, name: str, frontmatter: str, body: str = "Do the thing.\n") -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n\n{body}", encoding="utf-8")
    return skill_dir


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "skills"


# --- the repo's own skills -------------------------------------------------


def test_loads_the_repo_skills_directory():
    catalog = load_catalog(REPO_SKILLS)
    names = [e.name for e in catalog.entries]
    assert "fivetran-mdls-aws" in names


def test_repo_skill_manifest_covers_scripts_and_assets():
    catalog = load_catalog(REPO_SKILLS)
    entry = catalog.get(skill_uri("fivetran-mdls-aws", "SKILL.md"))
    assert entry is not None
    uris = {r.uri for r in entry.resources}
    assert skill_uri("fivetran-mdls-aws", "SKILL.md") in uris
    assert skill_uri("fivetran-mdls-aws", "scripts/create-role.sh") in uris
    assert skill_uri("fivetran-mdls-aws", "assets/trust-policy.json") in uris


def test_repo_skills_stay_under_the_size_guidelines():
    assert load_catalog(REPO_SKILLS).validate() == []


def test_root_readme_is_not_a_skill():
    """skills/README.md documents the folder; only directories with a SKILL.md count."""
    catalog = load_catalog(REPO_SKILLS)
    assert all("README" not in e.uri for e in catalog.entries)


# --- manifest derivation ---------------------------------------------------


def test_digests_and_sizes_match_the_bytes_served(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / "notes.txt").write_text("hello", encoding="utf-8")

    catalog = load_catalog(root)
    entry = catalog.entries[0]

    for resource in entry.resources:
        block = catalog.read(resource.uri)
        assert block is not None
        raw = block["text"].encode("utf-8")
        assert resource.size == len(raw)
        assert resource.digest == f"sha256:{hashlib.sha256(raw).hexdigest()}"


def test_manifest_order_is_stable(root: Path):
    """Approval binds to the URI/digest set, so ordering must not drift."""
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    for name in ("z.txt", "a.txt", "m.txt"):
        (skill_dir / name).write_text(name, encoding="utf-8")

    first = [r.uri for r in load_catalog(root).entries[0].resources]
    second = [r.uri for r in load_catalog(root).entries[0].resources]
    assert first == second == sorted(first)


def test_frontmatter_is_preserved_verbatim(root: Path):
    write_skill(
        root,
        "demo",
        "name: demo\ndescription: A demo skill.\nlicense: Apache-2.0\nallowed-tools:\n  - Bash",
    )
    entry = load_catalog(root).entries[0]
    assert entry.frontmatter == {
        "name": "demo",
        "description": "A demo skill.",
        "license": "Apache-2.0",
        "allowed-tools": ["Bash"],
    }


def test_dotfiles_are_excluded(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / ".env").write_text("SECRET=1", encoding="utf-8")
    (skill_dir / ".hidden").mkdir()
    (skill_dir / ".hidden" / "x.txt").write_text("x", encoding="utf-8")

    uris = {r.uri for r in load_catalog(root).entries[0].resources}
    assert uris == {skill_uri("demo", "SKILL.md")}


# --- validation ------------------------------------------------------------


def test_directory_name_must_match_frontmatter_name(root: Path):
    write_skill(root, "demo", "name: something-else\ndescription: A demo skill.")
    with pytest.raises(SkillError, match="must match the directory name"):
        load_catalog(root)


def test_missing_frontmatter_block_raises(root: Path):
    skill_dir = root / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# No frontmatter here\n", encoding="utf-8")
    with pytest.raises(SkillError, match="must begin with a YAML frontmatter block"):
        load_catalog(root)


def test_unclosed_frontmatter_raises(root: Path):
    skill_dir = root / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: demo\n", encoding="utf-8")
    with pytest.raises(SkillError, match="not closed"):
        load_catalog(root)


@pytest.mark.parametrize("frontmatter", [
    "name: demo",
    "name: demo\ndescription: ''",
    "description: A demo skill.",
])
def test_name_and_description_are_required(root: Path, frontmatter: str):
    skill_dir = root / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n\nbody\n", encoding="utf-8")
    with pytest.raises(SkillError, match="must be a non-empty string"):
        load_catalog(root)


def test_directory_without_skill_md_is_skipped(root: Path):
    write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (root / "not-a-skill").mkdir()
    (root / "not-a-skill" / "README.md").write_text("docs", encoding="utf-8")

    assert [e.name for e in load_catalog(root).entries] == ["demo"]


def test_missing_root_yields_an_empty_catalog(tmp_path: Path):
    catalog = load_catalog(tmp_path / "nope")
    assert not catalog
    assert catalog.list_wire() == []


def test_oversize_skill_is_reported_not_rejected(root: Path, monkeypatch):
    monkeypatch.setattr(skills_catalog, "MAX_FILES_PER_SKILL", 1)
    write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (root / "demo" / "extra.txt").write_text("x", encoding="utf-8")

    catalog = load_catalog(root)
    assert catalog.entries, "an oversize skill is still served"
    assert "over the 1-file guideline" in catalog.validate()[0]


# --- reads -----------------------------------------------------------------


def test_read_returns_text_with_a_mime_type(root: Path):
    write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    block = load_catalog(root).read(skill_uri("demo", "SKILL.md"))
    assert block["mimeType"] == "text/markdown"
    assert block["text"].startswith("---")


def test_read_returns_blob_for_non_utf8(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / "logo.bin").write_bytes(b"\xff\xfe\x00binary")

    block = load_catalog(root).read(skill_uri("demo", "logo.bin"))
    assert "text" not in block
    assert block["blob"]


def test_read_of_an_unknown_uri_returns_none(root: Path):
    write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    catalog = load_catalog(root)
    assert catalog.read(skill_uri("demo", "../../etc/passwd")) is None
    assert catalog.read("skill://other/SKILL.md") is None
    assert catalog.read("file:///etc/passwd") is None


def test_get_resolves_only_the_skill_md_uri(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / "notes.txt").write_text("hello", encoding="utf-8")
    catalog = load_catalog(root)

    assert catalog.get(skill_uri("demo", "SKILL.md")) is not None
    assert catalog.get(skill_uri("demo", "notes.txt")) is None


# --- directory reads -------------------------------------------------------


def test_read_directory_lists_direct_children_only(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / "refs").mkdir()
    (skill_dir / "refs" / "a.md").write_text("a", encoding="utf-8")
    (skill_dir / "refs" / "deep").mkdir()
    (skill_dir / "refs" / "deep" / "b.md").write_text("b", encoding="utf-8")

    children = load_catalog(root).read_directory(skill_uri("demo", "refs"))
    by_name = {c["name"]: c for c in children}
    assert set(by_name) == {"a.md", "deep"}
    assert by_name["deep"]["mimeType"] == "inode/directory"
    assert by_name["a.md"]["mimeType"] == "text/markdown"


def test_skill_root_is_a_readable_directory(root: Path):
    skill_dir = write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    (skill_dir / "refs").mkdir()
    (skill_dir / "refs" / "a.md").write_text("a", encoding="utf-8")

    children = load_catalog(root).read_directory(skill_uri("demo"))
    assert {c["name"] for c in children} == {"SKILL.md", "refs"}


def test_read_directory_rejects_files_and_unknown_paths(root: Path):
    write_skill(root, "demo", "name: demo\ndescription: A demo skill.")
    catalog = load_catalog(root)

    assert catalog.read_directory(skill_uri("demo", "SKILL.md")) is None
    assert catalog.read_directory(skill_uri("demo", "nope")) is None
    assert catalog.read_directory("skill://other") is None
