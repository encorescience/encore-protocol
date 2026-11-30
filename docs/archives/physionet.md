# PhysioNet

- **Datasets.** A published project on PhysioNet (`physionet.org`), the MIT
  Laboratory for Computational Physiology's repository of physiological
  signals and clinical data, named by its slug:
  `https://physionet.org/content/sleep-accel/1.0.0/` is
  `PHYSIONET:sleep-accel`, in folders `physionet-sleep-accel`. Most of it is
  outside neuroscience: ECG, gait, sleep, respiration, wearables, and tables
  from clinical studies. PhysioNet also holds software, challenges and
  models, and many projects are a resource with no single paper, so the
  registry's list, `targets/physionet.json`, is built from chosen slugs by
  `tools/build_physionet_targets.py`, which reads each project's metadata
  from PhysioNet's API (`https://physionet.org/api/v1/project/published/`)
  and its files from the version's `SHA256SUMS.txt`. The API names no paper,
  and a project's page gives its papers only as prose, so give the paper's
  DOI to the builder (`<slug>=<paper DOI>`): the research paper that reports
  findings from the data, not PhysioNet's own citation (Goldberger et al.
  2000) and not only a data descriptor.
- **Open access only.** Every project has an access policy. Only `Open`
  projects are targets: anyone can read their files without an account. A
  `Restricted` project needs a signed data use agreement, a `Credentialed`
  one a credentialed account, training in human subjects research and a
  signed agreement (MIMIC-IV, eICU, most clinical text and images), and a
  `Contributor Review` one its contributor's approval. An agent's commands
  hold no account, and the registry does not stage these files, because the
  agreements bind a person and forbid sharing the data. The builder refuses
  them, and the open demo subsets (`mimic-iv-demo`) are the way to test a
  method on such a project.
- **Versions.** A project is published in numbered versions (`1.0.0`), each
  with its own DOI (`10.13026/...`), and a published version's files do not
  change: a correction is a new version. The version number is
  `published_version` in the target list and pins it. The project also has a
  DOI of its own that resolves to the latest version (`core_doi`), and
  `https://physionet.org/content/<slug>/` and `/files/<slug>/` without a
  version follow the latest, so always give the version. The target list
  gives every version's DOI (`version_dois`), because a paper may cite any
  of them. Pin the version the paper cites, or the latest. Record the version
  under `dataset: version` and its DOI under `dataset: doi`.
- **Reading.** No account is needed. A version's files are at
  `https://physionet.org/files/<slug>/<version>/<path>`; for most projects
  that address redirects to the public bucket `physionet-open` on S3
  (`https://physionet-open.s3.amazonaws.com/<slug>/<version>/<path>`), and
  for the rest PhysioNet serves the file itself. Both answer range requests.
  Read tables whole (`pandas.read_csv(url)`), and open larger files with
  `fsspec.open(url, block_size=2**20)`, opening a zip in place with
  `zipfile`. Many projects are in WFDB format: a record is a header
  (`<name>.hea`), one or more signal files (`.dat`) and annotation files
  (`.atr`, `.qrs`, `.ecg` and others), and `RECORDS` lists the records. Read
  them with the `wfdb` package, always with the version in `pn_dir`:
  `wfdb.rdrecord("slp01a", pn_dir="slpdb/1.0.0")`,
  `wfdb.rdann("slp01a", "st", pn_dir="slpdb/1.0.0")`, and `sampfrom` and
  `sampto` for a part of a long record. Some signal files are EDF (`mne`,
  `pyedflib` on bytes read with `fsspec`). Do not download whole datasets to
  disk. The project's page describes the data (`description` in the target
  list is its abstract); a `README`, a data dictionary or a `legend` among
  the files often says more.
- **Checksums.** Each version publishes the SHA-256 of every file in
  `SHA256SUMS.txt` at the top of its files (one line a file:
  `<sha256> <path>`; the file does not list itself). The target list copies
  them, with each file's size, and records the SHA-256 of `SHA256SUMS.txt`
  itself (`checksums`). Check every file read whole against the list
  (`hashlib.sha256(data).hexdigest()`), and give in the notebook header the
  version and the SHA-256 of each file read.
- **In an entry.** The entry names the dataset as
  `physionet:<slug>/<version>` under `related`, and gives in the notebook
  header the SHA-256 of each file read.
