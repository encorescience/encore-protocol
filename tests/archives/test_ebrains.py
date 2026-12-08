"""Tests for the EBRAINS adapter (tools/archives/ebrains.py, docs/archives/ebrains.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402


def test_an_ebrains_dataset_is_named_by_its_doi_and_read_by_its_kg_id():
    key = datasets.parse("EBRAINS:Q0FG-1X8")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "ebrains:q0fg-1x8" and found["folder"] == "ebrains-q0fg-1x8"
    assert datasets.label(key) == "EBRAINS:Q0FG-1X8" and datasets.parse("ebrains-q0fg-1x8") == key
    assert f'/public/datasets/{found["kg_id"]}/' in datasets.access(key)


# The builder, tools/build_ebrains_targets.py: which DataCite records become candidates, which version of a dataset
# is kept, how the choices are read, and what a target holds. Without the network.

import json  # noqa: E402

import pytest  # noqa: E402
import yaml  # noqa: E402

import build_ebrains_targets as tool  # noqa: E402

KG_A1, KG_A2, KG_B = ("aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002",
                      "bbbbbbbb-0000-0000-0000-000000000001")


def record(doi, kg_id, papers=(), kind="Dataset", title="Spikes in CA1 (v1)"):
    return {"attributes": {"doi": doi.lower(), "url": f"https://search.kg.ebrains.eu/instances/{kg_id}",
                           "titles": [{"title": title}], "types": {"resourceTypeGeneral": kind},
                           "publicationYear": 2023, "descriptions": [],
                           "relatedIdentifiers": [{"relationType": "IsDocumentedBy", "relatedIdentifierType": "DOI",
                                                   "relatedIdentifier": p} for p in papers]}}


def kg(name, version, released, overview="", publications=()):
    others = [{"children": {"version": {"reference": overview, "value": "Overview"}}}] if overview else []
    return {"meta": {"name": name, "version": version},
            "fields": {"releasedAt": {"value": released}, "otherVersions": others,
                       "studyTargets": [{"value": "hippocampus CA1 pyramidal neuron"}, {"value": "Rattus norvegicus"}],
                       "experimentalApproach": [{"value": "electrophysiology"}],
                       "publications": [{"value": f"A paper. [DOI: {p}]"} for p in publications],
                       "dataDescriptor": {"url": "https://data-proxy.ebrains.eu/api/permalinks/x?inline=true"}}}


def offline(monkeypatch, kgs: dict, files: dict):
    monkeypatch.setattr(tool, "kg_record", lambda kg_id: kgs.get(kg_id, {}))
    monkeypatch.setattr(tool, "proxy_files", lambda kg_id: files.get(kg_id))


def test_ebrains_names_its_builder():
    from archives import ALL
    assert ALL["ebrains"].builder == "tools/build_ebrains_targets.py"


def test_a_records_kg_id_and_papers_come_from_datacite():
    r = record("10.25493/Q0FG-1X8", KG_A1, ["https://doi.org/10.1101/2022.07.07.499197", "10.25493/OTHER-1"])
    assert tool.kg_id_of(r) == KG_A1 and tool.suffix("10.25493/Q0FG-1X8") == "q0fg-1x8"
    assert tool.datacite_papers(r) == ["10.1101/2022.07.07.499197"]   # another EBRAINS DOI is not a paper
    assert tool.kg_papers(kg("x", "v1", "2023", publications=["10.1016/j.neuron.2023.04.008"])["fields"]) \
        == ["10.1016/j.neuron.2023.04.008"]


def test_candidates_are_readable_datasets_that_name_a_paper_one_version_each(monkeypatch):
    records = [record("10.25493/AAA-1", KG_A1, ["10.1000/old"], title="Spikes in CA1 (v1)"),
               record("10.25493/AAA-2", KG_A2, title="Spikes in CA1 (v2)"),
               record("10.25493/BBB-1", KG_B, ["10.1000/b"]),
               record("10.25493/CCC-1", "cccccccc-0000-0000-0000-000000000001", ["10.1000/c"]),   # needs a login
               record("10.25493/DDD-1", "dddddddd-0000-0000-0000-000000000001"),               # names no paper
               record("10.25493/EEE-1", "eeeeeeee-0000-0000-0000-000000000001", ["10.1000/e"], kind="Software")]
    kgs = {KG_A1: kg("Spikes in CA1", "v1", "2021-01-01", "ov-a"),
           KG_A2: kg("Spikes in CA1", "v2", "2022-01-01", "ov-a", publications=["10.1000/new"]),
           KG_B: kg("Other spikes", "v1", "2020-01-01", "ov-b"),
           "dddddddd-0000-0000-0000-000000000001": kg("No paper", "v1", "2020-01-01")}
    files = {KG_A1: [{"name": "a.mat", "bytes": 10, "hash": "x"}], KG_A2: [{"name": "a.mat", "bytes": 20, "hash": "y"}],
             KG_B: [{"name": "b.nwb", "bytes": 5, "hash": "z"}], "dddddddd-0000-0000-0000-000000000001": [{"name": "d"}]}
    offline(monkeypatch, kgs, files)
    found = tool.candidates(records, workers=1)
    assert [(c["doi"], c["latest"]) for c in found] == [("10.25493/BBB-1", True), ("10.25493/AAA-2", True),
                                                        ("10.25493/AAA-1", False)]
    newest = found[1]
    assert newest["versions"] == ["10.25493/AAA-2", "10.25493/AAA-1"] and newest["published_version"] == "v2"
    assert newest["papers"] == ["10.1000/new", "10.1000/old"]   # the versions' papers are pooled, the version's own first
    assert newest["species"] == ["Rattus norvegicus"] and newest["approaches"] == ["electrophysiology"]


def test_versions_without_an_overview_are_grouped_by_name_and_ordered_by_number():
    a = {"doi": "A", "overview": "", "name": "Map", "published_version": "v9.4", "released": "2019", "papers": []}
    b = {**a, "doi": "B", "published_version": "v12.2"}
    assert [(c["doi"], c["latest"]) for c in tool.one_per_dataset([a, b])] == [("B", True), ("A", False)]


def choices_file(tmp_path, data) -> dict:
    path = tmp_path / "choices.yaml"
    path.write_text(yaml.safe_dump(data))
    return tool.read_choices(path)


def test_choices_include_by_group_and_say_why_a_group_is_left_out(tmp_path):
    choices = choices_file(tmp_path, {"include": {"physiology": ["10.25493/AAA-2", {"doi": "10.25493/BBB-1",
                                                                                   "papers": ["10.1000/B"]}]},
                                      "exclude": {"atlases": {"why": "reference maps", "dois": ["10.25493/ZZZ-1"]}},
                                      "keep": ["10.25493/Q0FG-1X8"]})
    assert choices["include"] == {"aaa-2": {"group": "physiology", "papers": []},
                                  "bbb-1": {"group": "physiology", "papers": ["10.1000/b"]}}
    assert choices["exclude"] == {"zzz-1": "atlases"} and choices["keep"] == ["q0fg-1x8"]
    with pytest.raises(SystemExit, match="says no why"):
        choices_file(tmp_path, {"exclude": {"atlases": {"dois": ["10.25493/ZZZ-1"]}}})
    with pytest.raises(SystemExit, match="both included and left out"):
        choices_file(tmp_path, {"include": {"g": ["10.25493/ZZZ-1"]},
                                "exclude": {"atlases": {"why": "maps", "dois": ["10.25493/zzz-1"]}}})


def test_choose_warns_of_unnamed_candidates_older_versions_and_missing_keeps(tmp_path):
    found = [{"doi": "10.25493/AAA-2", "overview": "ov-a", "name": "Spikes", "latest": True,
              "versions": ["10.25493/AAA-2", "10.25493/AAA-1"], "papers": ["10.1000/a"]},
             {"doi": "10.25493/AAA-1", "overview": "ov-a", "name": "Spikes", "latest": False,
              "versions": ["10.25493/AAA-2", "10.25493/AAA-1"], "papers": ["10.1000/a"]},
             {"doi": "10.25493/NEW-1", "overview": "ov-n", "name": "New", "latest": True,
              "versions": ["10.25493/NEW-1"], "papers": ["10.1000/n"]}]
    choices = choices_file(tmp_path, {"include": {"physiology": ["10.25493/AAA-1", "10.25493/GONE-1"]},
                                      "keep": ["10.25493/Q0FG-1X8"]})
    chosen, warnings = tool.choose(found, choices, kept=[])
    assert [c["doi"] for c in chosen] == ["10.25493/AAA-1"]   # an older version, chosen because its paper used it
    assert any("AAA-1 is an older version" in w for w in warnings)
    assert any("GONE-1 is chosen but is not a candidate" in w for w in warnings)
    assert any("NEW-1 (New) is a candidate the choices do not name" in w for w in warnings)
    assert any("Q0FG-1X8 is to be kept" in w for w in warnings)
    assert not any("AAA-2" in w and "do not name" in w for w in warnings)   # named through its other version


def test_a_target_holds_what_the_adapter_and_the_registry_read():
    c = {"doi": "10.25493/AAA-2", "kg_id": KG_A2, "overview": "ov-a", "name": "Spikes in CA1",
         "published_version": "v2", "released": "2022-01-01", "latest": True,
         "versions": ["10.25493/AAA-2", "10.25493/AAA-1"], "papers": ["10.1000/new", "10.1101/2021.01.01.1"],
         "species": ["Rattus norvegicus"], "approaches": ["electrophysiology"], "techniques": [], "keywords": [],
         "brain_regions": [], "description": "Units.", "license": "CC BY 4.0", "data_descriptor": "",
         "files": [{"path": "data/a.mat", "size": 2_000_000, "etag": "x"},
                   {"path": "data-descriptor.pdf", "size": 1000, "etag": "y"}]}
    titles = {"10.1000/new": ("A paper", False), "10.1101/2021.01.01.1": ("A preprint", True)}
    t = tool.target(c, titles)
    assert (t["id"], t["kg_id"], t["doi"], t["published_version"]) == ("aaa-2", KG_A2, "10.25493/AAA-2", "v2")
    assert t["url"] == f"https://search.kg.ebrains.eu/instances/{KG_A2}"
    assert t["asset_count"] == 2 and t["size_gb"] == 0.002 and t["data_standards"] == ["MATLAB"]
    assert t["papers"] == [
        {"doi": "10.1000/new", "title": "A paper", "relation": "IsDocumentedBy", "resource_type": "JournalArticle",
         "preprint": False},
        {"doi": "10.1101/2021.01.01.1", "title": "A preprint", "relation": "IsDocumentedBy",
         "resource_type": "Preprint", "preprint": True}]
    access = datasets.ARCHIVES["ebrains"]["access"].format(**t)
    assert f"/public/datasets/{KG_A2}/<file>" in access and "{" not in access
    json.dumps(t)


def test_a_title_survives_a_dropped_request_and_a_missing_one_is_blank(monkeypatch):
    calls = []

    def get(url):
        calls.append(url)
        if "missing" in url:
            raise tool.urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if len(calls) == 1:
            raise tool.urllib.error.URLError("dropped")
        return {"message": {"title": ["A <i>paper</i>"], "type": "journal-article"}}

    monkeypatch.setattr(tool, "get", get)
    monkeypatch.setattr(tool.time, "sleep", lambda s: None)
    assert tool.title_of("10.1000/found") == ("A paper", False) and len(calls) == 2
    assert tool.title_of("10.64898/missing") == ("", True) and len(calls) == 3
