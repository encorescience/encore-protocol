"""Build targets/ebrains.json, the registry's list of EBRAINS datasets, from DataCite and a list of choices.

    python tools/build_ebrains_targets.py [--choices targets/ebrains_choices.yaml] [--out targets/ebrains.json]
    python tools/build_ebrains_targets.py --candidates candidates.json

EBRAINS mints a DOI under the prefix 10.25493 for every dataset version in its Knowledge Graph, and DataCite's
public API lists them all, though the Knowledge Graph's own search needs an account. The builder reads every
10.25493 DOI from DataCite and keeps the candidates:

- a Dataset (DataCite's resourceTypeGeneral), not a model or software;
- that names a paper: a DOI outside 10.25493 among its related identifiers (relationType IsDocumentedBy) or among
  the publications of its Knowledge Graph record;
- whose files the EBRAINS data proxy lists without an account
  (https://data-proxy.ebrains.eu/api/v1/public/datasets/<kg_id>); most datasets need a login to read, and an
  agent's commands cannot hold one (docs/archives/ebrains.md);
- one version per dataset: each version has its own DOI and Knowledge Graph id, and the versions of a dataset share
  the id of its overview in the Knowledge Graph. The builder keeps the newest version that the data proxy serves.

A DataCite record's url is the version's page, https://search.kg.ebrains.eu/instances/<kg_id>, which gives its
Knowledge Graph id. The page's public record (https://search.kg.ebrains.eu/api/groups/public/documents/<kg_id>,
no account) gives the version's name, its other versions, its species, approaches and techniques, its publications
and its data descriptor.

Many candidates are reference atlases and maps with no findings an agent could test, so the list is chosen from the
candidates, not taken whole. --choices names a YAML file with the datasets to include, by DOI, each under the group
it was chosen for, and the groups left out, each with why (the registry keeps it as targets/ebrains_choices.yaml).
A chosen DOI may be any version of a dataset: an older version is kept when its paper used it. keep names targets
of the current list that are copied unchanged. --candidates writes every candidate, for choosing, and stops. The
builder warns of a candidate that the choices neither include nor leave out, as new datasets appear.

Papers are titled from Crossref. A dataset is named by its DOI's suffix (EBRAINS:Q0FG-1X8, folder
ebrains-q0fg-1x8); EBRAINS DOIs ignore case.
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from roots import REGISTRY  # noqa: E402

ROOT = REGISTRY   # the records (tools/roots.py)
DATACITE = "https://api.datacite.org/dois?prefix=10.25493&page[size]=1000&page[cursor]=1"
KG = "https://search.kg.ebrains.eu"
PROXY = "https://data-proxy.ebrains.eu/api/v1/public/datasets"
PREFIX = "10.25493/"
DOI = re.compile(r"\b10\.\d{4,9}/[^\s\]\[<>\"';,]+", re.I)
# Preprint servers: bioRxiv and medRxiv (10.1101, and 10.64898 since 2025), Research Square, SSRN, Preprints.org, arXiv.
PREPRINTS = ("10.1101/", "10.64898/", "10.21203/", "10.2139/", "10.20944/", "10.48550/")
FILES_LISTED = 500   # a dataset with more files lists none of them, only their count and size
WORKERS = 8


def fetch(url: str):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "build_ebrains_targets"})
    return urllib.request.urlopen(req, timeout=120)


def get(url: str) -> dict:
    with fetch(url) as r:
        return json.load(r)


def clean_doi(text: str | None) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text)
    return text.rstrip(".)")


def suffix(doi: str) -> str:
    """A dataset's id: its DOI's suffix, in lower case (10.25493/Q0FG-1X8 is q0fg-1x8)."""
    return clean_doi(doi).removeprefix(PREFIX)


def datacite_records(url: str = DATACITE) -> list[dict]:
    """Every DOI under 10.25493, following DataCite's cursor."""
    out = []
    while url:
        page = get(url)
        out += page["data"]
        url = (page.get("links") or {}).get("next")
    return out


def kg_id_of(record: dict) -> str:
    """The Knowledge Graph id in a DataCite record's url (https://search.kg.ebrains.eu/instances/<kg_id>)."""
    found = re.search(r"/instances/(?:Dataset/)?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                      record["attributes"].get("url") or "")
    return found.group(1) if found else ""


def datacite_papers(record: dict) -> list[str]:
    """The paper DOIs a DataCite record names: related DOIs outside 10.25493."""
    out = []
    for r in record["attributes"].get("relatedIdentifiers") or []:
        if (r.get("relatedIdentifierType") or "").upper() == "DOI":
            doi = clean_doi(r.get("relatedIdentifier"))
            if doi.startswith("10.") and not doi.startswith(PREFIX):
                out.append(doi)
    return list(dict.fromkeys(out))


def is_dataset(record: dict) -> bool:
    return (record["attributes"].get("types") or {}).get("resourceTypeGeneral") == "Dataset"


def values(fields: dict, key: str) -> list[str]:
    """The values of a field of a Knowledge Graph record: a list of {"value": ...}, or one."""
    found = fields.get(key) or []
    found = found if isinstance(found, list) else [found]
    return [" ".join(str(f["value"]).split()) for f in found if isinstance(f, dict) and f.get("value")]


def kg_papers(fields: dict) -> list[str]:
    """The paper DOIs in a Knowledge Graph record's publications (each a citation with "[DOI: ...]")."""
    out = []
    for text in values(fields, "publications"):
        out += [clean_doi(d) for d in DOI.findall(text)]
    return [d for d in dict.fromkeys(out) if not d.startswith(PREFIX)]


def kg_record(kg_id: str) -> dict:
    """The public record of a dataset version in the Knowledge Graph, or {} when it has none."""
    try:
        return get(f"{KG}/api/groups/public/documents/{kg_id}")
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError):
        return {}


def overview_of(kg: dict) -> str:
    """The id of the dataset a version belongs to: its overview among its other versions, or "" without one."""
    for other in (kg.get("fields") or {}).get("otherVersions") or []:
        version = (other.get("children") or {}).get("version") or {}
        if version.get("value") == "Overview" and version.get("reference"):
            return version["reference"]
    return ""


def proxy_files(kg_id: str) -> list[dict] | None:
    """Every file the data proxy lists for a version without an account, or None when it needs one."""
    files, marker = [], ""
    while True:
        query = {"limit": 500, **({"marker": marker} if marker else {})}
        try:
            page = get(f"{PROXY}/{kg_id}?{urllib.parse.urlencode(query)}")
        except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError):
            return None
        objects = page.get("objects") or []
        files += [o for o in objects if o.get("name") and not o["name"].endswith("/")]
        if len(objects) < 500 or objects[-1]["name"] == marker:
            return files
        marker = objects[-1]["name"]


def kind_of(name: str) -> str:
    base = name.rsplit("/", 1)[-1].lower()
    if base.endswith(".nii.gz"):
        return "NIfTI"
    ext = base.rsplit(".", 1)[-1] if "." in base else ""
    return {"mat": "MATLAB", "m": "MATLAB script", "nwb": "NWB", "h5": "HDF5", "hdf5": "HDF5", "nii": "NIfTI",
            "csv": "CSV", "tsv": "TSV", "txt": "text", "xlsx": "Excel", "xls": "Excel", "json": "JSON", "zip": "zip",
            "pdf": "PDF", "py": "Python", "ipynb": "Jupyter", "r": "R script", "npy": "NumPy", "npz": "NumPy",
            "edf": "EDF", "bdf": "BDF", "set": "EEGLAB", "fdt": "EEGLAB", "vhdr": "BrainVision", "fif": "FIF",
            "abf": "ABF", "smr": "Spike2", "smrx": "Spike2", "nev": "Blackrock", "ns5": "Blackrock", "ns6": "Blackrock",
            "plx": "Plexon", "pl2": "Plexon", "dat": "binary", "bin": "binary", "tif": "TIFF", "tiff": "TIFF",
            "png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "svg": "SVG", "gz": "gzip", "tar": "tar", "7z": "7z",
            "swc": "SWC", "asc": "Neurolucida", "dat2": "binary", "pkl": "pickle", "pickle": "pickle",
            "avi": "video", "mp4": "video", "xml": "XML", "yaml": "YAML", "yml": "YAML", "dcm": "DICOM",
            "gii": "GIfTI", "mgz": "FreeSurfer", "nrrd": "NRRD", "obj": "OBJ", "stl": "STL", "parquet": "Parquet",
            "md": "Markdown", "docx": "Word", "doc": "Word", "ibw": "Igor", "pxp": "Igor", "wcp": "WinWCP",
            "dax": "binary", "rhd": "Intan", "rhs": "Intan", "continuous": "Open Ephys", "kwik": "Kwik",
            "ncs": "Neuralynx", "nse": "Neuralynx", "ntt": "Neuralynx", "nvt": "Neuralynx", "sev": "TDT",
            "tev": "TDT", "tsq": "TDT", "eeg": "binary", "vmrk": "BrainVision"}.get(ext, ext or "no extension")


def title_of(doi: str) -> tuple[str, bool]:
    """The work's title, and whether Crossref calls it a preprint; ("", False) for a DOI Crossref does not hold."""
    for attempt in range(4):
        try:
            work = get(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}")["message"]
            break
        except urllib.error.HTTPError as e:
            if e.code == 404 or attempt == 3:
                return "", doi.startswith(PREPRINTS)
        except Exception:
            if attempt == 3:
                return "", doi.startswith(PREPRINTS)
        time.sleep(2 ** attempt)   # Crossref drops requests now and then; a dropped one is not a missing title
    title = re.sub(r"<[^>]+>", "", (work.get("title") or [""])[0])
    return " ".join(html.unescape(title).split()), work.get("type") == "posted-content" or doi.startswith(PREPRINTS)


def version_key(version: dict) -> tuple:
    """How new a version is: its release date, then its version name's numbers (v12.2 after v9.4)."""
    numbers = tuple(int(n) for n in re.findall(r"\d+", version.get("published_version") or ""))
    return version.get("released") or "", numbers


def candidate(record: dict, kg: dict, files: list[dict]) -> dict:
    """What the builder knows of one readable dataset version that names a paper."""
    fields, meta = kg.get("fields") or {}, kg.get("meta") or {}
    attrs = record["attributes"]
    title = (attrs.get("titles") or [{}])[0].get("title") or ""
    version = meta.get("version") or (re.search(r"\((v[^()]+)\)\s*$", title) or [None, ""])[1]
    # The species among the study targets, named in Latin (Rattus norvegicus); the others are cells and regions.
    species = [v for v in values(fields, "studyTargets") if re.fullmatch(r"[A-Z][a-z]+ [a-z]+(?: [a-z]+)?", v)]
    return {
        "doi": attrs["doi"].upper(),
        "kg_id": kg_id_of(record),
        "overview": overview_of(kg),
        "name": " ".join((meta.get("name") or re.sub(r"\s*\(v[^()]+\)\s*$", "", title)).split()),
        "published_version": version,
        "released": values(fields, "releasedAt")[0] if values(fields, "releasedAt") else attrs.get("publicationYear"),
        "papers": list(dict.fromkeys(kg_papers(fields) + datacite_papers(record))),
        "species": sorted(set(species)),
        "approaches": values(fields, "experimentalApproach"),
        "techniques": values(fields, "technique"),
        "keywords": values(fields, "keywords"),
        "preparation": values(fields, "preparation"),
        "brain_regions": values(fields, "studiedBrainRegion"),
        "description": " ".join((values(fields, "description") or [""])[0].split()) or " ".join(
            ((attrs.get("descriptions") or [{}])[0].get("description") or "").split()),
        "license": values(fields, "license_info")[0] if values(fields, "license_info") else "",
        "data_descriptor": ((fields.get("dataDescriptor") or {}).get("url") or "").replace("?inline=true", ""),
        "files": [{"path": f["name"], "size": f.get("bytes"), "etag": f.get("hash")} for f in files],
    }


def candidates(records: list[dict], workers: int = WORKERS) -> list[dict]:
    """The readable versions of datasets that name a paper, one per dataset: the newest the data proxy serves,
    with the DOIs of the dataset's other readable versions under versions."""
    def look(record):
        kg_id = kg_id_of(record)
        if not kg_id:
            return None
        kg = kg_record(kg_id)
        if not (datacite_papers(record) or kg_papers((kg.get("fields") or {}))):
            return None
        files = proxy_files(kg_id)
        return candidate(record, kg, files) if files else None

    with ThreadPoolExecutor(workers) as pool:
        found = [c for c in pool.map(look, [r for r in records if is_dataset(r)]) if c]
    return one_per_dataset(found)


def one_per_dataset(found: list[dict]) -> list[dict]:
    """The newest version of each dataset (versions share an overview id, or, without one, a name), with every
    version's DOI, newest first, under versions; the versions' papers are pooled."""
    groups: dict[str, list[dict]] = {}
    for c in found:
        groups.setdefault(c["overview"] or f'name:{c["name"].lower()}', []).append(c)
    out = []
    for versions in groups.values():
        versions.sort(key=version_key, reverse=True)
        for i, chosen in enumerate(versions):
            out.append({**chosen, "versions": [v["doi"] for v in versions], "latest": i == 0,
                        "papers": list(dict.fromkeys(chosen["papers"] + [p for v in versions for p in v["papers"]]))})
    # Each version stays a candidate, so that the choices can pin an older one; one_per_dataset marks the newest.
    return sorted(out, key=lambda c: (c["name"].lower(), not c["latest"]))


def target(c: dict, titles: dict[str, tuple[str, bool]]) -> dict:
    files = c["files"]
    return {
        "id": suffix(c["doi"]),
        "kg_id": c["kg_id"],
        "name": c["name"],
        "url": f"{KG}/instances/{c['kg_id']}",
        "doi": c["doi"],
        "published_version": c["published_version"],
        "latest": c["latest"],
        "versions": c["versions"],
        "released": c["released"],
        "license": c["license"],
        "description": c["description"],
        "data_descriptor": c["data_descriptor"],
        "asset_count": len(files),
        "size_gb": round(sum(f["size"] or 0 for f in files) / 1e9, 4),
        "data_standards": sorted({kind_of(f["path"]) for f in files} - {"PDF", "Markdown", "text"}),
        "files": files if len(files) <= FILES_LISTED else [],
        "species": c["species"],
        "approaches": c["approaches"],
        "techniques": c["techniques"],
        "keywords": c["keywords"],
        "brain_regions": c["brain_regions"],
        "papers": [{"doi": d, "title": titles[d][0], "relation": "IsDocumentedBy",
                    "resource_type": "Preprint" if titles[d][1] else "JournalArticle", "preprint": titles[d][1]}
                   for d in c["papers"]],
        "catalystneuro": [],
    }


def read_choices(path: Path) -> dict:
    """The choices: include (group: [DOI or {doi, papers}...]), exclude (group: {why, dois}) and keep (ids)."""
    data = yaml.safe_load(path.read_text()) or {}
    include = {}
    for group, items in (data.get("include") or {}).items():
        for item in items or []:
            item = item if isinstance(item, dict) else {"doi": item}
            include[suffix(item["doi"])] = {"group": group, "papers": [clean_doi(p) for p in item.get("papers") or []]}
    exclude = {}
    for group, body in (data.get("exclude") or {}).items():
        if not (body or {}).get("why"):
            raise SystemExit(f"error: the excluded group {group!r} says no why")
        for doi in body.get("dois") or []:
            exclude[suffix(doi)] = group
    both = sorted(set(include) & set(exclude))
    if both:
        raise SystemExit(f"error: both included and left out: {', '.join(both)}")
    return {"include": include, "exclude": exclude, "keep": [suffix(k) for k in data.get("keep") or []],
            "note": data.get("note") or ""}


def choose(found: list[dict], choices: dict, kept: list[dict]) -> tuple[list[dict], list[str]]:
    """The chosen candidates, and warnings: chosen DOIs that are not candidates, candidates neither included nor
    left out, and a dataset chosen in two versions."""
    by_id = {suffix(c["doi"]): c for c in found}
    warnings, chosen = [], []
    for id_, how in choices["include"].items():
        if id_ in choices["keep"]:
            continue
        c = by_id.get(id_)
        if c is None:
            warnings.append(f"EBRAINS:{id_.upper()} is chosen but is not a candidate (not a readable dataset that names a paper)")
            continue
        if how["papers"]:
            c = {**c, "papers": how["papers"]}
        if not c["latest"]:
            warnings.append(f"EBRAINS:{id_.upper()} is an older version of {c['name']!r}, kept as chosen")
        chosen.append(c)
    groups = {}
    for c in chosen:
        groups.setdefault(c["overview"] or c["name"].lower(), []).append(c["doi"])
    warnings += [f"one dataset chosen in several versions: {', '.join(d)}" for d in groups.values() if len(d) > 1]
    named = set(choices["include"]) | set(choices["exclude"]) | set(choices["keep"])
    for c in found:
        siblings = {suffix(d) for d in c["versions"]}
        if c["latest"] and not siblings & named:
            warnings.append(f"EBRAINS:{suffix(c['doi']).upper()} ({c['name']}) is a candidate the choices do not name")
    missing = set(choices["keep"]) - {t["id"] for t in kept}
    warnings += [f"EBRAINS:{k.upper()} is to be kept but is not in the current list" for k in sorted(missing)]
    return chosen, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--choices", type=Path, default=ROOT / "targets" / "ebrains_choices.yaml")
    parser.add_argument("--out", type=Path, default=ROOT / "targets" / "ebrains.json")
    parser.add_argument("--candidates", type=Path, help="write every candidate to this file, for choosing, and stop")
    parser.add_argument("--workers", type=int, default=WORKERS, help="requests at a time")
    args = parser.parse_args()
    records = datacite_records()
    print(f"{len(records)} DOIs under {PREFIX} in DataCite", file=sys.stderr)
    found = candidates(records, args.workers)
    print(f"{sum(c['latest'] for c in found)} datasets ({len(found)} versions) name a paper and are readable "
          "without an account", file=sys.stderr)
    if args.candidates:
        args.candidates.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
        print(f"wrote {len(found)} candidates to {args.candidates}", file=sys.stderr)
        return 0
    choices = read_choices(args.choices)
    current = json.loads(args.out.read_text())["targets"] if args.out.exists() else []
    kept = [t for t in current if t["id"] in choices["keep"]]
    chosen, warnings = choose(found, choices, kept)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    with ThreadPoolExecutor(args.workers) as pool:
        dois = list(dict.fromkeys(p for c in chosen for p in c["papers"]))
        titles = dict(zip(dois, pool.map(title_of, dois)))
    for d, (title, _) in titles.items():
        if not title:
            print(f"warning: Crossref has no title for {d}", file=sys.stderr)
    targets = kept + sorted((target(c, titles) for c in chosen), key=lambda t: t["id"])
    groups = {}
    for id_, how in choices["include"].items():
        groups[how["group"]] = groups.get(how["group"], 0) + (id_ in {t["id"] for t in targets})
    out = {"schema_version": 1, "archive": "ebrains",
           "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "source": (f"{DATACITE.split('?')[0]} (prefix {PREFIX.rstrip('/')}), {KG}/api/groups/public/documents/<kg_id> "
                      f"and {PROXY}/<kg_id>, chosen in {args.choices.name} (tools/build_ebrains_targets.py)"),
           "note": choices["note"],
           "counts": {"with_a_paper": sum(1 for t in targets if t["papers"]), **groups}, "targets": targets}
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(targets)} targets to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
