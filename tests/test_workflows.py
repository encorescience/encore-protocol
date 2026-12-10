"""The workflows that run one role of an attempt, attempt.yml and papers.yml. The tests run in a checkout of the
registry with the protocol laid over it (test.yml), where .github/ is the registry's own: the workflows are read
from this repository's checkout, PROTOCOL_ROOT."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = Path(os.environ.get("PROTOCOL_ROOT") or REPO) / ".github" / "workflows"


def test_a_repeat_authors_commit_may_remove_the_questions_filed_by_dataset():
    # Issues 658 and 664: blind.sh leaves out a repeat author's earlier questions, which before the cutover were
    # questions/<paper>/<dataset>.yaml; the commit job refused their removal as a change outside the paper.
    import re
    workflow = (WORKFLOWS / "attempt.yml").read_text()
    allowed = re.search(r'allowed="(\^\(attempts.*?)"', workflow).group(1).replace("$FOLDER", "pakhomov-2023")
    ok = lambda path: re.search(allowed, path) is not None
    assert ok("questions/pakhomov-2023/000686.yaml") and ok("questions/pakhomov-2023.yaml")
    assert not ok("questions/silkuniene-2025/001276.yaml") and not ok("questions/pakhomov-2023/a/b.yaml")
    assert not ok("claims/silkuniene-2025.yaml")




def test_the_agents_job_guards_the_runners_memory_before_the_agent_starts():
    # rozsa-2023, 2026-11-19: three author runs ended with the runner starved by the agent's own scripts and nothing
    # saved. The guard ends the largest Python process first, never the agent or the runner, and a runner without
    # it goes on.
    import re
    import yaml
    workflow = yaml.safe_load((WORKFLOWS / "attempt.yml").read_text())
    steps = next(j["steps"] for j in workflow["jobs"].values() if any(s.get("name") == "Run the agent" for s in j["steps"]))
    names = [s.get("name") for s in steps]
    assert names.index("Guard the runner's memory") < names.index("Run the agent")
    run = steps[names.index("Guard the runner's memory")]["run"]
    assert "exit 0" in run and run.rstrip().endswith('|| echo "earlyoom did not start; no guard"')
    prefer, avoid = (re.search(rf"--{k} '([^']+)'", run).group(1) for k in ("prefer", "avoid"))
    for name, spared in (("python3.12", False), ("python", False), ("jupyter-nbconvert", False), ("node", True),
                         ("claude", True), ("Runner.Worker", True), ("Runner.Listener", True)):
        assert bool(re.search(avoid, name)) == spared and bool(re.search(prefer, name)) != spared, name




def test_an_authors_large_scratch_files_are_left_out_of_its_changes():
    # petersen-2020, 2026-11-15: two pickles of 1.4 and 2.6 GB in the entry made a patch git refused to apply. New
    # files over 20 MB are removed before the changes are collected, with a warning.
    workflow = (WORKFLOWS / "attempt.yml").read_text()
    drop = workflow.index('git ls-files --others --exclude-standard -z -- "${paths[@]}"')
    assert '-gt 20000000' in workflow[drop:drop + 400] and "::warning::Left out of the changes" in workflow[drop:drop + 400]
    assert drop < workflow.index('git add -A -- "${paths[@]}" && git diff --cached --binary')




def test_a_repeat_authors_commit_moves_a_finished_earlier_attempts_transcripts_aside(tmp_path):
    # A repeat attempt that does not read the claims again found the earlier attempt's transcripts still in the
    # folder, and its blind author's revision runs could read the earlier verifiers' reports (three replicates did).
    # The author's commit now archives them whenever a finished attempt's are there (its recorder's transcript).
    workflow = (WORKFLOWS / "attempt.yml").read_text()
    line = next(x.strip() for x in workflow.splitlines() if 'if [ "$ROLE" = author ] && {' in x)
    def archives(role, files):
        d = tmp_path / f"{role}-{len(files)}-{'-'.join(sorted(files))[:40]}"; (d / "transcripts" / "x").mkdir(parents=True)
        for f in files: (d / "transcripts" / "x" / f).write_text("t")
        script = f'ROLE={role}; FOLDER=x\n{line} echo yes; else echo no; fi'
        return subprocess.run(["bash", "-c", script], cwd=d, capture_output=True, text=True).stdout.strip()
    assert archives("author", ["claims.md", "author.md", "verifier-2-report.md", "recorder.md"]) == "yes"   # the hole
    assert archives("author", ["author.md", "recorder.md"]) == "yes"
    assert archives("author", ["claims.md", "claims-check.md"]) == "no"       # this attempt's own claims runs stay
    assert archives("author", ["claims.md", "author.md"]) == "no"             # its own failed first author run stays
    assert archives("author-revise-1", ["claims.md", "recorder.md"]) == "no"
    # The reconcile run follows the instructions as they are now, not as the branch had them when its attempt began.
    assert 'git -C .protocol archive "$PROTOCOL_REF" -- docs/agents/reconcile.md docs/protocol.md schemas' in workflow




def test_the_reconcile_run_is_given_the_earlier_attempts_entry():
    # It reads both attempts' code to say why an outcome differs; the earlier entry is copied from main, outside the
    # folders whose changes are collected.
    workflow = (WORKFLOWS / "attempt.yml").read_text()
    step = workflow[workflow.index("name: Put the earlier attempt's entry under earlier-entry/"):]
    assert "if: inputs.role == 'reconcile'" in step[:200] and 'git archive FETCH_HEAD "entries/$FOLDER"' in step[:500]
    assert "earlier-entry" not in workflow[workflow.index("paths=(attempts claims entries README.md)"):][:300]
    assert "`earlier-entry/`" in (REPO / "docs" / "agents" / "reconcile.md").read_text()





def test_a_replicate_has_its_own_branch_and_concurrency_group():
    # docs/replicates.md: a replicate's runs commit to replicate/<paper>/<rN>, and one waits for no other.
    for name in ("attempt.yml", "papers.yml"):
        workflow = (WORKFLOWS / name).read_text()
        assert 'BRANCH="replicate/$FOLDER/$REPLICATE"' in workflow and "format('-{0}', inputs.replicate)" in workflow
    assert "format('replicate/{0}/{1}'" in (WORKFLOWS / "attempt.yml").read_text()


def _lay_step(workflow: str, name: str) -> str:
    import yaml
    jobs = yaml.safe_load(workflow)["jobs"]
    return next(s["run"] for j in jobs.values() for s in j["steps"] if s.get("name") == name)


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"})


def test_an_attempts_branch_keeps_the_protocol_text_it_began_with_and_takes_mains_tools(tmp_path):
    protocol = tmp_path / ".protocol"
    (protocol / "docs" / "agents").mkdir(parents=True); (protocol / "schemas").mkdir(); (protocol / "tools").mkdir()
    _git(protocol, "init", "-q", "-b", "main")
    def version(tag, text):
        for path in ("docs/protocol.md", "docs/agents/reconcile.md", "schemas/attempt.json", "tools/agent_run.py"):
            (protocol / path).write_text(f"{text} {path}")
        _git(protocol, "add", "-A"); _git(protocol, "commit", "-q", "-m", tag); _git(protocol, "tag", tag)
    version("v1", "old"); version("v2", "new")
    (protocol / "docs" / "dropped.md").write_text("v2 only"); _git(protocol, "add", "-A")
    _git(protocol, "commit", "-q", "--amend", "-m", "v2"); _git(protocol, "tag", "-f", "v2")
    run = _lay_step((WORKFLOWS / "attempt.yml").read_text(), "Lay the protocol over the attempt's branch")
    def lay(role, branch_lock):
        # As the job has it: main's version laid, then the branch checked out, then this step.
        work = tmp_path / f"{role}-{branch_lock or 'none'}"
        work.mkdir()
        subprocess.run(["cp", "-R", str(protocol), str(work / ".protocol")], check=True)
        subprocess.run(["bash", "-c", "git -C .protocol archive v2 -- docs schemas tools | tar -x"], cwd=work, check=True)
        if branch_lock:
            (work / "protocol.lock").write_text(branch_lock + "\n")
        else:   # a branch from before protocol.lock tracks the protocol's text itself
            (work / "docs" / "protocol.md").write_text("tracked docs/protocol.md")
        subprocess.run(["bash", "-euo", "pipefail", "-c", run], cwd=work, check=True,
                       env={**os.environ, "PROTOCOL_REF": "v2", "ROLE": role, "GITHUB_STEP_SUMMARY": "/dev/null"})
        assert not (work / ".protocol").exists()
        return {path: (work / path).read_text().split()[0] if (work / path).exists() else None
                for path in ("docs/protocol.md", "docs/agents/reconcile.md", "schemas/attempt.json",
                             "tools/agent_run.py", "docs/dropped.md")}
    began_v1 = lay("verifier-1", "v1")
    assert began_v1 == {"docs/protocol.md": "old", "docs/agents/reconcile.md": "old", "schemas/attempt.json": "old",
                        "tools/agent_run.py": "new", "docs/dropped.md": None}
    assert lay("reconcile", "v1") == {**began_v1, "docs/protocol.md": "new", "docs/agents/reconcile.md": "new",
                                      "schemas/attempt.json": "new"}
    assert set(lay("author", "v2").values()) == {"new", "v2"}
    old_branch = lay("author", "")
    assert old_branch["docs/protocol.md"] == "tracked" and old_branch["tools/agent_run.py"] == "new"


def test_every_input_the_registry_passes_is_declared():
    # The registry's papers.yml passed papers_only, which this one declared only for workflow_dispatch: every run of
    # it failed at startup (2026-11-23). The registry's workflows pass these inputs, named in its own workflow_dispatch.
    import yaml
    passed = {"attempt.yml": {"paper", "dataset", "dandiset", "role", "model", "version", "account", "replicate"},
              "papers.yml": {"dataset", "paper", "dandiset", "role", "papers_only", "model", "account", "replicate"}}
    for name, inputs in passed.items():
        declared = set(yaml.safe_load((WORKFLOWS / name).read_text())[True]["workflow_call"]["inputs"])
        assert inputs <= declared, (name, inputs - declared)


def copied_tools() -> dict[str, set[str]]:
    """For each workflow, the tools it copies out of the checkout to run later from $RUNNER_TEMP: the files of a
    `cp tools/... "$RUNNER_TEMP/"` line, and one written there with `git show <ref>:tools/<name> >`."""
    import re
    found = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text, names = path.read_text(), []
        for line in re.findall(r'^\s*cp (tools/.*) "\$RUNNER_TEMP/?"\s*$', text, flags=re.M):
            names.append({Path(word).name for word in line.split()})
        for name in re.findall(r':tools/(\S+?)"? > "\$RUNNER_TEMP/', text):
            names.append({name})   # written on its own, so it has only itself beside it
        if names:
            found[path.name] = names
    return found


def test_a_tool_copied_out_of_the_checkout_has_the_tools_it_imports_beside_it():
    # encore-registry issue 1149, 2026-12-09: entry.py had come to import roots.py (v0.1.11), and attempt.yml copied
    # entry.py to $RUNNER_TEMP without it. Every author run that left executed copies failed after the agent had
    # finished, 82 of them in a day. A copied tool may import another tool only when the same step copies that one.
    # This reads the imports made on loading; the test after it runs the one command the workflow uses.
    import ast
    tools = REPO / "tools"
    local = {p.stem for p in tools.glob("*.py")} | {p.name for p in tools.iterdir() if (p / "__init__.py").is_file()}
    found = copied_tools()
    assert "entry.py" in set().union(*found["attempt.yml"]), "the test no longer reads the cp line"
    for workflow, groups in found.items():
        for group in groups:
            for name in sorted(n for n in group if n.endswith(".py")):
                imported, nodes = set(), [ast.parse((tools / name).read_text())]
                while nodes:   # the imports made when the file is loaded; one inside a function waits for its command
                    node = nodes.pop()
                    if isinstance(node, ast.Import):
                        imported |= {alias.name.split(".")[0] for alias in node.names}
                    elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                        imported.add(node.module.split(".")[0])
                    elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                        nodes.extend(ast.iter_child_nodes(node))
                missing = {m for m in imported & local if f"{m}.py" not in group}
                assert not missing, f"{workflow} copies {name} without {sorted(missing)}, which it imports"


def test_the_copied_entry_tool_hashes_an_entry_from_the_runners_temp_folder(tmp_path):
    # The step "Name what the author's last run of the entry was made from", as the runner has it: the tools the
    # workflow copies, alone in a folder outside any checkout, hashing an entry of the checkout they are run in.
    import shutil
    import sys
    temp, work = tmp_path / "_temp", tmp_path / "work"
    temp.mkdir()
    group = next(g for g in copied_tools()["attempt.yml"] if "entry.py" in g)
    for name in group:
        shutil.copy(REPO / "tools" / name, temp / name)
    entry = work / "entries" / "x-2020"
    entry.mkdir(parents=True)
    (entry / "entry.yaml").write_text("name: x-2020\n")
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    env = {k: v for k, v in os.environ.items() if k not in ("ENCORE_REGISTRY", "PYTHONPATH")}
    ran = subprocess.run([sys.executable, str(temp / "entry.py"), "hash", "entries/x-2020"], cwd=work, env=env,
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert len(ran.stdout.strip()) == 64


def test_a_canary_run_starts_no_agent_and_pushes_nothing():
    # docs/canary.md: with the input `canary`, the author's run has tools/canary_agent.py in the agent's place, reads
    # no token, keeps nothing for a next session, and its commit job stops before the commit and the push.
    import yaml
    workflow = yaml.safe_load((WORKFLOWS / "attempt.yml").read_text())
    assert workflow[True]["workflow_call"]["inputs"]["canary"] == {"type": "boolean", "default": False}
    assert workflow["env"]["CANARY"] == "${{ inputs.canary }}"
    assert workflow["concurrency"]["group"].startswith("${{ inputs.canary && 'canary' || 'attempt' }}-")
    steps = {s.get("name"): s for s in workflow["jobs"]["run"]["steps"]}
    assert steps["Check the token, the permission mode and the agent's shell"]["if"] == "${{ !inputs.canary }}"
    assert "!inputs.canary" in steps["Keep the author's executed copies for its next session"]["if"]
    # The paper store's key is the `papers` environment's, which a registry gives to main only (the first trial,
    # from a pull request, was refused there): a canary run takes no environment and fetches no paper.
    assert workflow["jobs"]["run"]["environment"] == "${{ !inputs.canary && 'papers' || '' }}"
    assert steps["Put the papers under paper/"]["if"] == "inputs.role != 'recorder' && !inputs.canary"
    run = steps["Run the agent"]["run"]
    assert '[ "$CANARY" != true ] || agent=(python "$RUNNER_TEMP/canary_agent.py" "$FOLDER" "$ROLE" --model "$MODEL")' in run
    assert run.index("agent=(claude -p") < run.index('[ "$CANARY" != true ]') < run.index('"${agent[@]}" 2>')
    assert "canary_agent.py" in next(g for g in copied_tools()["attempt.yml"] if "entry.py" in g)
    assert steps["Check that a canary run's steps did their work"]["if"] == "${{ always() && inputs.canary }}"
    commit = workflow["jobs"]["commit"]["steps"][-1]["run"]
    stop = commit.index('if [ "$CANARY" = true ]; then')
    assert commit.index("git diff --cached --quiet") < stop < commit.index("commit -m") < commit.index("git push origin")
    assert "exit 0" in commit[stop:commit.index("commit -m")]


def test_the_stand_in_leaves_what_the_steps_after_the_agent_read(tmp_path):
    # The stand-in, copied to the runner's temp folder with the other tools, run in a registry's checkout with the
    # protocol laid over it and no history (a blind author's has none): the entry, the stamp of a clean run made
    # from its hash, and a stream that is not flagged, has a transcript, and ends in the stand-in's report.
    import json
    import shutil
    import sys
    temp, work = tmp_path / "_temp", tmp_path / "work"
    temp.mkdir()
    for name in next(g for g in copied_tools()["attempt.yml"] if "entry.py" in g):
        shutil.copy(REPO / "tools" / name, temp / name)
    (work / "tools").mkdir(parents=True)
    for name in ("entry.py", "roots.py"):
        shutil.copy(REPO / "tools" / name, work / "tools" / name)
    (work / "protocol.lock").write_text("v0.0.0\n")
    env = {k: v for k, v in os.environ.items() if k not in ("ENCORE_REGISTRY", "PYTHONPATH")}
    def run(*args, **kwargs):
        return subprocess.run([sys.executable, *map(str, args)], cwd=work, env=env, capture_output=True, text=True, **kwargs)
    ran = run(temp / "canary_agent.py", "x-2020", "author", "--model", "claude-opus-5-5")
    assert ran.returncode == 0, ran.stderr
    (temp / "run.jsonl").write_text(ran.stdout)
    events = [json.loads(line) for line in ran.stdout.splitlines()]
    assert [e["type"] for e in events] == ["system", "assistant", "user", "assistant", "result"]
    # The step "Name what the author's last run of the entry was made from".
    hashed = run(temp / "entry.py", "hash", "entries/x-2020")
    assert hashed.returncode == 0, hashed.stderr
    assert json.loads((work / "executed/x-2020/.clean-run.json").read_text())["hash"] == hashed.stdout.strip()
    # "Check whether the account flagged the run", and "Export the transcript and collect the changes".
    (temp / "stderr.txt").write_text(ran.stderr)
    flagged = run(temp / "flagged.py", temp / "run.jsonl", temp / "stderr.txt", "--model", "claude-opus-5-5")
    assert flagged.returncode == 0, flagged.stdout
    made = run(temp / "transcript.py", temp / "run.jsonl", temp / "author.md", "--omit", "paper/",
               "--report", temp / "author-report.md", "--title", "x-2020 · author · run 1")
    assert made.returncode == 0, made.stderr
    assert len((temp / "author.md").read_text().splitlines()) > 2
    assert "Canary run of the author's role" in (temp / "author-report.md").read_text()
    progress = run(temp / "progress.py", input=ran.stdout)
    assert progress.returncode == 0, progress.stderr
    # Another role has no canary.
    assert run(temp / "canary_agent.py", "x-2020", "verifier-1").returncode == 2

