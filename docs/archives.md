# Archives

The registry tests papers against data in public archives. It began with one,
the DANDI Archive. The protocol is written for any archive. What is particular
to an archive (how its datasets are named, versioned and read) is on its own
page, `docs/archives/<key>.md` ([dandi.md](archives/dandi.md) for DANDI), and
an agent is pointed to its archive's page. Older records cite a section of
this file (`docs/archives.md, "Dryad"`): that section is now
[archives/dryad.md](archives/dryad.md).

A dataset is keyed as `<archive>:<id>` and shown as `<LABEL>:<id>`, for example
`DANDI:000003`. Its files in this repository (`claims/`, `questions/`,
`transcripts/`, the `attempt/` branch, the paper store) are under its folder
name: the identifier alone for DANDI, which the registry began with, and
`<archive>-<id>` for any other archive. Each archive is an adapter, a module in `tools/archives/` ("Adding an archive",
below), and `tools/datasets.py` turns one form of a dataset's name into another.
The workflows take a dataset in any of these forms.

## Local and remote (`encore check`)

Two kinds of dataset exist only inside a run of `encore check`
([encore.md](encore.md)), and never in the registry's record: `local`, a
directory on the machine running it, and `remote`, files at a URL. The run
writes `targets/local.json` into its own copy of the registry, with the path or
URL and a fingerprint of the files, which stands in for a version. How agents
read them is in [protocol.md](protocol.md), "Local and remote datasets".

## Adding an archive

Each archive is an adapter: one module in `tools/archives/`, which defines
`ARCHIVE = Archive(...)` (see `tools/archives/__init__.py`, and
`tools/archives/crcns.py` for the simplest), with a page in `docs/archives/`
and tests in `tests/archives/`. Nothing else lists the archives: the site, the
Pipeline page, the paper store, paper matching, the runner and `encore check`
take them from the adapters. So an archive is added in new files only, and
two archives can be added at once without touching the same file.

1. Write the module, `tools/archives/<key>.py`. Give the archive's key (the
   first part of a dataset's key and folder name), its label and name, the
   address of a dataset's page, the target list's file name, the sentence
   agents get about reading a dataset (with a target's fields as `{field}`,
   pointing to `docs/archives/<key>.md`), the hosts an agent's commands must
   reach, and whether its identifiers ignore case.
2. Say how a paper's text names one of its datasets, for
   `tools/paper_match.py`: `names`, each a pattern whose first group is the
   identifier (its page, its DOI), `also_named` for the forms a target's
   fields add (the DOIs of its other versions), and `bare_id=False` when the
   identifier alone, found anywhere in the text, does not name it (an ordinary
   word can spell it). An archive with none of these is named by its
   identifier anywhere in the text.
3. If agents cannot read its files directly (the archive needs credentials, as
   Dryad does), give the module a `stage(target, root)` that downloads the
   pinned version's files to `root/<archive>/<id>/<version>/` and checks them,
   and list the environment variables it needs in `secrets`. Add those secrets
   to the staging steps of `attempt.yml` and `check.yml`, and to the
   repository's secrets. The access sentence then points agents to the staged
   directory.
4. Write the builder of its target list, `tools/build_<key>_targets.py`, and
   name it in the module (`builder`), or write the list by hand. The builder
   is part of the protocol, beside the adapter whose fields it writes; laid
   over the registry, it writes the list to the registry's `targets/`, where
   the list itself is kept. Each target needs an `id`, a `name` and its
   `papers` (DOI, title, whether a preprint), as in `targets/dandisets.json`,
   and whatever field pins a version (`published_version`). DANDI's list is
   the exception: the registry's own `tools/build_targets.py` rebuilds it
   every day.
5. Write its page, `docs/archives/<key>.md`, as for DANDI: what a dataset and
   a version are, how to pin one, how to read files without downloading them,
   and how an entry names it.
6. Write its tests, `tests/archives/test_<key>.py`: how a dataset is named and
   read, what its targets hold, how a paper names it, and what its builder
   writes, without the network.
   `tests/archives/test_adapters.py` checks every adapter has a page and tests.
7. Give attempts on it the archive's name in their `dataset` block (`archive`,
   `id`, `version`, and `doi` or `modified`), and give entries a relation
   `<archive>:<id>/<version>`.
