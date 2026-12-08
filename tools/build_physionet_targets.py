"""Build targets/physionet.json, the registry's list of PhysioNet datasets, from their slugs.

    python tools/build_physionet_targets.py osv=10.3389/fphys.2017.00555 sleep-accel/1.0.0=10.1093/sleep/zsz180 \
        https://physionet.org/content/plantar/1.0.0/=10.1371/journal.pone.0195309 [--out targets/physionet.json]

PhysioNet holds software, challenges and models as well as data, and many of its databases are a resource with no
single paper, so the list is chosen, not crawled. Give each dataset as its slug, optionally with /<version>, or as
its page (physionet.org/content/<slug>/<version>/), followed by =<paper DOI>. PhysioNet's API names no paper, and a
project's page gives its papers only as prose, so the paper is always given: the research paper that reports
findings from the data, not PhysioNet's own citation and not only a data descriptor. Without a version the builder
pins the latest.

Only open-access projects become targets. The builder refuses a project whose access policy is not "Open"
(restricted, credentialed or contributor-review), or that has a data use agreement to sign, because reading it
takes an account, training or a signature that an agent's commands cannot hold (docs/archives/physionet.md).

For each, the builder reads PhysioNet's list of published projects (one request, no account): the title, abstract,
license, topics, access policy, and the DOI of every version. A published version's files do not change, so the
version number pins it, and published_version is the version. Every file comes from the version's SHA256SUMS.txt,
with its SHA-256, in the order of its path, and its size from the listing of the public bucket physionet-open, or, for a project the bucket
does not hold, from a HEAD request. The SHA-256 of SHA256SUMS.txt itself is recorded under checksums. Papers are
titled from Crossref. --verify downloads every file of at most --verify-mb megabytes and checks it against its
SHA-256, and fails on a mismatch.

A dataset is named by its slug (PHYSIONET:osv, folder physionet-osv).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from roots import REGISTRY  # noqa: E402

ROOT = REGISTRY   # the records (tools/roots.py)
SITE = "https://physionet.org"
API = f"{SITE}/api/v1/project/published/"
BUCKET = "https://physionet-open.s3.amazonaws.com"
SLUG = r"[a-z0-9][a-z0-9-]*"
VERSION = r"[0-9][0-9.]*"


def fetch(url: str, method: str = "GET"):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "build_physionet_targets"})
    return urllib.request.urlopen(req, timeout=300)


def get(url: str) -> dict | list:
    with fetch(url) as r:
        return json.load(r)


def title_of(doi: str) -> tuple[str, bool]:
    """The work's title, and whether Crossref calls it a preprint; ("", False) for a DOI Crossref does not hold."""
    try:
        work = get(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}")["message"]
    except Exception:
        return "", False
    title = re.sub(r"<[^>]+>", "", (work.get("title") or [""])[0])
    return " ".join(html.unescape(title).split()), work.get("type") == "posted-content"


def clean_doi(text: str | None) -> str:
    text = (text or "").strip().lower()
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", text)


def parse(spec: str) -> tuple[str, str, str]:
    """A slug, a version or "" (the latest), and a paper DOI or "", from one argument."""
    found_paper = re.fullmatch(r"(.+?)=((?:https?://(?:dx\.)?doi\.org/)?10\.\S+)", spec.strip(), re.I)
    item, paper = found_paper.groups() if found_paper else (spec.strip(), "")
    item = item.strip()
    found = (re.fullmatch(rf"(?:physionet:)?({SLUG})(?:/({VERSION}))?/?", item, re.I)
             or re.search(rf"physionet\.org/(?:content|files)/({SLUG})(?:/({VERSION}))?(?:[/?#]|$)", item, re.I))
    if not found:
        raise SystemExit(f"error: not a PhysioNet slug, slug/version or page: {item!r}")
    return found.group(1).lower(), found.group(2) or "", clean_doi(paper)


def kind_of(name: str) -> str:
    base = name.rsplit("/", 1)[-1].lower()
    ext = base.rsplit(".", 1)[-1] if "." in base else ""
    return {"hea": "WFDB", "dat": "WFDB", "atr": "WFDB", "qrs": "WFDB", "ecg": "WFDB", "edf": "EDF", "csv": "CSV",
            "tsv": "TSV", "txt": "text", "md": "Markdown", "xlsx": "Excel", "xls": "Excel", "zip": "zip",
            "pdf": "PDF", "mat": "MATLAB", "m": "MATLAB script", "py": "Python", "r": "R script", "json": "JSON",
            "h5": "HDF5", "hdf5": "HDF5", "npy": "NumPy", "npz": "NumPy", "gz": "gzip", "tar": "tar",
            "wav": "WAV", "dcm": "DICOM", "png": "PNG", "jpg": "JPEG"}.get(ext, ext or "no extension")


def checksums(text: str) -> list[tuple[str, str]]:
    """(path, SHA-256) for each line of a SHA256SUMS.txt: "<sha256> <path>", as sha256sum writes it."""
    out = []
    for line in text.splitlines():
        found = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line.strip())
        if found:
            out.append((found.group(2), found.group(1).lower()))
        elif line.strip():
            raise SystemExit(f"error: a line of SHA256SUMS.txt that is not a checksum: {line[:80]!r}")
    return out


def bucket_sizes(slug: str, version: str) -> dict[str, int]:
    """Each file's size from the listing of the public bucket, by path; {} for a project the bucket does not hold."""
    prefix, sizes, token = f"{slug}/{version}/", {}, ""
    ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
    while True:
        query = {"list-type": "2", "prefix": prefix, **({"continuation-token": token} if token else {})}
        try:
            with fetch(f"{BUCKET}/?{urllib.parse.urlencode(query)}") as r:
                page = ET.fromstring(r.read())
        except urllib.error.HTTPError:
            return {}
        for item in page.findall("s3:Contents", ns):
            sizes[item.findtext("s3:Key", namespaces=ns)[len(prefix):]] = int(item.findtext("s3:Size", namespaces=ns))
        token = page.findtext("s3:NextContinuationToken", namespaces=ns) or ""
        if not token:
            return sizes


def file_url(slug: str, version: str, path: str) -> str:
    return f"{SITE}/files/{slug}/{version}/{urllib.parse.quote(path)}"


def head_size(slug: str, version: str, path: str) -> int | None:
    with fetch(file_url(slug, version, path), method="HEAD") as r:
        length = r.headers.get("Content-Length")
    return int(length) if length is not None else None


def refuse(project: dict) -> str:
    """Why a project cannot be a target, or "" for an open one."""
    if project.get("access_policy") != "Open":
        return f'its access policy is {project.get("access_policy")!r}, not "Open"'
    if project.get("dua"):
        return "it has a data use agreement to sign"
    return ""


def target(spec: str, published: list[dict], verify_mb: float | None = None) -> dict:
    slug, version, paper = parse(spec)
    versions = sorted((p for p in published if p["slug"] == slug), key=lambda p: p["publish_date"])
    if not versions:
        raise SystemExit(f"error: PHYSIONET:{slug} is not a published project")
    project = next((p for p in versions if p["version"] == version), None) if version else \
        next((p for p in versions if p.get("is_latest_version")), versions[-1])
    if project is None:
        raise SystemExit(f"error: PHYSIONET:{slug} has no version {version}; it has "
                         f"{', '.join(p['version'] for p in versions)}")
    why = refuse(project)
    if why:
        raise SystemExit(f"error: PHYSIONET:{slug} is not open access ({why}); only open projects are targets")
    version = project["version"]
    sums_url = file_url(slug, version, "SHA256SUMS.txt")
    with fetch(sums_url) as r:
        sums = r.read()
    listed = checksums(sums.decode())
    sizes = bucket_sizes(slug, version)
    files = [{"path": path, "size": sizes[path] if path in sizes else head_size(slug, version, path), "sha256": sha}
             for path, sha in sorted(listed)]
    if verify_mb is not None:
        for f in files:
            if f["size"] is not None and f["size"] <= verify_mb * 1e6:
                with fetch(file_url(slug, version, f["path"])) as r:
                    found = hashlib.sha256(r.read()).hexdigest()
                if found != f["sha256"]:
                    raise SystemExit(f"error: PHYSIONET:{slug} {f['path']}: SHA-256 {found}, not the listed {f['sha256']}")
    title, preprint = title_of(paper) if paper else ("", False)
    core = (project.get("core_doi") or "").lower()
    names = [f["path"].rsplit("/", 1)[-1].lower() for f in files]
    return {
        "id": slug,
        "name": " ".join(project["title"].split()),
        "url": f"{SITE}/content/{slug}/{version}/",
        "doi": (project.get("version_doi") or "").lower(),
        "published_version": version,
        "core_doi": core,
        "versions": [p["version"] for p in versions],
        "version_dois": list(dict.fromkeys(d for d in [core, *((p.get("version_doi") or "").lower() for p in versions)] if d)),
        "resource_type": project.get("resource_type"),
        "access_policy": project.get("access_policy"),
        "dua": project.get("dua"),
        "published": project.get("publish_date"),
        "license": (project.get("license") or {}).get("name"),
        "description": " ".join(html.unescape(re.sub(r"<[^>]+>", " ", project.get("abstract") or "")).split()),
        "asset_count": len(files),
        "size_gb": round(sum(f["size"] or 0 for f in files) / 1e9, 4),
        "data_standards": sorted({kind_of(f["path"]) for f in files} - {"Markdown"}),
        "checksums": {"url": sums_url, "sha256": hashlib.sha256(sums).hexdigest()},
        "files": files,
        "readme": any(n.startswith("readme") for n in names),
        "code": [],
        "species": [],
        "approaches": [],
        "keywords": sorted(project.get("topics") or []),
        "papers": [{"doi": paper, "title": title, "relation": "given",
                    "resource_type": "Preprint" if preprint else "JournalArticle", "preprint": preprint}] if paper else [],
        "catalystneuro": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("items", nargs="+", help="<slug>[/<version>] or its page, then =<paper DOI>")
    parser.add_argument("--out", type=Path, default=ROOT / "targets" / "physionet.json")
    parser.add_argument("--note", default="Open-access PhysioNet projects chosen by hand, each with the research "
                                          "paper that reports findings from its data.")
    parser.add_argument("--verify", action="store_true", help="download the smaller files and check their SHA-256")
    parser.add_argument("--verify-mb", type=float, default=50, help="the largest file --verify downloads, in MB")
    args = parser.parse_args()
    published = get(API)
    targets = [target(s, published, args.verify_mb if args.verify else None) for s in args.items]
    for t in targets:
        if t["resource_type"] != "Database":
            print(f"warning: PHYSIONET:{t['id']} is a {t['resource_type']}, not a database", file=sys.stderr)
        if not t["papers"]:
            print(f"warning: PHYSIONET:{t['id']} names no paper; give one as <slug>=<paper DOI>", file=sys.stderr)
        elif not t["papers"][0]["title"]:
            print(f"warning: PHYSIONET:{t['id']}: Crossref has no title for {t['papers'][0]['doi']}", file=sys.stderr)
    out = {"schema_version": 1, "archive": "physionet",
           "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "source": f"{API} and each version's SHA256SUMS.txt, chosen by hand (tools/build_physionet_targets.py)",
           "note": args.note,
           "counts": {"with_a_paper": sum(1 for t in targets if t["papers"])}, "targets": targets}
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(targets)} targets to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
