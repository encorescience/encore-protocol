"""Adapt Codex exec events for the progress and transcript tools pinned by the registry."""

import json

ASTRA = "gpt-6.3-astra"


def messages(event):
    """Keep public messages and tool calls. Omit reasoning and raw file diffs."""
    if event.get("type") != "item.completed":
        return
    item = event["item"]
    kind = item["type"]
    if kind == "agent_message":
        block = {"type": "text", "text": item["text"]}
    elif kind in ("command_execution", "file_change", "web_search"):
        if kind == "command_execution":
            name, args = "Bash", {"command": item["command"]}
        elif kind == "file_change":
            name, args = "Edit", {"path": [change["path"] for change in item["changes"]]}
        else:
            name, args = "WebSearch", {"query": item.get("query", "")}
        block = {"type": "tool_use", "id": item["id"], "name": name, "input": args}
    else:
        return
    yield {"type": "assistant", "message": {"content": [block]}}
    if kind == "command_execution":
        result = {"type": "tool_result", "tool_use_id": item["id"], "content": item.get("aggregated_output", "")}
        yield {"type": "user", "message": {"content": [result]}}


class Stream:
    """A partial turn must not count as a successful role on resume."""

    def __init__(self):
        self.completed = False

    def read(self, lines, prompt, err):
        yield json.dumps({"type": "user", "message": {"content": prompt}}) + "\n"
        for line in lines:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print("Skipped malformed Codex event.", file=err)
                continue
            kind = event.get("type")
            if kind in ("turn.failed", "error"):
                print(event.get("error", event.get("message")), file=err)
            if kind in ("turn.started", "turn.completed", "turn.failed"):
                self.completed = kind == "turn.completed"
            for message in messages(event):
                yield json.dumps(message) + "\n"
