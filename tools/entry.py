"""Lock, check and run one entry. This is the whole local workflow for a deposit.

    python tools/entry.py lock  entries/<name>   # pin the environment
    python tools/entry.py check entries/<name>   # validate metadata and conventions
    python tools/entry.py check entries/*/       # the same for every entry, in one process
    python tools/entry.py run   entries/<name>   # execute every notebook from a clean environment
    python tools/entry.py all   entries/<name>   # check, then run
    python tools/entry.py handover entries/<name> # the verifier's package, from the executed copies

`lock` compiles the entry's requirements.in (direct dependencies only) into
requirements.lock.txt with every version pinned.

`check` validates entry.yaml, and the claims and attempt files that mention
the entry, against the schemas, and applies the conventions that keep a result
tied to the data:

- every notebook in the directory is listed in entry.yaml, and exists;
- notebooks are committed without outputs;
- the lock file is present and newer requirements are not left unlocked;
- each notebook, or a helper it imports, names the dataset the entry uses (its identifier and version);
- each notebook has a cell tagged `sanity` that prints what was loaded;
- no notebook or helper embeds a large literal array or an encoded image, or
  reads a figure from somewhere else.

`run` builds a fresh virtual environment from the lock file and executes each
notebook through a Jupyter kernel installed in that environment, in the entry
directory. The executed copies
go to --output-dir (default: executed/<name>/, which git ignores). A notebook
that takes longer than --max-minutes fails, even if it ran without error.
A run that passes leaves a stamp beside the executed copies (.clean-run.json):
a hash of everything the run read (`hash` prints it) and of each executed
copy. `run` asked again with nothing changed since reuses those copies and says
so, without executing anything. When only text changed (a notebook's markdown
cells, or the README), it puts the new text into those copies and keeps their
outputs, also without executing anything. --fresh executes all the same.

`handover` builds what a verifier is given in its first round
(docs/protocol.md): the executed notebooks with the conclusions removed (every
markdown cell that begins "**Result:" and everything from the "## Summary"
heading on), the helper modules and the claims files, in
executed/<name>/handover/. Run the entry first.

Requires `uv` on PATH, and `pyyaml`, `jsonschema` and `nbformat` to run this
script itself. The entry's own dependencies come only from its lock file.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import nbformat
import yaml
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from roots import PROTOCOL, REGISTRY  # noqa: E402

ROOT = REGISTRY   # the records (tools/roots.py)
PYTHON_VERSION = "3.13"
HARNESS = ["ipykernel", "nbconvert"]      # needed to execute, not part of the entry
STAMP = ".clean-run.json"                 # beside the executed copies: what they were made from (entry_hash)
RUN_VERSION = 1                           # raise when `run` changes in a way that changes what a run produces
REUSE_DAYS = 30                           # executed copies older than this are made again
MAX_LITERAL_NUMBERS = 200                 # more numbers than this in one literal is "embedded data"

EMBEDDED_IMAGE = re.compile(r"data:image/|iVBORw0KGgo|/9j/4AAQ")
READS_A_FIGURE = re.compile(r"""(imread|Image\.open|IPython\.display\.Image|display\.Image)\s*\(""")
LOCAL_PATH = re.compile(r"""["'](?:~/|/(?:Users|home|tmp|mnt|media|Volumes|data|scratch)/|[A-Za-z]:[\\/])""")
LONG_LITERAL = re.compile(r"[\[(]\s*(?:-?\d+\.?\d*(?:e-?\d+)?\s*,\s*){%d,}" % MAX_LITERAL_NUMBERS)


class Report:
    def __init__(self):
        self.errors: list[str] = []

    def error(self, where, message: str) -> None:
        self.errors.append(f"{where}: {message}")



def dataset_id(record: dict) -> str | None:
    """The identifier of the one dataset a claims file or attempt record is about, in its archive: None for a
    paper's own claims file (claims/<paper>.yaml) and for an attempt on several datasets."""
    if record.get("datasets"):
        return str(record["datasets"][0]["id"]) if len(record["datasets"]) == 1 else None
    found = (record.get("dataset") or {}).get("id")
    return str(found) if found is not None else None


def dataset_ids(record: dict) -> list[str]:
    """The identifiers of every dataset an attempt record used."""
    return [str(d["id"]) for d in record.get("datasets") or ([record["dataset"]] if record.get("dataset") else [])]


def claims_paths() -> list[Path]:
    """Every claims file: the papers' own (claims/<paper>.yaml), and the per-dataset ones from before the cutover
    to paper-first records (claims/<paper>/<folder>.yaml)."""
    return sorted((ROOT / "claims").glob("*.yaml")) + sorted((ROOT / "claims").glob("*/*.yaml"))


def claims_target(data: dict) -> tuple:
    """How a claims file is looked up: its paper, and its dataset for a per-dataset file."""
    return (data.get("paper"), str((data.get("dataset") or {}).get("id")) if data.get("dataset") else None)


def lookup(index: dict, attempt: dict):
    """The claims an attempt was tested on: the per-dataset file of its one dataset if there is one, else the
    paper's own."""
    one = dataset_id(attempt)
    if one is not None and (attempt.get("paper"), one) in index:
        return index[(attempt.get("paper"), one)]
    return index.get((attempt.get("paper"), None))

@functools.cache
def schema(name: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads((PROTOCOL / "schemas" / f"{name}.schema.json").read_text()))


# Every entry's check reads every claims file and attempt record, so each text is parsed and validated once
# per process (keyed by its contents, so a changed file is read again), with libyaml when PyYAML has it.
# Nothing here changes what it reads.
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


@functools.cache
def _parsed(text: str):
    try:
        return yaml.load(text, Loader=LOADER), None
    except yaml.YAMLError as e:
        return None, f"not valid YAML: {e}"


@functools.cache
def _schema_errors(text: str, schema_name: str) -> tuple[str, ...]:
    data, _ = _parsed(text)
    return tuple(f'{"/".join(str(p) for p in err.path) or "(top level)"}: {err.message}'
                 for err in sorted(schema(schema_name).iter_errors(_plain(data)), key=lambda e: list(e.path)))


def load(report: Report, path: Path):
    """The parsed file, or None after reporting that it is not valid YAML."""
    data, problem = _parsed(path.read_text())
    if problem:
        report.error(path.relative_to(ROOT), problem)
    return data


def validate(report: Report, path: Path, schema_name: str) -> dict | None:
    data = load(report, path)
    if data is None:
        return None
    for message in _schema_errors(path.read_text(), schema_name):
        report.error(path.relative_to(ROOT), message)
    return data if isinstance(data, dict) else None


def _plain(value):
    """YAML dates as strings, so JSON Schema's string formats apply."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def code_of(notebook_path: Path) -> str:
    nb = nbformat.read(notebook_path, as_version=4)
    return "\n".join(c.source for c in nb.cells if c.cell_type == "code")


# --- check --------------------------------------------------------------------

def check(entry_dir: Path) -> Report:
    report = Report()
    rel = entry_dir.relative_to(ROOT)
    entry = validate(report, entry_dir / "entry.yaml", "entry")
    if entry is None:
        return report
    if entry.get("name") != entry_dir.name:
        report.error(rel / "entry.yaml", f"name {entry.get('name')!r} must match the directory name")

    listed = [n["path"] for n in entry.get("notebooks", [])]
    present = sorted(p.name for p in entry_dir.glob("*.ipynb"))
    for name in sorted(set(present) - set(listed)):
        report.error(rel / name, "notebook is not listed in entry.yaml")
    for name in sorted(set(listed) - set(present)):
        report.error(rel / "entry.yaml", f"listed notebook {name!r} does not exist")
    helpers = entry.get("helpers", [])
    for name in helpers:
        if not (entry_dir / name).is_file():
            report.error(rel / "entry.yaml", f"listed helper {name!r} does not exist")

    requirements, lock = entry_dir / "requirements.in", entry_dir / "requirements.lock.txt"
    if not requirements.is_file():
        report.error(rel, "no requirements.in")
    elif not lock.is_file():
        report.error(rel, "no requirements.lock.txt; run `tools/entry.py lock`")
    else:
        locked_for = LOCK_VERSION.search(lock.read_text()[:2000])
        if entry.get("python") and locked_for and locked_for.group(1) != str(entry["python"]):
            report.error(rel / "requirements.lock.txt", f"locked for Python {locked_for.group(1)}, but entry.yaml "
                         f"says {entry['python']}; run `tools/entry.py lock`")
        pinned = {re.split(r"[=<>!~\[ ]", line, maxsplit=1)[0].lower().replace("_", "-")
                  for line in lock.read_text().splitlines() if line and not line.startswith((" ", "#"))}
        for line in requirements.read_text().splitlines():
            name = re.split(r"[=<>!~\[ ;]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")
            if name and not name.startswith("#") and name not in pinned:
                report.error(rel / "requirements.lock.txt", f"{name} is required but not locked; re-run lock")

    # Datasets are related as <archive>:<id>/<version> (docs/archives/<archive>.md); papers as doi:, entries as entry:.
    used = [r["id"].split(":", 1)[1].partition("/")
            for r in entry.get("related", []) if not r["id"].startswith(("doi:", "entry:"))]
    archives = {r["id"].split(":", 1)[1].partition("/")[0]: r["id"].split(":", 1)[0]
                for r in entry.get("related", []) if not r["id"].startswith(("doi:", "entry:"))}
    dandisets = [d for d, _, _ in used]
    versions = {d: v for d, _, v in used}
    if entry.get("type") in ("orientation", "reproduction"):
        if not dandisets:
            report.error(rel / "entry.yaml", "an orientation or reproduction entry must relate to a dataset")
        for d, v in versions.items():
            if not v:
                report.error(rel / "entry.yaml", f"pin the version of dataset {d}, as {archives[d]}:{d}/<version>")
    helper_code = "\n".join((entry_dir / h).read_text() for h in helpers if (entry_dir / h).is_file())

    for name in [n for n in listed if n in present]:
        path = entry_dir / name
        nb = nbformat.read(path, as_version=4)
        if any(c.cell_type == "code" and (c.get("outputs") or c.get("execution_count")) for c in nb.cells):
            report.error(rel / name, "commit notebooks without outputs (clear them before committing)")
        if not any("sanity" in c.metadata.get("tags", []) for c in nb.cells if c.cell_type == "code"):
            report.error(rel / name, "no code cell tagged `sanity` (the data check; see docs/protocol.md)")
        code = code_of(path)
        for dandiset in dandisets:
            if dandiset not in code and dandiset not in helper_code:
                report.error(rel / name, f"neither the notebook nor a helper names dataset {dandiset}")
            version = versions[dandiset]
            if version and version not in code and version not in helper_code:
                report.error(rel / name, f"neither the notebook nor a helper names version {version} "
                                         f"of dataset {dandiset}, which entry.yaml pins")
        _derivation_checks(report, rel / name, code)
    for name in helpers:
        if (entry_dir / name).is_file():
            _derivation_checks(report, rel / name, (entry_dir / name).read_text())

    # Claims and attempts that go with this entry.
    claims_by_target, labels_used, kinds_by_target, claims_checked = {}, {}, {}, {}
    for path in claims_paths():
        data = validate(report, path, "claims") or {}
        ids = {c["id"] for c in data.get("claims", [])}
        claims_by_target[claims_target(data)] = ids
        claims_checked[claims_target(data)] = max((str(c.get("date") or "") for c in data.get("checks") or []),
                                                  default="")
        kinds_by_target[claims_target(data)] = {
            c["id"]: c.get("data", "dataset") for c in data.get("claims", [])}
        labels_used[claims_target(data)] = any(
            c.get("data") == "with_labels" for c in data.get("claims", []))
        for c in data.get("claims", []):
            for other in c.get("depends_on", []):
                if other not in ids:
                    report.error(path.relative_to(ROOT), f"claim {c['id']!r} depends on {other!r}, which is not in the file")
    mine = [p for p in sorted((ROOT / "attempts").glob("*.yaml"))
            if isinstance(load(Report(), p), dict) and load(Report(), p).get("entry") == entry["name"]]
    for path in sorted((ROOT / "attempts").glob("*.yaml")):
        attempt = load(report, path)
        if not isinstance(attempt, dict) or attempt.get("entry") != entry["name"]:
            continue
        validate(report, path, "attempt")
        where = path.relative_to(ROOT)
        # The entry streams the versions of its latest attempt; earlier attempts keep the versions they used.
        for used in attempt.get("datasets") or ([attempt["dataset"]] if attempt.get("dataset") else []):
            pinned = versions.get(str(used.get("id")))
            version = used.get("version")
            if pinned and path == mine[-1] and version != pinned:
                report.error(where, f"dataset {used.get('id')} version {version!r} differs from {pinned!r} in entry.yaml")
        # A repeat attempt's reconciliation points into the earlier record's findings and its own by number.
        rec = attempt.get("reconciliation")
        if isinstance(rec, dict):
            earlier = load(Report(), ROOT / "attempts" / f"{rec.get('earlier')}.yaml")
            if not isinstance(earlier, dict):
                report.error(where, f"reconciliation: no attempt record {rec.get('earlier')!r}")
            else:
                n_then, n_now = len(earlier.get("findings") or []), len(attempt.get("findings") or [])
                numbers = [f.get("finding") for f in rec.get("findings") or []]
                if sorted(numbers) != list(range(1, n_then + 1)):
                    report.error(where, f"reconciliation: give each of the {n_then} findings of "
                                        f"{rec['earlier']} one item, numbered from 1")
                for f in rec.get("findings") or []:
                    now = f.get("now")
                    if (f.get("status") in ("still_present", "partly_fixed")) != (now is not None):
                        report.error(where, f"reconciliation: earlier finding {f.get('finding')} needs `now` "
                                            "exactly when it is still present or partly fixed")
                    if now is not None and not 1 <= now <= n_now:
                        report.error(where, f"reconciliation: finding {now} is not in this record")
        # A deprecated attempt no longer stands: its claims are being read again, and the claims file it was
        # tested on may already have been replaced (docs/pipeline.md), so it is not held to the current one.
        if attempt.get("deprecated"):
            continue
        known = lookup(claims_by_target, attempt)
        if lookup(labels_used, attempt):
            kinds = {f.get("kind") for f in attempt.get("findings") or []}
            if not attempt.get("inputs") or not kinds & {"metadata_insufficient", "identifier_missing"}:
                report.error(where, "claims take names for the dataset's codes from elsewhere (`with_labels`), so "
                                    "list the source under `inputs` and record the missing names as a finding "
                                    "(metadata_insufficient or identifier_missing)")
        if known is None:
            report.error(where, "no claims file for this paper")
            continue
        recorded = [o.get("claim") for o in attempt.get("outcomes", [])]
        # Claims read again since the attempt (a dataset added to its paper opens it again, and the checked claims
        # reach main ahead of the repeat attempt: the checkpoint in docs/pipeline.md) are the next attempt's to test.
        # Without this, main fails its own check from the checkpoint until that attempt merges, as it did for
        # kim-2022 on 2026-11-10, and every other attempt's pull request fails with it.
        reread = str(attempt.get("date") or "") < (lookup(claims_checked, attempt) or "")
        for claim in sorted(known - set(recorded)):
            if not reread:
                report.error(where, f"claim {claim!r} has no outcome; give every claim one, blocked included")
        for claim in sorted({c for c in recorded if recorded.count(c) > 1}):
            report.error(where, f"claim {claim!r} has more than one outcome")
        # A finding is about the data (its dataset's page) or the paper (the paper's page). Its kind says which,
        # except for these two kinds, which must say; and in an attempt on several datasets a finding about the data
        # names the datasets it is about (docs/protocol.md, the attempt record).
        import datasets as archive_datasets
        used = [archive_datasets.folder(archive_datasets.key_of(d["archive"], str(d["id"])))
                for d in attempt.get("datasets") or ([attempt["dataset"]] if attempt.get("dataset") else [])]
        # The rule is the protocol's from pilot-15. An attempt made under an earlier version is not held to it: its
        # agents had not been told (a chain under way when the rule reached main ended in a failed check, as
        # hazon-2022 did on 2026-11-12), and the site takes such a finding by its kind.
        version = re.fullmatch(r"pilot-(\d+)", str(((attempt.get("provenance") or {}).get("agent") or {}).get("protocol") or ""))
        told = not version or int(version[1]) >= 15
        # From pilot-17, an attempt on a paper whose authors had sent notes says which it used, or that it used none
        # by listing none: the latest attempt names each note that was there when it was made (docs/protocol.md,
        # "Notes from the paper's authors"), so that the authors' input is never used unseen.
        if path == mine[-1] and version and int(version[1]) >= 17:
            import author_notes
            import paper_records
            key = paper_records.key_of_doi(attempt["paper"])
            there = [n["issue"] for n in (author_notes.load(key) if key else []) if str(n["date"]) <= str(attempt.get("date"))]
            named = (attempt.get("provenance") or {}).get("author_notes") or []
            for issue in named:
                if issue not in there:
                    report.error(where, f"`provenance: author_notes` names {issue}, which is not a note in "
                                        f"papers/author-notes/{key}.yaml")
            if there and not named:
                report.error(where, f"the paper's authors had sent notes (papers/author-notes/{key}.yaml) when this "
                                    "attempt was made; list those it used under `provenance: author_notes`")
        for n, f in enumerate(attempt.get("findings") or [], 1):
            if told and f.get("kind") in ("other", "selection_undocumented") and not f.get("about"):
                report.error(where, f"finding {n} ({f.get('kind')}): say what it is about, `about: data` or `about: paper`")
            about = f.get("about") or ("paper" if f.get("kind") in ("methods_unavailable", "code_mismatch",
                                                                   "paper_inconsistency") else "data")
            if told and about == "data" and len(used) > 1 and not f.get("datasets"):
                report.error(where, f"finding {n}: the attempt used {len(used)} datasets; name the ones it is about "
                                    f"(`datasets:`, from {', '.join(used)})")
            # From pilot-18 a finding about the data says how much it harms a user of the dataset (docs/protocol.md,
            # the attempt record). Earlier attempts were not asked.
            if version and int(version[1]) >= 18 and about == "data" and not f.get("severity"):
                report.error(where, f"finding {n}: it is about the data; give its `severity` (critical, major, minor "
                                    f"or none, as docs/protocol.md defines them)")
            for d in f.get("datasets") or []:
                if str(d) not in used:
                    report.error(where, f"finding {n}: {d} is not a dataset of this attempt ({', '.join(used)})")
            # From pilot-20 a finding is a problem: a check that passed is shown in the notebook, not recorded as a
            # finding rated `none` (docs/protocol.md, the attempt record).
            if version and int(version[1]) >= 20 and f.get("severity") == "none":
                report.error(where, f"finding {n}: rated `none`, a check that passed; that is not a finding. Leave it "
                                    f"to the notebook and the README, and remove it from `findings`")
            # The versions of the dataset a finding was seen in, and the one it was found fixed in, are about one
            # dataset's data (docs/protocol.md, the attempt record).
            if f.get("versions") or f.get("fixed_in"):
                if about != "data":
                    report.error(where, f"finding {n}: `versions` and `fixed_in` are for a finding about the data")
                elif len(f.get("datasets") or used) > 1:
                    report.error(where, f"finding {n}: `versions` and `fixed_in` name versions of one dataset; give "
                                        f"the finding the one dataset they are of (`datasets:`)")
                if f.get("fixed_in") in (f.get("versions") or []):
                    report.error(where, f"finding {n}: version {f['fixed_in']} is both one it was seen in and the "
                                        f"one it was fixed in")
            # The code that shows a finding: a tagged cell of one of the entry's notebooks, as for an outcome. From
            # pilot-19 a critical or major finding about the data names its cell; an earlier attempt was not asked.
            shown, tag = f.get("notebook"), f.get("output")
            if bool(shown) != bool(tag):
                report.error(where, f"finding {n}: give the notebook that shows it and its cell together "
                                    f"(`notebook` and `output`)")
            if (version and int(version[1]) >= 19 and about == "data" and f.get("severity") in ("critical", "major")
                    and not shown):
                report.error(where, f"finding {n}: it is {f['severity']}; name the notebook and the tagged cell whose "
                                    f"output shows it (`notebook`, `output`)")
            # As for an outcome, only the latest attempt's cells are checked against the entry as it is now.
            if shown and path == mine[-1]:
                if shown not in listed:
                    report.error(where, f"finding {n}: notebook {shown!r} is not in the entry")
                elif shown in present and tag:
                    cells = nbformat.read(entry_dir / shown, as_version=4).cells
                    if not any(tag in c.metadata.get("tags", []) for c in cells):
                        report.error(where, f"finding {n}: no cell tagged {tag!r} in {shown}")
        # A later review of an earlier attempt's findings (`findings_review`) rates those about the data, each once,
        # by its number in the record; an attempt that rates its own findings (pilot-18 on) has no such review.
        seen = set()
        for item in (attempt.get("findings_review") or {}).get("findings") or []:
            number, its = item["finding"], attempt.get("findings") or []
            if number > len(its) or number in seen:
                report.error(where, f"`findings_review` names finding {number} " + ("twice" if number in seen else
                                    f"and the record has {len(its)} findings"))
            elif its[number - 1].get("severity"):
                report.error(where, f"`findings_review` rates finding {number}, which the attempt rated itself")
            seen.add(number)
        # A verification round's review of a finding points at the finding by its number in the record.
        for r, rnd in enumerate(attempt.get("verifications") or [], 1):
            for item in rnd.get("findings") or []:
                if item["finding"] > len(attempt.get("findings") or []):
                    report.error(where, f"verification round {r} reviews finding {item['finding']}, and the record "
                                        f"has {len(attempt.get('findings') or [])} findings")
        # The latest round that reviewed a claim decides it; a third round may review only some. Round 1
        # does not bind: the revision after it may change outcomes, and round 2 reviews them.
        agreed = {}
        for rnd in (attempt.get("verifications") or [])[1:]:
            for r in rnd["results"]:
                agreed[r["claim"]] = r.get("outcome") if r.get("agrees") else None
        kinds = lookup(kinds_by_target, attempt) or {}
        for outcome in attempt.get("outcomes", []):
            # A claim on data in another archive names where they are, so it is never blocked for missing data,
            # and when it is tested the archive is an input. Only the latest attempt is held to this: the
            # claims file is shared, and an earlier attempt may predate the claim's `elsewhere`.
            if kinds.get(outcome.get("claim")) == "elsewhere" and path == mine[-1]:
                if outcome.get("blocked_by") == "data_missing":
                    report.error(where, f"claim {outcome.get('claim')!r} has its data in another archive "
                                        "(`elsewhere`); test it there, or block it for the reason it cannot be "
                                        "tested, not `data_missing`")
                if outcome.get("outcome") != "blocked" and not attempt.get("inputs"):
                    report.error(where, f"claim {outcome.get('claim')!r} was tested on data in another archive; "
                                        "list them under `inputs`")
            if outcome.get("blocked_by") == "dataset_missing" and not attempt.get("missing_datasets"):
                report.error(where, f"claim {outcome.get('claim')!r} is blocked for a missing dataset; list the "
                                    "dataset under `missing_datasets`, with why it could not be used")
            verified = agreed.get(outcome.get("claim"))
            if verified and outcome.get("outcome") != verified:
                report.error(where, f"claim {outcome.get('claim')!r} is {outcome.get('outcome')!r}, but the last "
                                    f"verification agreed with {verified!r}; record the change under `proposed`, "
                                    "and verify it in another round")
            # Only the latest attempt is held to the claims file as it is now: a later reading of the paper may
            # drop or rename a claim that an earlier attempt tested (tingley-2018, 2026-11-16).
            if outcome.get("claim") not in known and path == mine[-1]:
                report.error(path.relative_to(ROOT), f"claim {outcome.get('claim')!r} is not in the claims file")
            notebook = outcome.get("notebook")
            # A claim that was tested names the notebook that tested it. One whose outcome changed from blocked
            # in a late revision can be left without (andrews-2024, 2026-11-13): the site then lists it with the
            # claims no notebook tests.
            if outcome.get("outcome") != "blocked" and not notebook:
                report.error(path.relative_to(ROOT), f"claim {outcome.get('claim')!r} is {outcome.get('outcome')!r} "
                             "and names no notebook; give the notebook that tests it (`notebook`) and its cell (`output`)")
            # The entry is the latest attempt's: a repeat attempt writes a new one in its place, so an earlier
            # attempt's notebooks and cells are checked only when it was made, not against the entry as it is now
            # (tingley-2018's second attempt, 2026-11-16, whose first had a claim the second renamed).
            if path != mine[-1]:
                continue
            if notebook and notebook not in listed:
                report.error(path.relative_to(ROOT), f"notebook {notebook!r} is not in the entry")
            tag = outcome.get("output")
            if notebook in present and tag:
                nb = nbformat.read(entry_dir / notebook, as_version=4)
                if not any(tag in c.metadata.get("tags", []) for c in nb.cells):
                    report.error(path.relative_to(ROOT), f"no cell tagged {tag!r} in {notebook}")
    return report


def _local_data(code: str, start: int) -> bool:
    """Whether a local path in the code is inside the dataset directory `encore check` gave (ENCORE_LOCAL_DATA):
    the one local path an entry on a local dataset may name."""
    allowed = os.environ.get("ENCORE_LOCAL_DATA", "").rstrip("/")
    return bool(allowed) and code.startswith(allowed, start) and code[start + len(allowed):start + len(allowed) + 1] in ("/", "'", '"')


# A generator made with no seed, or a draw from numpy's global generator that no cell seeds: the results would differ
# from one run to the next (docs/protocol.md, Author, step 3).
UNSEEDED = re.compile(r"\bdefault_rng\(\s*\)|\bRandomState\(\s*\)")
GLOBAL_DRAW = re.compile(r"\bnp\.random\.(?:permutation|shuffle|choice|rand|randn|randint|normal|uniform)\(")


def _derivation_checks(report: Report, where, code: str) -> None:
    if UNSEEDED.search(code) or (GLOBAL_DRAW.search(code) and "np.random.seed(" not in code):
        report.error(where, "draws random numbers without a seed; take the seed from the claim (docs/protocol.md)")
    if EMBEDDED_IMAGE.search(code):
        report.error(where, "contains an encoded image; figures must be computed from the data")
    if READS_A_FIGURE.search(code):
        report.error(where, "reads an image file; figures must be computed from the data")
    if any(not _local_data(code, m.start() + 1) for m in LOCAL_PATH.finditer(code)):
        report.error(where, "names a local path; stream the data from the archive")
    if LONG_LITERAL.search(code):
        report.error(where, f"contains a literal of more than {MAX_LITERAL_NUMBERS} numbers; "
                            "results must be computed from the data")


# --- lock and run -------------------------------------------------------------

LOCK_VERSION = re.compile(r"--python-version\s+(\d+\.\d+)")


def python_of(entry_dir: Path) -> str:
    """The Python version an entry runs on: its entry.yaml's `python`, else the version its lock was compiled for
    (entries from before the field), else the registry's default for new entries, PYTHON_VERSION."""
    entry = yaml.safe_load((entry_dir / "entry.yaml").read_text()) or {}
    if entry.get("python"):
        return str(entry["python"])
    lock_file = entry_dir / "requirements.lock.txt"
    if lock_file.is_file():
        m = LOCK_VERSION.search(lock_file.read_text()[:2000])
        if m:
            return m.group(1)
    return PYTHON_VERSION


def set_python(entry_dir: Path, version: str) -> None:
    """Write `python: "<version>"` into entry.yaml, replacing the field or adding it after `license`."""
    path = entry_dir / "entry.yaml"
    text = path.read_text()
    line = f'python: "{version}"'
    if re.search(r"^python:.*$", text, re.M):
        text = re.sub(r"^python:.*$", line, text, count=1, flags=re.M)
    elif re.search(r"^license:.*$", text, re.M):
        text = re.sub(r"^(license:.*)$", rf"\1\n{line}", text, count=1, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    path.write_text(text)


def lock(entry_dir: Path, version: str | None = None) -> int:
    """Pin every package, with its hashes, for the entry's Python version, which entry.yaml then records."""
    version = version or python_of(entry_dir)
    r = subprocess.run(["uv", "pip", "compile", "--quiet", "--generate-hashes", "--python-version", version,
                        "requirements.in", "-o", "requirements.lock.txt"], cwd=entry_dir)
    if r.returncode == 0:
        set_python(entry_dir, version)
        print(f"wrote {entry_dir.name}/requirements.lock.txt (Python {version}, with hashes)")
    return r.returncode


def tagged_outputs(notebook: Path) -> dict[str, str]:
    """The text each claim-tagged cell of an executed notebook printed, by tag."""
    import nbformat
    nb = nbformat.read(notebook, as_version=4)
    out = {}
    for cell in nb.cells:
        for tag in cell.get("metadata", {}).get("tags", []):
            if tag.startswith("claim:"):
                text = []
                for o in cell.get("outputs", []):
                    text.append(o.get("text") or (o.get("data") or {}).get("text/plain") or "")
                out[tag] = "".join(t if isinstance(t, str) else "".join(t) for t in text)
    return out


def upgrade_python(entry_dir: Path, version: str, before: Path, output_dir: Path, timeout: int,
                   max_minutes: float) -> int:
    """Lock the entry for another Python version, run it, and compare what each claim's cells print with the run in
    `before` (its executed notebooks). The entry moves to the new version only when nothing differs; otherwise
    entry.yaml and the lock are put back and the differences are printed, for the attempt to record."""
    saved = {f: (entry_dir / f).read_text() for f in ("entry.yaml", "requirements.lock.txt")
             if (entry_dir / f).is_file()}
    if lock(entry_dir, version) or run(entry_dir, output_dir, timeout, max_minutes, fresh=True):
        for f, text in saved.items():
            (entry_dir / f).write_text(text)
        print(f"error: Python {version} could not lock or run the entry; it stays on {python_of(entry_dir)}",
              file=sys.stderr)
        return 1
    entry = yaml.safe_load((entry_dir / "entry.yaml").read_text())
    differ = []
    for nb in entry["notebooks"]:
        old, new = before / nb["path"], output_dir / nb["path"]
        if not old.is_file():
            differ.append(f"{nb['path']}: no earlier executed copy in {before} to compare with")
            continue
        a, b = tagged_outputs(old), tagged_outputs(new)
        for tag in sorted(set(a) | set(b)):
            if a.get(tag) != b.get(tag):
                differ.append(f"{nb['path']} {tag}: the output differs")
    if differ:
        for f, text in saved.items():
            (entry_dir / f).write_text(text)
        print(f"Python {version} changes what the claims print; the entry stays where it was:", file=sys.stderr)
        for d in differ:
            print(f"  {d}", file=sys.stderr)
        return 1
    print(f"{entry_dir.name}: every claim prints the same on Python {version}; entry.yaml and the lock now use it")
    return 0


def file_hash(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry_files(entry_dir: Path) -> list[tuple[str, Path]]:
    """The files of an entry a run can read, by their path in it: all but what Python and Jupyter leave there."""
    found = []
    for path in sorted(p for p in entry_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(entry_dir)
        if not any(part in ("__pycache__", ".ipynb_checkpoints", ".venv") or part.endswith(".pyc") for part in rel.parts):
            found.append((rel.as_posix(), path))
    return found


def entry_hash(entry_dir: Path) -> str:
    """A hash of everything a run of the entry's notebooks reads from the repository: every file of the entry (its
    notebooks, helpers, lock and entry.yaml, which names the Python and the dataset versions), the packages `run`
    adds, and RUN_VERSION. Two runs from the same hash execute the same code on the same data versions."""
    import hashlib
    h = hashlib.sha256(f"run {RUN_VERSION}; harness {' '.join(HARNESS)}; python {python_of(entry_dir)}\n".encode())
    for rel, path in entry_files(entry_dir):
        h.update(f"{rel}\0{file_hash(path)}\n".encode())
    return h.hexdigest()


def code_cells(nb) -> list:
    """What a run executes of a notebook: each code cell's source and its metadata (a tag can change how a cell
    runs, as raises-exception does), in order."""
    return [[c.source, json.loads(json.dumps(c.metadata))] for c in nb.cells if c.cell_type == "code"]


def code_hash(entry_dir: Path) -> str:
    """entry_hash without the text no run executes: the README, and every cell of the entry's notebooks that is not
    code. Two entries with the same code hash give the same outputs."""
    import hashlib
    entry = yaml.safe_load((entry_dir / "entry.yaml").read_text())
    notebooks = {n["path"] for n in entry["notebooks"]}
    h = hashlib.sha256(f"run {RUN_VERSION}; harness {' '.join(HARNESS)}; python {python_of(entry_dir)}\n".encode())
    for rel, path in entry_files(entry_dir):
        if rel == "README.md":
            continue
        if rel in notebooks:
            cells = code_cells(nbformat.read(path, as_version=4))
            digest = hashlib.sha256(json.dumps(cells, sort_keys=True).encode()).hexdigest()
        else:
            digest = file_hash(path)
        h.update(f"{rel}\0{digest}\n".encode())
    return h.hexdigest()


def reusable(entry_dir: Path, output_dir: Path, max_minutes: float, text_only: bool = False) -> dict | None:
    """The stamp of executed copies that a run now would only make again: made from this hash, each copy still as
    the run left it, each within the time limit asked for now, and not older than REUSE_DAYS. Else None. With
    text_only, made from this code (code_hash), whatever the text around it says."""
    try:
        stamp = json.loads((output_dir / STAMP).read_text())
        entry = yaml.safe_load((entry_dir / "entry.yaml").read_text())
        same = stamp["code"] == code_hash(entry_dir) if text_only else stamp["hash"] == entry_hash(entry_dir)
        if not same or time.time() - stamp["finished"] > REUSE_DAYS * 86400:
            return None
        if [n["path"] for n in entry["notebooks"]] != [r["notebook"] for r in stamp["results"]]:
            return None
        for r in stamp["results"]:
            if not r["ok"] or r["seconds"] > max_minutes * 60 or file_hash(output_dir / r["notebook"]) != r["sha256"]:
                return None
        return stamp
    except (OSError, ValueError, KeyError, TypeError):
        return None


def retext(entry_dir: Path, output_dir: Path, stamp: dict) -> dict | None:
    """Puts the entry's text as it is now into executed copies made from the same code, keeps their outputs, and
    writes the stamp for the entry as it is now. The time of the run stays the one the code was executed at. None,
    with nothing written, when a copy's code cells are not the entry's."""
    copies = {}
    for r in stamp["results"]:
        nb = nbformat.read(entry_dir / r["notebook"], as_version=4)
        done = nbformat.read(output_dir / r["notebook"], as_version=4)
        executed = [c for c in done.cells if c.cell_type == "code"]
        if [c.source for c in executed] != [c.source for c in nb.cells if c.cell_type == "code"]:
            return None
        left = iter(executed)
        for cell in nb.cells:
            if cell.cell_type == "code":
                ran = next(left)
                cell.outputs, cell.execution_count, cell.metadata = ran.outputs, ran.execution_count, ran.metadata
        nb.metadata = done.metadata
        copies[r["notebook"]] = nb
    for name, nb in copies.items():
        nbformat.write(nb, output_dir / name)
    stamp = {**stamp, "hash": entry_hash(entry_dir),
             "results": [{**r, "sha256": file_hash(output_dir / r["notebook"])} for r in stamp["results"]]}
    (output_dir / STAMP).write_text(json.dumps(stamp, indent=1) + "\n")
    return stamp


def run(entry_dir: Path, output_dir: Path, timeout: int, max_minutes: float, fresh: bool = False) -> int:
    entry = yaml.safe_load((entry_dir / "entry.yaml").read_text())
    stamp = None if fresh else reusable(entry_dir, output_dir, max_minutes)
    if stamp:
        when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(stamp["finished"]))
        for r in stamp["results"]:
            print(f"pass  {r['notebook']}  ({r['seconds']} s, reused)")
        print(f"reused the executed copies of {when}: nothing the run reads has changed since (hash "
              f"{stamp['hash'][:12]}). Nothing was executed and no environment was built; --fresh runs it again.")
        return 0
    stamp = None if fresh else reusable(entry_dir, output_dir, max_minutes, text_only=True)
    stamp = stamp and retext(entry_dir, output_dir, stamp)
    if stamp:
        when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(stamp["finished"]))
        for r in stamp["results"]:
            print(f"pass  {r['notebook']}  ({r['seconds']} s, reused with its new text)")
        print(f"only text changed since the run of {when}: its outputs are kept and the executed copies have the "
              f"new text (hash {stamp['hash'][:12]}). Nothing was executed; --fresh runs it again.")
        return 0
    (output_dir / STAMP).unlink(missing_ok=True)   # whatever is there is no longer what a run left
    output_dir.mkdir(parents=True, exist_ok=True)
    venv = (output_dir / ".venv").resolve()
    python = venv / "bin" / "python"
    # A kernel of the entry's own environment, under a name no other kernel on the machine has, so
    # nbconvert cannot pick up some other "python3" kernel (a user's or a conda install's).
    kernel = f"registry-{entry_dir.name}"
    for cmd in (["uv", "venv", "--quiet", "--clear", "--python", python_of(entry_dir), str(venv)],
                ["uv", "pip", "install", "--quiet", "--python", str(python),
                 "-r", str(entry_dir / "requirements.lock.txt"), *HARNESS],
                [str(python), "-m", "ipykernel", "install", "--prefix", str(venv), "--name", kernel]):
        if subprocess.run(cmd).returncode != 0:
            print(f"error: could not build the environment ({' '.join(cmd[:3])})", file=sys.stderr)
            return 1

    results, failed = [], False
    for notebook in entry["notebooks"]:
        name = notebook["path"]
        started = time.time()
        r = subprocess.run(
            [str(python), "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute",
             f"--ExecutePreprocessor.timeout={timeout}", f"--ExecutePreprocessor.kernel_name={kernel}",
             "--output-dir", str(output_dir.resolve()), "--output", name, name],
            cwd=entry_dir, capture_output=True, text=True,
            env={**os.environ, "JUPYTER_PATH": str(venv / "share" / "jupyter")})
        seconds = round(time.time() - started)
        ok = r.returncode == 0
        error = None if ok else r.stderr[-3000:]
        if ok and seconds > max_minutes * 60:
            ok = False
            error = f"took {seconds / 60:.0f} minutes; the limit is {max_minutes:.0f}"
        failed |= not ok
        results.append({"notebook": name, "ok": ok, "seconds": seconds, "error": error})
        print(f"{'pass' if ok else 'FAIL'}  {name}  ({seconds} s)")
        if not ok:
            print(error, file=sys.stderr)
    (output_dir / "result.json").write_text(json.dumps(
        {"entry": entry["name"], "python": python_of(entry_dir), "results": results}, indent=1) + "\n")
    if not failed and all((output_dir / r["notebook"]).is_file() for r in results):
        (output_dir / STAMP).write_text(json.dumps({
            "entry": entry["name"], "hash": entry_hash(entry_dir), "code": code_hash(entry_dir),
            "finished": round(time.time()),
            "results": [{"notebook": r["notebook"], "ok": True, "seconds": r["seconds"],
                         "sha256": file_hash(output_dir / r["notebook"])} for r in results]}, indent=1) + "\n")
    return 1 if failed else 0


# --- handover -----------------------------------------------------------------

def strip_conclusions(nb):
    """The notebook without the author's conclusions, for a verifier's first round."""
    kept = []
    for cell in nb.cells:
        text = cell.source.lstrip()
        if cell.cell_type == "markdown" and text.startswith("## Summary"):
            break
        if cell.cell_type == "markdown" and text.startswith("**Result:"):
            continue
        kept.append(cell)
    nb.cells = kept
    return nb


def handover(entry_dir: Path, output_dir: Path) -> int:
    entry = yaml.safe_load((entry_dir / "entry.yaml").read_text())
    target = output_dir / "handover"
    target.mkdir(parents=True, exist_ok=True)
    for notebook in entry["notebooks"]:
        executed = output_dir / notebook["path"]
        if not executed.is_file():
            print(f"error: no executed copy of {notebook['path']} in {output_dir}; run the entry first",
                  file=sys.stderr)
            return 1
        nb = strip_conclusions(nbformat.read(executed, as_version=4))
        nbformat.write(nb, target / notebook["path"])
    for helper in entry.get("helpers", []):
        shutil.copy(entry_dir / helper, target / helper)
    papers = {r["id"] for r in entry.get("related", []) if r["relation"] == "reproduces"}
    dandisets = {r["id"].split(":", 1)[1].split("/")[0]
                 for r in entry.get("related", []) if not r["id"].startswith(("doi:", "entry:"))}
    # The paper's own claims file when it has one; before the cutover, the per-dataset file of this entry's dataset.
    found = [(path, yaml.safe_load(path.read_text()) or {}) for path in claims_paths()]
    found = [(path, c) for path, c in found if c.get("paper") in papers]
    own = [path for path, c in found if dataset_id(c) is None]
    for path in own or [path for path, c in found if dataset_id(c) in dandisets]:
        shutil.copy(path, target / path.name)
    print(f"wrote {target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["lock", "check", "run", "all", "handover", "upgrade-python", "hash"])
    parser.add_argument("entry", type=Path, nargs="+",
                        help="the entry directory, e.g. entries/000582-sargolini-2006; `check` takes several")
    parser.add_argument("--output-dir", type=Path, help="where executed notebooks go")
    parser.add_argument("--timeout", type=int, default=3600, help="seconds allowed per cell")
    parser.add_argument("--max-minutes", type=float, default=60,
                        help="a notebook that takes longer than this fails")
    parser.add_argument("--fresh", action="store_true",
                        help="run: execute even when the executed copies were made from the entry as it is now")
    parser.add_argument("--python", help="lock: the Python version to lock for (default: the entry's); "
                                         "upgrade-python: the version to move to")
    parser.add_argument("--before", type=Path, help="upgrade-python: the executed notebooks to compare with "
                                                    "(default: executed/<entry>)")
    args = parser.parse_args()

    if args.command == "check" and len(args.entry) > 1:
        # Several entries in one process, so that the claims files and records are read once.
        failed = 0
        for entry in args.entry:
            entry_dir = entry.resolve()
            if not (entry_dir / "entry.yaml").is_file():
                parser.error(f"{entry} has no entry.yaml")
            report = check(entry_dir)
            print(f"{entry_dir.name}: {len(report.errors)} error(s)")
            for line in report.errors:
                print(f"  error: {line}")
            failed += bool(report.errors)
        print(f"{failed} of {len(args.entry)} entries with errors")
        return 1 if failed else 0
    if len(args.entry) > 1:
        parser.error(f"{args.command} takes one entry")
    entry_dir = args.entry[0].resolve()
    if not (entry_dir / "entry.yaml").is_file():
        parser.error(f"{args.entry} has no entry.yaml")
    output_dir = args.output_dir or ROOT / "executed" / entry_dir.name

    if args.command == "hash":
        print(entry_hash(entry_dir))
        return 0
    if args.command == "lock":
        return lock(entry_dir, args.python)
    if args.command == "upgrade-python":
        if not args.python:
            parser.error("upgrade-python needs --python VERSION")
        before = args.before or ROOT / "executed" / entry_dir.name
        return upgrade_python(entry_dir, args.python, before, output_dir.with_name(output_dir.name + f"-py{args.python}"),
                              args.timeout, args.max_minutes)
    if args.command == "handover":
        return handover(entry_dir, output_dir)
    if args.command in ("check", "all"):
        report = check(entry_dir)
        for line in report.errors:
            print(f"error: {line}")
        print(f"{len(report.errors)} error(s)")
        if report.errors or args.command == "check":
            return 1 if report.errors else 0
    return run(entry_dir, output_dir, args.timeout, args.max_minutes, args.fresh)


if __name__ == "__main__":
    sys.exit(main())
