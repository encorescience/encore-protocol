"""Write papers/manifest.yaml: for each target's papers, whether the paper store has the full text.

    python tools/papers_manifest.py STORE        # STORE: a checkout of encorescience/registry-papers

The store is private; the manifest is public and holds none of the text, only where each text
came from and what is missing (docs/pipeline.md). A target's papers are those its archive's metadata
names (the lists in targets/, tools/datasets.py), corrected by hand in papers/triage.yaml, and the paper of each of
its claims files.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datasets  # noqa: E402

from roots import REGISTRY  # noqa: E402

ROOT = REGISTRY   # the records (tools/roots.py)


def clean_doi(doi: str) -> str:
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip().lower())
    doi = re.sub(r"[?#].*$", "", doi)
    doi = re.sub(r"\.(full|short|abstract)$", "", doi).rstrip(".)")
    # eLife: a figure's DOI (.001) or a reviewed preprint's version (.1, .2) names the article.
    doi = re.sub(r"(elife\.[0-9]+)\.[0-9]{1,3}$", r"\1", doi)
    return re.sub(r"(10\.(1101|64898)/[0-9.]+)v[0-9]+$", r"\1", doi)


def slug(doi: str) -> str:
    return doi.replace("/", "-")


def header(path: Path) -> dict:
    out = {}
    for line in path.read_text(errors="replace").splitlines()[:8]:
        if line.startswith("-----"):
            break
        key, _, value = line.partition(": ")
        out[key.lower()] = value
    return out


def target_papers() -> dict[str, list[str]]:
    triage = (yaml.safe_load((ROOT / "papers" / "triage.yaml").read_text()) or {}).get("targets", {})
    papers: dict[str, list[str]] = {}
    for t in datasets.targets():
        papers[t["folder"]] = [clean_doi(p["doi"]) for p in t.get("papers") or []]
    # The paper a dataset's claims were read from, which the paper store holds under the dataset's folder: a paper's
    # own claims file (claims/<paper>.yaml) for each of its datasets, and one from before the cutover to
    # paper-first records (claims/<paper>/<folder>.yaml) for its folder's.
    import paper_records
    for path in sorted((ROOT / "claims").glob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        if data.get("paper"):
            for d in paper_records.datasets_of(path.stem):
                papers.setdefault(d["folder"], []).append(clean_doi(data["paper"]))
    for path in sorted((ROOT / "claims").glob("*/*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        if data.get("paper"):
            papers.setdefault(path.stem, []).append(clean_doi(data["paper"]))
    # A paper listed for datasets (papers/datasets/<key>.yaml; one that reuses a dataset, say) that none of its
    # datasets' lists has: under its first dataset's folder, where a text supplied for it is stored.
    for body in paper_records.listed().values():
        doi = clean_doi(str(body.get("paper") or ""))
        folders = [d["folder"] for d in body.get("datasets") or []]
        if doi and folders and not any(doi in papers.get(f, []) for f in folders):
            papers.setdefault(folders[0], []).append(doi)
    for d, fix in triage.items():
        drop = {clean_doi(x) for x in fix.get("not_papers", {})}
        papers[d] = [p for p in papers.get(d, []) if p not in drop] + [clean_doi(x) for x in fix.get("papers", {})]
    return {d: list(dict.fromkeys(ps)) for d, ps in papers.items()}


def manifest(store: Path) -> dict:
    triage = (yaml.safe_load((ROOT / "papers" / "triage.yaml").read_text()) or {}).get("targets", {})
    out = {}
    for d, dois in sorted(target_papers().items()):
        unavailable = {clean_doi(k): v for k, v in triage.get(d, {}).get("unavailable", {}).items()}
        rows = []
        for doi in dois:
            text = store / d / f"{slug(doi)}.txt"
            if not text.is_file():
                # The store names a text by the DOI as its record gives it. clean_doi drops an eLife version
                # (10.7554/elife.107990.1 names the article), so the text of a paper listed by a version is under
                # the longer name: okuno-2025 was reported missing with its text in the store (2026-11-11).
                versions = sorted(store.joinpath(d).glob(f"{slug(doi)}.[0-9].txt")
                                  ) + sorted(store.joinpath(d).glob(f"{slug(doi)}.[0-9][0-9].txt"))
                text = versions[-1] if versions else text
            if text.is_file():
                h = header(text)
                row = {"doi": doi, "status": "stored", "version": h.get("version"), "source": h.get("source"),
                       "pdf": text.with_suffix(".pdf").is_file(),
                       "supplements": len([f for f in store.joinpath(d).glob(f"{slug(doi)}.supp*")
                                            if f.suffix in (".pdf", ".docx", ".doc")])}
            elif doi in unavailable:
                row = {"doi": doi, "status": "unavailable", "note": unavailable[doi]}
            else:
                row = {"doi": doi, "status": "missing"}
            rows.append(row)
        out[d] = rows
    return out


def main() -> int:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    data = manifest(Path(sys.argv[1]))
    counts: dict[str, int] = {}
    for rows in data.values():
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
    path = ROOT / "papers" / "manifest.yaml"
    path.write_text("# Written by tools/papers_manifest.py from the private paper store; do not edit by hand.\n"
                    + yaml.safe_dump({"schema_version": 1, "targets": data}, sort_keys=False, width=100))
    print(path.relative_to(ROOT), ", ".join(f"{n} {k}" for k, n in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
