"""Tests for tools/agent_run.py: the prompts and materials of an agent run."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import agent_run as tool  # noqa: E402


@pytest.mark.parametrize("role", tool.ROLES)
def test_every_role_has_a_prompt(role):
    assert (REPO / "docs" / "agents" / f"{tool.TEMPLATES[role]}.md").is_file()


def test_the_author_prompt_names_the_target():
    text = tool.fill("author", "000147", "claude-opus-5-6")
    assert "on DANDI:000147" in text and "doi:10.7554/elife.74478" in text and "claims/guan-2022.yaml" in text and "claude-opus-5-6" in text
    assert "{" not in text


def test_a_verifier_prompt_names_the_pinned_version():
    text = tool.fill("verifier-1", "000207", "m")
    assert "version 0.220216.0323" in text and "{" not in text


def test_a_revision_needs_the_verifiers_report():
    with pytest.raises(SystemExit, match="run verifier-1 first"):
        tool.fill("author-revise-1", "000207", "m")


def test_proposals_are_found_from_the_record(monkeypatch):
    # A made-up record: a paper's latest attempt changes, and with it the claims that carry a proposal.
    record = {"outcomes": [{"claim": "a", "outcome": "reproduced"},
                           {"claim": "b", "outcome": "reproduced", "proposed": {"outcome": "not_reproduced", "reason": "r"}}]}
    monkeypatch.setattr(tool, "attempt_of", lambda key: (record, REPO))
    assert tool.proposals("a-paper") == ["b"]
    monkeypatch.setattr(tool, "attempt_of", lambda key: ({"outcomes": record["outcomes"][:1]}, REPO))
    assert tool.proposals("a-paper") == []
    monkeypatch.setattr(tool, "attempt_of", lambda key: None)
    assert tool.proposals("a-paper") == []


def test_an_author_is_given_the_notes_the_papers_authors_sent(monkeypatch, tmp_path):
    # docs/protocol.md, "Notes from the paper's authors": an author's runs are pointed to the notes and told how
    # to use them; a paper without notes, and a verifier, get nothing about them.
    import author_notes
    assert "author-notes" not in tool.fill("author", "senzai-2017", "m")
    monkeypatch.setattr(author_notes, "NOTES", tmp_path)
    issue = {"url": "https://github.com/encorescience/encore-registry/issues/900", "createdAt": "2026-11-20T10:00:00Z",
             "labels": [{"name": "author-response"}, {"name": "author-confirmed"}],
             "body": "### Paper\n\nsenzai-2017\n\n### Your name\n\nA. Author\n\n### Your role in the paper\n\nfirst author\n\n"
                     "### ORCID iD\n\n0000-0002-1825-0097\n\n### Claims you are responding to\n\nunit-counts, all\n\n"
                     "### Your response\n\nUnits were classified by waveform.\n\n### Supporting links\n\nhttps://example.org/code and notes\n"}
    written = author_notes.add(issue)
    assert written == tmp_path / "senzai-2017.yaml"
    note = author_notes.load("senzai-2017")[0]
    assert note == {"issue": issue["url"], "date": "2026-11-20", "from": "A. Author", "role": "first author", "author": True,
                    "orcid": "0000-0002-1825-0097", "claims": ["unit-counts", "all"],
                    "text": "Units were classified by waveform.", "links": ["https://example.org/code"]}
    author_notes.add(issue)                                   # taken again: replaced, not doubled
    assert len(author_notes.load("senzai-2017")) == 1
    text = tool.fill("author", "senzai-2017", "m")
    assert "papers/author-notes/senzai-2017.yaml" in text and issue["url"] in text and "is not evidence" in text
    assert "author-notes" not in tool.fill("verifier-1", "senzai-2017", "m")
    # Only a confirmed response is taken.
    import pytest
    with pytest.raises(ValueError, match="not confirmed"):
        author_notes.note_of({**issue, "labels": [{"name": "author-response"}]})


def test_the_reconcile_run_is_asked_why_each_outcome_differs():
    # docs/protocol.md, "Repeat attempts": the reconcile run names the cause of each differing outcome from both
    # attempts' code, and does not vote. The record's schema takes the same causes.
    import json
    text = tool.fill("reconcile", "park-2019", "m")
    causes = json.loads((REPO / "schemas" / "attempt.schema.json").read_text())[
        "properties"]["reconciliation"]["properties"]["outcomes"]["items"]["properties"]["cause"]["enum"]
    assert all(f"`{c}`" in text for c in causes) and "you do not vote" in text
    assert "park-2019-01" in text and "{" not in text.split("4. For each claim")[1].split("5. ")[0]


def test_a_replicate_author_is_told_why_the_paper_is_tested_again():
    # A replicate (docs/replicates.md) is neither new data nor a new protocol: the prompt says what it is for.
    key = next(k for k in ("asari-2009", "senzai-2017") if tool.attempt_of(k))
    text = tool.fill("author", key, "m", replicate=True)
    assert "to measure how much separate attempts agree" in text and "The data have changed" not in text


def test_an_author_on_a_dandiset_with_an_attempt_gets_the_blind_repeat_prompt():
    latest = tool.attempt_of("001754")[0]["id"]
    n = int(latest.rsplit("-", 1)[1])
    text = tool.fill("author", "001754", "m", version="draft")
    assert f"attempts/knierim-2000-{n + 1:02d}.yaml" in text and "entries/knierim-2000" in text
    assert "Use version draft" in text and "{" not in text
    # Blind: no earlier attempt is named, and the author is told not to look for one.
    for p in tool.records_of("001754"):
        assert p.stem not in text
    assert "blind" in text and "encorescience.org" in text


def test_the_reconcile_prompt_names_both_attempts():
    *_, earlier, latest = tool.records_of("001754")
    text = tool.fill("reconcile", "001754", "m")
    assert latest.stem in text and earlier.stem in text and "tools/blind.sh audit knierim-2000" in text
    assert "{" not in text and "Time:" in text
    assert tool.repeat("001754") and not tool.repeat("001453")
    with pytest.raises(SystemExit, match="no earlier attempt"):
        tool.fill("reconcile", "001453", "m")


def test_a_first_author_without_a_version_picks_a_published_one(monkeypatch):
    monkeypatch.setattr(tool, "attempt_of", lambda dandiset: None)
    text = tool.fill("author", "001933", "m")
    assert "pinned published version" in text and "Use version" not in text


def test_a_repeat_attempt_on_the_same_version_says_the_protocol_changed(monkeypatch):
    record, entry_dir = tool.attempt_of("001933")
    monkeypatch.setattr(tool, "protocol_version", lambda: "pilot-99")
    text = tool.fill("author", "001933", "m", version=record["datasets"][0]["version"])
    assert "applies pilot-99" in text and "has changed, and this attempt tests" not in text
    text = tool.fill("author", "001933", "m", version="draft")
    assert "The data have changed" in text


def test_a_repeat_attempt_keeps_the_earlier_transcripts(tmp_path):
    import subprocess
    (tmp_path / "attempts").mkdir()
    (tmp_path / "attempts" / "demo-2020-01.yaml").write_text("id: demo-2020-01\n")
    (tmp_path / "transcripts" / "demo-2020").mkdir(parents=True)
    (tmp_path / "transcripts" / "demo-2020" / "author.md").write_text("# author\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run([REPO / "tools" / "archive_transcripts.sh", "demo-2020"], cwd=tmp_path, check=True)
    assert (tmp_path / "transcripts" / "demo-2020" / "attempt-01" / "author.md").is_file()
    assert not (tmp_path / "transcripts" / "demo-2020" / "author.md").exists()


def test_a_repeated_claims_run_before_any_attempt_archives_nothing(tmp_path):
    import subprocess
    (tmp_path / "attempts").mkdir()
    (tmp_path / "transcripts" / "demo-2020").mkdir(parents=True)
    (tmp_path / "transcripts" / "demo-2020" / "claims.md").write_text("# claims\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run([REPO / "tools" / "archive_transcripts.sh", "demo-2020"], cwd=tmp_path, check=True)
    assert (tmp_path / "transcripts" / "demo-2020" / "claims.md").is_file()


def test_the_recorder_prompt_names_the_attempt():
    latest = tool.attempt_of("001933")[0]["id"]
    text = tool.fill("recorder", "001933", "m")
    assert latest in text and f"readme_row.py {latest.rsplit('-', 1)[0]}" in text and "--write" not in text and "{" not in text


def test_the_conversion_issue_lists_every_finding():
    import conversion_issue
    record = tool.attempt_of("000559")[0]
    text = conversion_issue.issue("000559")
    assert text.splitlines()[0] == "Problems found in DANDI:000559 by a reproduction attempt"
    assert text.count("\n- [ ] ") == len(record["findings"]) + 7
    assert record["id"] in text


def test_the_target_paper_follows_the_hand_corrections():
    # papers/triage.yaml names the paper behind 001871's data and says the one its metadata names is not.
    import paper_records
    assert paper_records.matched_doi("001871") == "10.1073/pnas.2608896123"
    # A review that triage says is not the paper is never chosen.
    assert paper_records.matched_doi("000336") != "10.1016/j.tins.2012.11.006"
    # DOIs are cleaned, as the paper store names them.
    assert paper_records.matched_doi("000026") == "10.1117/1.jbo.24.10.106504"


def test_an_authors_prompt_ends_with_its_time(monkeypatch):
    monkeypatch.setenv("AGENT_TIME_BUDGET_MIN", "60")
    monkeypatch.setenv("AGENT_TIME_LIMIT_MIN", "90")
    text = tool.fill("author", "001754", "claude-opus-5-6", "draft")
    assert "Time: this run started at" in text and "1 h 30 min after it started" in text
    assert "Time: this run started" not in tool.fill("verifier-1", "001754", "claude-opus-5-6")


def test_a_blind_author_sees_no_earlier_attempt_and_it_all_comes_back(tmp_path):
    import subprocess
    blind = REPO / "tools" / "blind.sh"
    for path, text in {"attempts/demo-2020-01.yaml": "id: demo-2020-01\nentry: demo-2020\n",
                       "attempts/other-2020-01.yaml": "id: other-2020-01\n",
                       "attempts/demo-2020-phase-01.yaml": "id: demo-2020-phase-01\n",
                       "entries/demo-2020/nb.ipynb": "{}", "questions/demo-2020.yaml": "questions: []\n",
                       "claims/demo-2020.yaml": "claims: []\n",
                       "transcripts/demo-2020/author.md": "# author\n", "transcripts/demo-2020/claims.md": "# claims\n",
                       "transcripts/demo-2020/attempt-00/author.md": "# author\n",
                       "docs/pilot-notes/demo-2020-01.md": "notes\n", "docs/pilot-notes.md": "all notes\n",
                       ".git/HEAD": "ref\n"}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    stash = tmp_path.parent / f"{tmp_path.name}-hidden"
    run = lambda *a: subprocess.run(["bash", str(blind), *a], cwd=tmp_path, check=True, capture_output=True, text=True)
    run("hide", "demo-2020", "author", str(stash))
    for gone in ("attempts/demo-2020-01.yaml", "entries/demo-2020", "questions/demo-2020.yaml", ".git",
                 "transcripts/demo-2020/author.md", "transcripts/demo-2020/attempt-00", "docs/pilot-notes/demo-2020-01.md"):
        assert not (tmp_path / gone).exists(), gone
    for kept in ("attempts/other-2020-01.yaml", "attempts/demo-2020-phase-01.yaml", "claims/demo-2020.yaml", "transcripts/demo-2020/claims.md"):
        assert (tmp_path / kept).exists(), kept
    assert "Left out" in (tmp_path / "docs/pilot-notes.md").read_text()
    # The author writes a new entry and record; the earlier ones come back, the old entry and questions do not.
    (tmp_path / "entries/demo-2020").mkdir()
    (tmp_path / "entries/demo-2020/new.ipynb").write_text("{}")
    (tmp_path / "attempts/demo-2020-02.yaml").write_text("id: demo-2020-02\n")
    run("restore", "demo-2020", "author", str(stash))
    for back in ("attempts/demo-2020-01.yaml", ".git/HEAD", "transcripts/demo-2020/author.md",
                 "transcripts/demo-2020/attempt-00/author.md", "docs/pilot-notes/demo-2020-01.md"):
        assert (tmp_path / back).exists(), back
    assert (tmp_path / "docs/pilot-notes.md").read_text() == "all notes\n"
    assert sorted(p.name for p in (tmp_path / "entries/demo-2020").iterdir()) == ["new.ipynb"]
    assert not (tmp_path / "questions/demo-2020.yaml").exists()
    # A later run of the same attempt hides the earlier record but not its own, and keeps the entry.
    run("hide", "demo-2020", "author-revise-1", str(stash))
    assert not (tmp_path / "attempts/demo-2020-01.yaml").exists()
    assert (tmp_path / "attempts/demo-2020-02.yaml").exists() and (tmp_path / "entries/demo-2020").exists()
    run("restore", "demo-2020", "author-revise-1", str(stash))
    assert (tmp_path / "attempts/demo-2020-01.yaml").exists()


def test_a_first_attempt_has_nothing_to_hide(tmp_path):
    import subprocess
    (tmp_path / "attempts").mkdir()
    out = subprocess.run(["bash", str(REPO / "tools" / "blind.sh"), "hide", "demo-2020", "author", str(tmp_path / "s")],
                         cwd=tmp_path, check=True, capture_output=True, text=True).stdout
    assert "nothing to hide" in out and not (tmp_path / "s").exists()
