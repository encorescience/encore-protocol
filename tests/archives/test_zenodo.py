"""Tests for the Zenodo adapter (tools/archives/zenodo.py, docs/archives/zenodo.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one.

The builder, tools/build_zenodo_targets.py: how records are named and what a record's metadata gives."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402
import build_zenodo_targets as tool  # noqa: E402


def test_a_zenodo_record_is_named_and_pinned_by_its_record_id_and_read_directly():
    from archives import ALL
    key = datasets.parse("ZENODO:3924718")
    assert key == "zenodo:3924718" and datasets.folder(key) == "zenodo-3924718" and datasets.parse("zenodo-3924718") == key
    assert datasets.label(key) == "ZENODO:3924718" and datasets.archive_name(key) == "Zenodo"
    zenodo = ALL["zenodo"]
    assert zenodo.stage is None and not zenodo.secrets and zenodo.builder == "tools/build_zenodo_targets.py"
    assert zenodo.url.format(id="3924718") == "https://zenodo.org/records/3924718"
    access = zenodo.access.format(id="3924718")
    assert "https://zenodo.org/api/records/3924718/files/<key>/content" in access and "10.5281/zenodo.3924718" in access


def test_zenodo_targets_are_open_datasets_pinned_by_record_with_md5s():
    # targets/zenodo.json, when the registry has one (tools/build_zenodo_targets.py writes it).
    found = [t for t in datasets.targets() if t["archive"] == "zenodo"]
    for t in found:
        assert t["id"].isdigit() and t["published_version"] == t["id"] and t["papers"], t["id"]
        assert t["doi"] == f'10.5281/zenodo.{t["id"]}' and t["concept_id"], t["id"]
        assert all(len(f["md5"] or "") == 32 for f in t["files"]), t["id"]


def test_a_zenodo_record_is_named_by_its_page_or_doi_or_another_version_of_its_deposit():
    # tools/paper_match.py: a paper may cite the concept DOI, or a version other than the one pinned.
    assert pm.archives_named("Data: https://zenodo.org/records/3924718 and doi:10.5281/zenodo.17624449; "
                             "code at https://zenodo.org/record/555.") == ["Zenodo:3924718", "Zenodo:17624449",
                                                                           "Zenodo:555"]
    zenodo = {"archive": "zenodo", "id": "3924718", "key": "zenodo:3924718", "folder": "zenodo-3924718",
              "name": "A deposit", "papers": [], "concept_id": "3924717", "version_ids": ["3924718", "4000001"]}
    by_concept = pm.check(zenodo, paper("10.1/a", relation="Describes"), text("Data: 10.5281/zenodo.3924717."))
    assert by_concept["checks"]["names_this"] and by_concept["checks"]["names_others"] == []
    other = pm.check(zenodo, paper("10.1/a", relation="Describes"), text("Data: 10.5281/zenodo.123456."))
    assert not other["checks"]["names_this"] and other["checks"]["names_others"] == ["Zenodo:123456"]


@pytest.mark.parametrize("text, expected", [
    ("3924718", ("3924718", "")),
    ("ZENODO:3924718", ("3924718", "")),
    ("10.5281/zenodo.17624449", ("17624449", "")),
    ("https://doi.org/10.5281/zenodo.17624449=10.7554/eLife.41877", ("17624449", "10.7554/elife.41877")),
    ("https://zenodo.org/records/17794764/", ("17794764", "")),
    ("https://zenodo.org/record/3924718=https://doi.org/10.1/X", ("3924718", "10.1/x")),
])
def test_the_zenodo_builder_takes_an_id_a_doi_or_a_page(text, expected):
    assert tool.parse(text) == expected


def test_anything_else_is_refused():
    with pytest.raises(SystemExit):
        tool.parse("https://osf.io/r7aes/")


def test_a_checksum_gives_an_md5_only_when_it_is_one():
    assert tool.md5_of("md5:" + "A" * 32) == "a" * 32
    assert tool.md5_of("sha256:" + "a" * 64) is None and tool.md5_of(None) is None


def test_papers_come_from_the_doi_given_and_related_articles_and_code_from_github(monkeypatch):
    monkeypatch.setattr(tool, "title_of", lambda doi: ("T", doi.startswith("10.1101/")))
    meta = {"related_identifiers": [
        {"identifier": "10.7554/eLife.41877", "relation": "isSupplementTo", "scheme": "doi"},
        {"identifier": "10.1101/2020.01.01.000001", "relation": "isDescribedBy", "scheme": "doi"},
        {"identifier": "10.5281/zenodo.111", "relation": "isSupplementTo", "scheme": "doi"},   # another record
        {"identifier": "https://github.com/lab/code/tree/v1", "relation": "isSupplementTo", "scheme": "url"},
        {"identifier": "10.1/cites", "relation": "cites", "scheme": "doi"}]}
    papers, code = tool.papers_of("10.1/given", meta)
    assert [p["doi"] for p in papers] == ["10.1/given", "10.7554/elife.41877", "10.1101/2020.01.01.000001"]
    assert papers[0]["relation"] == "given" and papers[2]["preprint"] and not papers[1]["preprint"]
    assert code == ["https://github.com/lab/code/tree/v1"]


def test_a_data_paper_the_record_is_published_in_is_a_paper(monkeypatch):
    # ZENODO:15878620 names its Data in Brief article this way.
    monkeypatch.setattr(tool, "title_of", lambda doi: ("T", False))
    meta = {"related_identifiers": [{"identifier": "10.1016/j.dib.2025.111305", "relation": "isPublishedIn",
                                     "scheme": "doi", "resource_type": "publication-article"}]}
    papers, _ = tool.papers_of("", meta)
    assert [(p["doi"], p["relation"]) for p in papers] == [("10.1016/j.dib.2025.111305", "isPublishedIn")]


def test_every_version_is_listed_oldest_first_page_by_page_at_most_25_to_a_page(monkeypatch):
    # Zenodo answers size=100 with 400 Bad Request, which left only the record itself in version_ids.
    first = f"{tool.API}/records/30/versions?size=25&sort=oldest"
    second = f"{tool.API}/records/30/versions?page=2&size=25&sort=oldest"
    responses = {first: {"hits": {"hits": [{"id": 10}, {"id": 20}]}, "links": {"next": second}},
                 second: {"hits": {"hits": [{"id": 30}]}, "links": {}}}
    monkeypatch.setattr(tool, "get", lambda url: responses[url])
    assert tool.version_ids({"id": 30}) == ["10", "20", "30"]
