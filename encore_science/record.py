"""The record at the end of `encore check`: record.json, which says in a form a program can read what was checked
(the paper file and the dataset, by their hashes), with what (the protocol, the model, this tool), what came of each
claim and what the run found (schemas/record.schema.json). report.md says the same for a person.

A check someone runs for themselves is a personal run: its record stays on their machine and is registered nowhere.
A personal run's record is never registered afterwards. A registered run is registered when it starts.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from . import __version__
from .report import ORDER, claims_files, latest_attempt
from .run import sha256_file

SCHEMA = "encore-record/1"
# What a finding is about when its record does not say (docs/protocol.md).
ABOUT_PAPER = {"methods_unavailable", "code_mismatch", "paper_inconsistency"}


def finding_id(kind: str, statement: str) -> str:
    """A finding's id in the record: the same for the same kind and words, whatever its place in the list, so that a
    response to it stays with it."""
    return "f-" + hashlib.sha256(f"{kind}\n{' '.join(statement.split())}".encode()).hexdigest()[:12]


def paper_of(registry: Path, state: dict) -> dict:
    """The paper as it was given. A run prepared by an earlier version did not hash the file: the PDF it copied is
    hashed then, and a text file, which was stored with a header, has no hash."""
    sha, name = state.get("paper_sha256"), state.get("paper_file")
    if sha is None:
        copied = registry / "paper" / f"{state['doi'].replace('/', '-')}.pdf"
        if copied.is_file():
            sha, name = sha256_file(copied), name or copied.name
    return {"doi": state["doi"], "title": state["title"], "file": name, "sha256": sha}


def record_of(out: Path, registry: Path, state: dict) -> dict:
    key = state.get("key") or state["folder"]
    attempt = latest_attempt(registry, key)
    outcomes = (attempt or {}).get("outcomes") or []
    counts = Counter(o["outcome"] for o in outcomes)
    findings = []
    for f in (attempt or {}).get("findings") or []:
        about = f.get("about") or ("paper" if f["kind"] in ABOUT_PAPER else "data")
        findings.append({"id": finding_id(f["kind"], f["statement"]), "kind": f["kind"], "about": about,
                         "severity": f.get("severity"), "statement": f["statement"], "response": None})
    files = {}
    report = out / "report.md"
    if report.is_file():
        files["report.md"] = sha256_file(report)
    for path in claims_files(registry, key):
        files[path.relative_to(out).as_posix() if path.is_relative_to(out) else path.name] = sha256_file(path)
    if attempt:
        path = registry / "attempts" / f"{attempt['id']}.yaml"
        if path.is_file():
            files[path.relative_to(out).as_posix() if path.is_relative_to(out) else path.name] = sha256_file(path)
    d = state["dataset"]
    return {
        "schema": SCHEMA,
        "run": {"kind": "personal", "mode": state["mode"], "started": state.get("started"),
                "finished": state.get("finished"),
                "roles": [{"role": role, "status": r.get("status"), "started": r.get("started"),
                           "finished": r.get("finished")} for role, r in state["roles"].items()]},
        "registration": None,
        "tool": {"name": "encore-science", "version": __version__},
        "protocol": {"version": state["protocol"], "ref": state.get("protocol_ref")},
        "registry": {"commit": state.get("registry_commit")},
        "model": state["model"],
        "paper": paper_of(registry, state),
        "dataset": {"archive": d.get("archive"), "id": d.get("id"), "location": d["location"],
                    "version": d.get("version") or None, "fingerprint": d.get("fingerprint") or None},
        "code": [],
        "attempt": attempt["id"] if attempt else None,
        "outcomes": {k: counts[k] for k in ORDER},
        "claims": [{"id": o["claim"], "outcome": o["outcome"], "blocked_by": o.get("blocked_by")} for o in outcomes],
        "findings": findings,
        "files": files,
    }


def write_record(out: Path, registry: Path, state: dict) -> Path:
    path = out / "record.json"
    path.write_text(json.dumps(record_of(out, registry, state), indent=1) + "\n")
    return path
