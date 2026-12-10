"""Stand in for the agent in a canary run of attempt.yml.

    python tools/canary_agent.py PAPER ROLE --model MODEL

A canary run (attempt.yml's input `canary`) is a run of the workflow that costs no agent session and writes nothing
to the registry: every step before and after the agent runs as it does in an attempt, with this in the agent's place,
and the commit job stops before its push. It is for a change to the workflow or to the tools its steps use, which
the unit tests run from a checkout and the workflow runs from the runner (encore-registry issue 1149: a tool the
workflow copied without a module it imports failed 82 author runs after their agents had finished).

It does what an author's session leaves behind, in the least that makes the later steps do their work:

- an entry, entries/PAPER/entry.yaml, which the run's changes are collected from;
- the stamp of a clean run of that entry, executed/PAPER/.clean-run.json, made from the entry's hash as
  `tools/entry.py hash` prints it, so that the step that names the author's last run reads and compares it;
- Claude Code's stream-json on standard output (an init event, a message with a tool call, the tool's result, a
  last message and the result), which progress.py, flagged.py and transcript.py read.

Only the author's run has a canary. Run from the registry's checkout, as the agent is.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


def emit(event: dict) -> None:
    print(json.dumps(event), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paper")
    parser.add_argument("role")
    parser.add_argument("--model", default="canary")
    args = parser.parse_args()
    if args.role != "author":
        print(f"A canary run is of the author's role only, not {args.role}", file=sys.stderr)
        return 2

    emit({"type": "system", "subtype": "init", "session_id": "canary", "model": args.model,
          "permissionMode": "default", "cwd": str(Path.cwd()), "tools": []})

    entry = Path("entries") / args.paper
    entry.mkdir(parents=True, exist_ok=True)
    (entry / "entry.yaml").write_text(
        f"# Written by tools/canary_agent.py in a canary run of the workflow. Not an entry; never committed.\n"
        f"name: {args.paper}\ncanary: true\nnotebooks: []\n")
    command = f"python tools/entry.py hash {entry}"
    emit({"type": "assistant", "message": {"role": "assistant", "model": args.model, "content": [
        {"type": "text", "text": "Canary run: writing a stand-in entry and the stamp of a clean run of it."},
        {"type": "tool_use", "id": "canary-1", "name": "Bash", "input": {"command": command}}]}})
    ran = subprocess.run([sys.executable, "tools/entry.py", "hash", str(entry)], capture_output=True, text=True)
    emit({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "canary-1", "content": (ran.stdout + ran.stderr).strip()}]}})
    if ran.returncode != 0:
        emit({"type": "result", "subtype": "error_during_execution", "is_error": True, "num_turns": 1,
              "total_cost_usd": 0, "result": f"Canary run: `{command}` failed."})
        print(ran.stderr, file=sys.stderr)
        return 1

    executed = Path("executed") / args.paper
    executed.mkdir(parents=True, exist_ok=True)
    (executed / ".clean-run.json").write_text(json.dumps(
        {"hash": ran.stdout.strip(), "finished": time.time(), "results": []}) + "\n")
    last = (f"Canary run of the author's role on {args.paper}: a stand-in entry at {entry} and the stamp of a clean "
            f"run of it at {executed / '.clean-run.json'}. No agent ran and nothing is pushed.")
    emit({"type": "assistant", "message": {"role": "assistant", "model": args.model,
                                           "content": [{"type": "text", "text": last}]}})
    emit({"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "total_cost_usd": 0,
          "result": last})
    return 0


if __name__ == "__main__":
    sys.exit(main())
