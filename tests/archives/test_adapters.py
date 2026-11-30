"""Tests every archive adapter shares (tools/archives/): each has its own page and tests, so that an archive is added
in new files only (docs/archives.md, "Adding an archive")."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import datasets  # noqa: E402
from archives import ALL  # noqa: E402

HERE = Path(__file__).resolve().parent
ONLY_IN_ENCORE_CHECK = ("local", "remote")   # docs/archives.md, "Local and remote"
ARCHIVES = [k for k in ALL if k not in ONLY_IN_ENCORE_CHECK]


def test_the_adapters_are_the_archives_and_dandi_comes_first():
    assert set(ALL) == set(datasets.ARCHIVES) and list(ALL)[0] == "dandi"
    assert all(archive.key == key and archive.list.endswith(".json") for key, archive in ALL.items())


@pytest.mark.parametrize("key", ARCHIVES)
def test_an_archive_has_its_page_and_its_tests(key):
    archive = ALL[key]
    page = archive.doc
    assert page == REPO / "docs" / "archives" / f"{key}.md" and page.is_file(), f"{key}: no {page.name}"
    assert page.read_text().startswith(f"# {archive.name.removeprefix('the ')}\n") or \
        page.read_text().startswith(f"# {archive.label}\n"), f"{key}: its page starts with another heading"
    assert f"docs/archives/{key}.md" in archive.access, f"{key}: its access sentence does not point to its page"
    assert (HERE / f"test_{key}.py").is_file(), f"{key}: no tests/archives/test_{key}.py"


@pytest.mark.parametrize("key", ARCHIVES)
def test_an_archive_says_what_an_agent_may_reach_and_what_staging_takes(key):
    archive = ALL[key]
    assert archive.hosts, f"{key}: no hosts for an agent to reach"
    assert bool(archive.stage) == bool(archive.secrets), f"{key}: stage() and secrets go together"
    assert not archive.builder or (REPO / archive.builder).is_file(), f"{key}: no {archive.builder}"


@pytest.mark.parametrize("key", ARCHIVES)
def test_each_way_a_paper_names_a_dataset_finds_one_identifier(key):
    for name in ALL[key].names:
        assert re.compile(name.pattern).groups >= 1 and "{}" in name.form, (key, name.pattern)


def test_nothing_else_is_written_for_one_archive():
    # A page, or tests, of an archive with no adapter; or a section of the shared page for one archive.
    pages = {p.stem for p in (REPO / "docs" / "archives").glob("*.md")}
    tests = {p.stem.removeprefix("test_") for p in HERE.glob("test_*.py")} - {"adapters"}
    assert pages <= set(ARCHIVES) and tests <= set(ARCHIVES), (pages - set(ARCHIVES), tests - set(ARCHIVES))
    shared = (REPO / "docs" / "archives.md").read_text()
    for key in ARCHIVES:
        assert f"\n## {ALL[key].name.removeprefix('the ')}\n" not in shared, key
