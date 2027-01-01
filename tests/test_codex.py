"""Exercise local model selection without credentials or a billed run."""

import json
import os
import shutil
from pathlib import Path

import pytest

from encore_science import cli, codex, run


def test_codex_role(tmp_path, monkeypatch):
    r = run.Run(tmp_path, run.Dataset("local", "x", "/data", "files-1"), None, None, None,
                True, codex.ASTRA, "main")
    r.state = {"key": "paper-key", "roles": {}}
    r.logs.mkdir()
    tools = r.registry / "tools"
    tools.mkdir(parents=True)
    for name in ("progress.py", "transcript.py"):
        shutil.copy(Path(__file__).parents[1] / "tools" / name, tools)
    fake = tmp_path / "codex"
    fake.write_text("""#!/bin/sh
printf '%s\\n' "$@" > args
echo '{"type":"thread.started"}'
echo '{"type":"item.completed","item":{"type":"command_execution","id":"1","command":"cat paper/x","aggregated_output":"private paper"}}'
echo '{"type":"item.completed","item":{"type":"agent_message","text":"Checked."}}'
echo '{"type":"turn.completed"}'
""")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(r, "prompt", lambda role: 'harness "Claude Code"')
    monkeypatch.setattr(r, "commit", lambda role: None)
    r.role("claims")
    args = (r.registry / "args").read_text().splitlines()
    assert args[0] == "exec" and args[args.index("--model") + 1] == "gpt-6.3-astra"
    assert args[args.index("--sandbox") + 1] == "workspace-write"
    assert args[-1] == 'harness "Codex CLI"'
    dest = r.registry / "transcripts" / "paper-key"
    assert (dest / "claims-report.md").read_text().strip() == "Checked."
    transcript = (dest / "claims.md").read_text()
    assert "cat paper/x" in transcript and "private paper" not in transcript
    fake.write_text("""#!/bin/sh
echo '{"type":"turn.failed","error":{"message":"no access"}}'
exit 0
""")
    with pytest.raises(run.Stop, match="Codex exited"):
        r.role("claims-check")
    assert r.state["roles"]["claims-check"]["status"] == "failed"
    assert "no access" in (r.logs / "claims-check.stderr").read_text()
    with pytest.raises(run.Stop, match="entry-run"):
        r.sandboxed("echo ok", r.registry, "entry-run")


def test_model_selection_and_resume(tmp_path, monkeypatch):
    models = []
    report = tmp_path / "report.md"
    report.touch()

    def go(r):
        models.append(r.model)
        r.state = {"dataset": r.dataset.__dict__, "model": r.model}
        r.save()
        return report

    monkeypatch.setattr(run.Run, "go", go)
    args = ["check", "000147", "--out", str(tmp_path)]
    assert cli.main(args + ["--model", codex.ASTRA]) == 0
    assert cli.main(args) == 0
    assert cli.main(args + ["--model", cli.MODEL]) == 1
    (tmp_path / "state.json").unlink()
    assert cli.main(args) == 0
    assert models == [codex.ASTRA, codex.ASTRA, "claude-opus-5-5"]
