#!/usr/bin/env python3
"""The roles of one attempt, in the order they run, and what decides whether a role runs.

The one place the order is written. `encore check` (encore_science/run.py) follows it, and tests/test_sequence.py
holds sequence.yml, which GitHub needs written out job by job, to it.

    python tools/sequence.py            each role on a line: the role, its workflow, and when it runs

A role runs:

    always      in every attempt
    questions   when the author asked a reader about a suspected misreading of the claims file
    proposals   when the final revision proposed changes of outcome
    repeat      when the paper has an earlier attempt
"""

from __future__ import annotations

SEQUENCE = (
    ("claims", "always"),
    ("claims-check", "always"),
    ("author", "always"),
    ("answer", "questions"),
    ("author-answers", "questions"),
    ("verifier-1", "always"),
    ("author-revise-1", "always"),
    ("verifier-2", "always"),
    ("author-revise-2", "always"),
    ("verifier-3", "proposals"),
    ("author-revise-3", "proposals"),
    ("reconcile", "repeat"),
    ("recorder", "always"),
)
ROLES = tuple(role for role, _ in SEQUENCE)
READER = ("claims", "claims-check", "answer")   # the runs that write the claims file, made with papers.yml
# What only the registry does with a finished attempt; `encore check` stops before these.
REGISTRY_ONLY = ("reconcile", "recorder")


def workflow_of(role: str) -> str:
    return "papers.yml" if role in READER else "attempt.yml"


def after_author() -> list[tuple[str, str]]:
    """The roles that follow the author's run in a full check on one's own machine, each with when it runs."""
    return [(role, when) for role, when in SEQUENCE[ROLES.index("author") + 1:] if role not in REGISTRY_ONLY]


if __name__ == "__main__":
    for role, when in SEQUENCE:
        print(role, workflow_of(role), when)
