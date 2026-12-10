# Canary runs

A canary run is a run of `attempt.yml` with a stand-in for the agent. It costs no agent session and writes nothing
to the registry. Every step before and after the agent runs as it does in an author's run.

## Purpose

The unit tests run the tools from a checkout. The workflow runs them on a GitHub runner, where some are copies in the
runner's temp folder and the checkout has no history. A change can pass every test and still fail in the workflow.
In v0.1.11, `attempt.yml` copied `tools/entry.py` without `tools/roots.py`, which it had come to import. Every
author run that left executed copies failed after its agent had finished: 82 runs in a day
([encore-registry issue 1149](https://github.com/encorescience/encore-registry/issues/1149)). A canary run fails at
the same step, in a few minutes, before the registry moves to the version.

## What it runs

`attempt.yml` takes the input `canary: true`, for the author's role. The run then differs from an attempt in seven
places:

| Step | In a canary run |
|---|---|
| The job's environment | None. An attempt's job has the `papers` environment, which holds the paper store's key and which a registry gives to its main branch only. A canary run is made from a pull request. |
| Put the papers under paper/ | Skipped. Without the key there is no paper to fetch, and the stand-in reads none. |
| Check the token, the permission mode and the agent's shell | Skipped. No agent starts, so no token is read. |
| Run the agent | Runs `tools/canary_agent.py`, from the copy in the runner's temp folder. |
| Keep the author's executed copies for its next session | Skipped. The stand-in's copies are not kept. |
| Check that a canary run's steps did their work | Added. It fails when a later step did not read what the stand-in left. |
| Commit to the attempt's branch | Stops before the commit and the push, and lists what it would have committed. |

The stand-in writes an entry, `entries/<paper>/entry.yaml`, and the stamp of a clean run of it,
`executed/<paper>/.clean-run.json`, and prints Claude Code's stream-json. The steps after it then hash the entry
with the workflow's own copy of `entry.py`, look for a flag in the stream, collect the changes, and export the
transcript and the report.

A canary run has a concurrency group of its own, so it never waits for an attempt on the same paper.

## Limits

- Only the author's role has a canary. The verifier's steps (running the entry's notebooks, packaging the
  materials), the recorder's and those of `papers.yml` are not covered.
- The agent itself, its sandbox and its token are not exercised.
- The paper store is not read (`tools/get_papers.sh`).
- The commit job's push is not exercised.

## In a registry

A registry calls it from a workflow of its own on pull requests that change `protocol.lock`, so that the pull
request that moves the registry to a version runs that version first:

```yaml
jobs:
  canary:
    uses: encorescience/encore-protocol/.github/workflows/attempt.yml@v0.1.13
    with:
      paper: tingley-2021
      role: author
      account: unverified
      canary: true
    secrets: inherit
```

The paper is any paper with a claims file on main. With `account: unverified` the
run also takes the step that looks for a flag in the stream.
