# Dryad

- **Datasets.** A Dryad dataset, named by its DOI's suffix without the
  `dryad.` prefix: `10.5061/dryad.bvq83bkk9` is `DRYAD:bvq83bkk9`, in folders
  `dryad-bvq83bkk9` (Dryad DOIs ignore case). The registry's list,
  `targets/dryad.json`, is built from chosen DOIs by
  `tools/build_dryad_targets.py`, which reads each dataset's metadata, latest
  version and file list from the public API v2; for now it holds three datasets
  outside neuroscience, to test the pipeline on a general-purpose repository.
  The papers are the dataset's related works marked `primary_article` (and
  `preprint`); related works marked `software` are the paper's code, usually on
  Zenodo.
- **Versions.** The DOI always resolves to the latest version, and versions
  have no DOIs of their own. Each version has an id in the API
  (`/api/v2/versions/<id>`), which is `published_version` in the target list
  and pins it; a version's number (`versionNumber`) counts metadata edits as
  well as file changes, so it is not a pin. Record the version id under
  `dataset: version` and the DOI under `dataset: doi`, and give in the notebook
  header the digest of each file read that the file list gives: its SHA-256,
  or for an older file that Dryad lists with an MD5 only, its MD5.
  List the versions with `/api/v2/datasets/<url-encoded doi:...>/versions`.
- **Reading.** Metadata, versions and file lists are public:
  `https://datadryad.org/api/v2/datasets/doi%3A10.5061%2Fdryad.<id>` and
  `/api/v2/versions/<version id>/files`. Downloading a file is not:
  `/api/v2/files/<file id>/download` answers 401 without a bearer token, and
  the website's download links (`/downloads/file_stream/<file id>`) answer 403
  to scripts. A token comes from an API account, which a person makes from
  their Dryad account (an ORCID login), "My account", "API account"; its client
  id and secret are exchanged for a token, which lasts 10 hours, at
  `POST https://datadryad.org/oauth/token` (`grant_type=client_credentials`).
  The download answers 302 to a presigned URL in Dryad's S3 bucket, which
  answers 400 if the bearer header comes with it.
- **Staged, not streamed.** An agent's commands never see credentials (the
  workflows and `encore check` strip them), so an agent cannot download from
  Dryad. Before an agent starts, `tools/stage_files.py` (the adapter's
  `stage()`) downloads every file of the pinned version to
  `/tmp/dryad/<id>/<version id>/` and checks each against the SHA-256 the file
  list gives; the agent reads them there, in place, into memory
  (`pandas.read_excel` for the Excel workbooks most datasets hold, listing every
  sheet; `zipfile` for zips). The notebooks read the same paths. The
  credentials are the secrets `DRYAD_CLIENT_ID` and `DRYAD_CLIENT_SECRET` in
  the workflows that run agents and entries (`attempt.yml`, `check.yml`), and
  the same environment variables for `encore check`. The dataset's README
  (`README.md`, shown also on its page) describes the files and columns; there
  may be none, and a data dictionary may be a data file of its own
  (`Metadata.csv`).
- **Limits.** Dryad limits each user's requests, and every run shares one API
  account. Its published settings (`config/app_config.yml` in
  `datadryad/dryad-app`, read 2026-12-25) allow 100 file downloads an hour, 500
  a day and 3,000 in 30 days, and three downloads an hour of any one file. A
  request over a limit gets a 429 that names the time the limit clears
  (`RateLimit-Reset`). Staging waits until then and goes on, for up to 75
  minutes in all. A limit that clears later than that, such as the daily one,
  stops the run with a message that gives the time. The staged files are kept
  between a paper's runs in the registry's cache (`attempt.yml`), up to 2 GB
  for a paper, so that they are downloaded once and not for each role.
- **In an entry.** The entry names the dataset as `dryad:<id>/<version id>`
  under `related`, and gives in the notebook header the SHA-256 of each file
  read.
