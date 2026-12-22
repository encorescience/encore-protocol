"""The order of an attempt's roles is written once, in tools/sequence.py: sequence.yml and `encore check` follow it."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "tools"), str(REPO)]
import agent_run  # noqa: E402
import sequence  # noqa: E402

WORKFLOW = Path(os.environ.get("PROTOCOL_ROOT") or REPO) / ".github" / "workflows" / "sequence.yml"
JOBS = yaml.safe_load(WORKFLOW.read_text())["jobs"]


def _before(job: str) -> set[str]:
    """Every job that finishes before this one starts."""
    needs = JOBS[job].get("needs") or []
    needs = [needs] if isinstance(needs, str) else needs
    return set(needs).union(*(_before(n) for n in needs)) if needs else set()


def test_every_role_has_a_prompt_and_the_reader_is_the_same_everywhere():
    assert set(sequence.ROLES) == set(agent_run.ROLES) - {"paper-match"}
    assert set(sequence.READER) == set(agent_run.READER_ROLES)


def test_the_workflow_runs_the_roles_in_the_sequences_order():
    roles = [job for job, body in JOBS.items() if "uses" in body]
    assert roles == list(sequence.ROLES)
    order = re.search(r'order="([^"]+)"', JOBS["plan"]["steps"][0]["run"]).group(1)
    assert order.split() == list(sequence.ROLES)
    for n, role in enumerate(roles):
        assert JOBS[role]["uses"].endswith("/" + sequence.workflow_of(role)) and JOBS[role]["with"]["role"] == role
        assert set(roles[:n]) <= _before(role), role


def test_the_workflow_runs_a_role_under_the_sequences_condition():
    said = {"questions": "needs.ask.outputs.questions == 'true'", "proposals": "needs.look.outputs.proposals == 'true'",
            "repeat": "needs.look.outputs.repeat == 'true'"}
    for role, when in sequence.SEQUENCE:
        assert {k for k, text in said.items() if text in JOBS[role]["if"]} == ({when} - {"always"}), role


def test_the_workflow_sees_the_questions_the_author_left_open(tmp_path):
    run = next(s["run"] for s in JOBS["ask"]["steps"] if s.get("id") == "ask")
    run = run.replace("pip install -q --no-cache-dir pyyaml", "").replace("python -", f'"{sys.executable}" -')
    (tmp_path / "questions").mkdir()

    def asks(questions, start=""):
        path = tmp_path / "questions" / "smith-2024.yaml"
        path.unlink(missing_ok=True)
        if questions is not None:
            path.write_text(yaml.safe_dump(questions))
        out = tmp_path / "out"
        out.write_text("")
        subprocess.run(["bash", "-euo", "pipefail", "-c", run], cwd=tmp_path, check=True,
                       env={**os.environ, "GITHUB_OUTPUT": str(out), "PAPER": "smith-2024", "FROM": start})
        return out.read_text().strip() == "questions=true"
    asked, answered = {"claim": "a", "question": "?"}, {"claim": "a", "question": "?", "answered": {"by": "reader"}}
    assert not asks(None) and not asks([]) and not asks([answered])
    assert asks([answered, asked]) and asks({"questions": [asked]})
    assert asks([answered], start="author-answers")


def test_a_full_check_runs_the_roles_in_the_sequences_order(monkeypatch):
    from encore_science import run as local

    def ran(questions, proposals):
        check = object.__new__(local.Run)
        check.full, check.state, done = True, {"roles": {}}, []

        def role(name):
            done.append(name)
            check.state["roles"][name] = {"status": "success"}
        check.role = role
        check.prepare = check.save = lambda: None
        check.claims_ready = lambda: True
        check.open_questions = lambda: questions if "answer" not in done else 0
        check.proposals = lambda: proposals
        check.out = check.registry = None
        monkeypatch.setattr("encore_science.report.write_report", lambda *a: None)
        monkeypatch.setattr("encore_science.record.write_record", lambda *a: None)
        check.go()
        return done
    full = [r for r in sequence.ROLES[2:] if r not in sequence.REGISTRY_ONLY]
    assert ran(1, True) == full
    assert ran(0, False) == [r for r in full if dict(sequence.SEQUENCE)[r] == "always"]
