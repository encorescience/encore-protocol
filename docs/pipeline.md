# The pipeline

Each dataset goes through a fixed series of steps. Each step reads files that
earlier steps wrote and writes its own, so a step can run on its own, with its
own model, and with only the access it needs. A dataset can be in any archive
([archives.md](archives.md)); its files are under its folder name, the
identifier on DANDI and `<archive>-<id>` otherwise. The runner keeps one state per
dataset per step, and the dashboard's Pipeline page shows them.

## Steps

| # | Step | Reads the paper | Runs as | Writes |
|---|---|---|---|---|
| 1 | Triage and paper match | yes | a person (triage); script, then an agent where the script cannot decide, in the `papers` environment (paper match) | `papers/triage.yaml`: a person's corrections to the papers a target names; `papers/match/<folder>.yaml`: whether each paper left is the paper behind the data |
| 2 | Paper text | yes | script, and a person for closed papers | the paper store (below); `papers/manifest.yaml` |
| 3 | Claims | yes | agent, `papers` environment | `claims/<folder>/<doi>.yaml` |
| 4 | Claims check | yes | a second agent, `papers` environment | `checks` at the end of the claims file |
| 5 | Attempt | yes | agent (author), `papers` environment | the entry, the attempt record |
| 6 | Verification | yes | agents (verifier rounds, revisions), `papers` environment | the record's verifications |
| 7 | Questions | yes | a reader, `papers` environment | answers in `questions/<folder>.yaml`, and amendments to the claims |
| 8 | Confirmation | no | CI | executed notebooks, passing checks |
| 9 | Record | no | agent (recorder) | pilot notes; merged |
| 10 | Report | no | script, sent by a person | issues to the dataset's owners |
| 11 | Upkeep | depends | runner | deprecation; repeat attempts, made blind and then reconciled with the attempt before (agent `reconcile`, after verification; [protocol](protocol.md), "Repeat attempts") |

New targets come from the [Track DANDI](https://github.com/encorescience/encore-registry/blob/main/.github/workflows/targets.yml)
workflow. Every day it rebuilds `targets/dandisets.json` from the archive. When
the list has changed, it opens or updates a pull request that says what
changed: new dandisets that name a paper, papers added to existing targets
(an attempted one needs claims for each new paper), and new published versions
of attempted dandisets, which are candidates for a repeat attempt. Merging the
pull request puts the new targets in the runner's queue.
A person asks for a particular attempt, such as a repeat after a conversion was
fixed, with a run request ([queue.md](https://github.com/encorescience/encore-registry/blob/main/docs/queue.md)); requests run before the
targets the runner chooses itself.

## Paper match

An archive's metadata names papers loosely: a review cited as background, a
sister project's paper, a paper whose data were deposited as another dataset, a
mistyped DOI. The relation it gives is no guide either: `Describes` is often
meant as `IsDescribedBy`, and even `IsDescribedBy` can point to a paper whose
figures rest on other sessions. An attempt on such a paper tests its claims on
data that are not the dataset, or on nothing.

So before the claims are read, each paper a target names (after the corrections
in `papers/triage.yaml`) gets a verdict in `papers/match/<folder>.yaml`:
`primary` (the dataset is the paper's data), `partial` (it holds part of it),
`other_data` (a research paper whose data are elsewhere; `data_in` says where),
`background`, `not_a_paper` or `wrong_doi`. `tools/paper_match.py` settles a
paper as `primary` from its text alone when the text carries its title and
names this dataset and no other one, or when the archive says the paper
describes the dataset (`IsDescribedBy`) and the paper names no dataset at all.
Every other paper goes to an agent (`paper-match`,
[docs/agents/paper-match.md](agents/paper-match.md)), which reads the paper's
data statement and Methods and the dataset's archive metadata and file paths,
never its data, and writes each verdict with a reason and quoted evidence. The
runner (`chain.sh`) runs the match when main has none for the dataset and puts
it straight on main (`tools/runner/merge_match.sh`).

An attempt uses the paper triage names, else the first `primary` paper, else
the first `partial` one. A dataset left with no usable paper is held: the chain
stops and opens an issue, and the runner takes it no more, until a person reads
the verdicts and either confirms them (`confirmed: true` on each) or corrects
one (`verdict`, with `by:` their name). A confirmed one shows on the site as "No
matching paper"; the paper's data, when `data_in` names a dataset, may be a
target of its own. As a last guard, a claims file whose claims, link claims
aside, are mostly on data elsewhere stops the chain before its checkpoint.

To fill in the matches for every target, attempted or not, run a runner with
`MATCH_ONLY=1` (`tools/runner/run_queue.sh`).

Steps 3 and 4 fix every claim and its method from the paper before anyone
analyses the data: the claims agent never sees the dataset's contents. The
author reads the paper to understand the claims, but cannot change a claim's
statement, expected values or criterion. When the claims file does not say a
method detail the attempt needs, the author takes it from the paper and cites
the passage. Where the paper leaves the detail open, the author runs every
reading, adopts the best-supported one as a stated assumption (or blocks the
claim as `methods_underspecified` when no choice is defensible), and records
the question for the paper's authors in the claim's notes and the attempt's
findings. Only when the author or a verifier believes the claims file misreads
the paper is a question written, citing the passage, in
`questions/<folder>.yaml`. It goes to step 7, where a reader decides whether to
amend the claims file; once it is answered, the attempt resumes from the claims
file.

When the claims check says the file is ready, the runner commits the claims
file straight to `main`, with no pull request, once it validates against its
schema (`tools/runner/merge_claims.sh`), ahead of the
attempt: a checkpoint that fixes the claims, and their methods, in the record
before any analysis of the data is merged. The Pipeline page shows them as
done from then on. The attempt goes on in its branch; when it is merged, git
drops the claims change `main` already has. A deprecated attempt is not held
to the claims file that replaces its own.

When a dataset's paper is a preprint that has since been published in a journal,
the publication replaces it: `papers/triage.yaml` lists the preprint under
`not_papers` and the publication under `papers`, and the paper store holds the
publication's text and supplement. An attempt whose claims were read from the
preprint is deprecated, and its claims file is removed. The runner takes a
dataset whose latest attempt is deprecated as it takes one with no attempt, and
reads its claims again before the new attempt.

## Access

The papers are kept in a private repository, `encorescience/registry-papers`.
Only jobs that declare the GitHub environment `papers` can read it: the
environment holds a read-only deploy key for it and may be used only by
workflows on `main`. Every agent job declares it, and `tools/get_papers.sh`
copies the dataset's papers to `paper/` and deletes the key before the agent
starts. Only steps 3, 4 and 7 may change the claims file; `paper/` is never
committed, and every transcript leaves out everything under it. Claims files quote the paper only in short passages.

## Accounts

Agent runs use one of two subscription accounts: one verified for sensitive
life-science work (`CLAUDE_CODE_OAUTH_TOKEN`) and one that is not
(`CLAUDE_CODE_OAUTH_TOKEN_UNVERIFIED`). The workflows take an `account` input,
`verified` by default. The runner tries each role on the unverified account
first. On that account, `tools/flagged.py` reads the run's output after the
agent stops: a refusal, a switch away from the model asked for, or an error
naming the usage policy means the run was flagged. A flagged run commits
nothing and fails with `FLAGGED`. The runner then puts the branch back and
runs the role again on the verified account, along with the dataset's
remaining roles. A missing unverified token (`UNVERIFIED-UNAVAILABLE`) is
treated the same way. The recorder reads no paper, so it starts on the unverified account even for a
dataset whose paper was flagged. Each
run's commit records its account.

A run on the verified account is kept when a fallback model answered some of
its requests. Its commit then has a line `Also answered by:` that names the
model, its transcript says the same under its first line, and a submission
from an outside run carries it as `answered_by`. The `model` in an attempt's
provenance is still the one asked for.

## A paper with several datasets

A paper's data are often in more than one dataset. The paper is tested on all of them, each a dataset in its own
right with its page, and none is read as outside data. Three things keep the list complete:

- **Before an attempt.** The runner's chain looks for every target that names the paper and has no paper match
  yet, and runs their paper matches first (`tools/runner/describe.py siblings`). A dataset that matches is listed
  for the paper, and the paper's claims are then read again for all of its datasets.
- **When a list is built by hand.** `tools/build_sparc_targets.py` adds every other SPARC dataset that names a
  paper of the list. For the other archives whose lists are chosen by hand, look for the paper's other deposits when
  adding one.
- **During an attempt.** An author who finds a dataset the paper deposited, and that the paper is not listed on,
  says so in its report (`docs/protocol.md`, "Author", step 4). Add the dataset to its archive's target list and
  to `papers/datasets/<paper>.yaml`, and queue the paper again.

What a paper's attempt used that is not a dataset of the paper (code, supplementary files, another group's data,
a table from a web page) is listed on its page as "Other data and code used".

## The paper store

`encorescience/registry-papers` holds, per dataset:

```
<folder>/
  <doi as a file name>.txt      the full text: main text, Methods, supplement; cleaned
  <doi as a file name>.pdf      the PDF it came from, in Git LFS, when there is one
  <doi as a file name>.supp.pdf a supplement PDF, in Git LFS
```

Each text file starts with a header: the DOI, the version (the version of
record, or a preprint version), the source (Europe PMC, PubMed Central,
bioRxiv, the publisher's PDF), the date and the extractor. Open papers are
stored too, so that no run depends on a publisher's rate limits. The claims job
reads the text; it opens a PDF page only to read a figure or a table that the
text garbles.

`papers/manifest.yaml` in this repository, which is public, records for each
target paper whether its full text is in the store, from where, and what is
missing (the paper, a supplement), without any of the text. The dashboard reads
it; it is the list of papers a person needs to supply. The `Paper manifest`
workflow (`manifest.yml`) rewrites it from the store every hour, and when the
targets change, so a paper added to the store shows as stored within the hour.

## State

A step's state is read from the repository where it can be: the target, the
manifest, the claims file and its check record, the attempt branch, the record
and its verifications, the merge, a deprecation. The runner's queue holds only
what is waiting to start. The Pipeline page shows one row per dataset and one
column per step, each cell done, running, failed, or waiting on a person (a
paper to supply, a question, an issue to send), with counts per column.
