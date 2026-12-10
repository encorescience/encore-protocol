# Encore protocol

This repository holds the protocol that Encore runs to test a paper's claims against its open data. The records it produces live in the registry, [encorescience/encore-registry](https://github.com/encorescience/encore-registry), and are published at [encorescience.org](https://encorescience.org).

## Contents

| Path | Holds |
| --- | --- |
| `docs/protocol.md` | The protocol: the roles, their order and the criteria each one applies. |
| `docs/agents/` | The prompt each agent role is given. |
| `docs/outside-runs.md` | How a whole attempt is made from encore-runner, or another organization's fork of it with its own Claude account, and taken into the registry. |
| `docs/canary.md` | A run of the author's workflow with a stand-in for the agent, which costs no session and writes nothing: for a change to the workflow or its tools, before a registry moves to it. |
| `schemas/` | The schemas of the claims, attempts and entries the protocol writes. |
| `tools/` | The code a run uses: prompt assembly, entry execution, the claims check, transcript cleaning and the archive adapters. `tools/roots.py` says where the protocol and the records are. |
| `encore_science/` | The `encore` command-line tool, published on PyPI as `encore-science`. The package carries `docs/`, `schemas/` and `tools/`. |
| `.github/workflows/` | The workflows that run one role of an attempt, called from the registry; the pull request that moves the registry to a new version; and the package's publishing. |

## Relation to the registry

The registry holds the records and names the protocol version it uses in its `protocol.lock` file. The tools keep the two apart: they read the protocol's own files beside themselves, and the records in a registry's checkout (`tools/roots.py`). The registry is the folder `ENCORE_REGISTRY` names, else the checkout the protocol is laid over, else the git checkout the command runs in.

The `encore-science` package carries the protocol. Installing a version of it installs that version's `docs/`, `schemas/` and `tools/`:

```
pip install "encore-science @ git+https://github.com/encorescience/encore-protocol@v0.1.12"
encore protocol                              # where the installed protocol is
encore tool entry.py check entries/<name>    # run one of its tools on the registry checkout you are in
ENCORE_PROTOCOL=~/dev/encore-protocol encore tool entry.py check entries/<name>
                                             # the same with a clone of this repository as it is, to try a change
```

The agent runs still read the protocol in their own checkout, so three things lay `docs/`, `schemas/` and `tools/` over a checkout of the registry, where its `.gitignore` keeps them out of its commits:

- The workflows `attempt.yml` and `papers.yml`, which the registry's workflows of the same names call at the pinned version. An attempt's branch keeps the protocol text it began with, from the `protocol.lock` on that branch. The tools always come at the version main names.
- The registry's `tools/protocol.sh`, for a checkout that needs the files in place.
- The `encore check` command, for a run on your own machine.

The tests run laid over the registry, as in CI, and the `package` job runs the installed package's tools on a registry checkout with nothing laid over it.

## Versions

A tag `v<major>.<minor>.<patch>` is a protocol version. Pushing one opens the pull request in the registry that moves it there (`bump-registry.yml`): it changes `protocol.lock` and the `uses:` lines of the registry's workflows that call `attempt.yml` and `papers.yml`, with the registry's `tools/bump_protocol.sh`. A reusable workflow's version cannot come from a file, so the version is written in both, and the registry's CI checks that they agree. The workflow needs the secret `REGISTRY_TOKEN`, a token that can write contents and pull requests in the registry; without it, run `tools/bump_protocol.sh <tag>` in a clone of the registry by hand.

A tag `encore-v<version>` publishes the `encore-science` package to PyPI (`publish-encore.yml`).

## History

These files were split out of the registry on 2026-11-23 with their history. A reference such as `encorescience/encore-registry#855` in an older commit message points to a pull request in the registry.

## License

Apache-2.0. See `LICENSE`.
