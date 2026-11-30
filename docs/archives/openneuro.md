# OpenNeuro

- **Datasets.** An OpenNeuro dataset, named by its accession number:
  `https://openneuro.org/datasets/ds002778` is `OPENNEURO:ds002778`, in folders
  `openneuro-ds002778`. Every dataset is in BIDS, mostly human MRI, EEG, MEG
  and iEEG. The registry's list, `targets/openneuro.json`, is built from
  chosen accession numbers by `tools/build_openneuro_targets.py`, which reads
  each snapshot's metadata and file tree from OpenNeuro's GraphQL API and
  records its layout (how many files of each BIDS kind, with their sizes),
  the BIDS validator's errors, whether it has events files and derivatives,
  and its top-level files with their checksums; for now it holds three
  datasets with a paper in PubMed Central, one each of scalp EEG, iEEG and
  fMRI, to test the pipeline on OpenNeuro. A dataset names its paper in
  several places, none required: the paper DOI fields of OpenNeuro's metadata
  (`associatedPaperDOI`, and `openneuroPaperDOI`, which is often a whole
  citation), and `ReferencesAndLinks` and `HowToAcknowledge` in
  `dataset_description.json`, as DOIs, PubMed links, journal links or bare
  citations. The builder reads DOIs, PubMed ids and Nature links from all of
  them; otherwise give the paper's DOI to the builder (`<id>=<paper DOI>`).
- **Versions.** A snapshot, tagged `1.0.5` (older datasets also have
  `00001`-style tags), is fixed, and has its own DOI,
  `10.18112/openneuro.<id>.v<tag>`, and a git commit (`git_commit` in the
  target list): each dataset is a DataLad dataset, mirrored on GitHub as
  `OpenNeuroDatasets/<id>` with a tag per snapshot. The tag is
  `published_version` in the target list and pins it. Record the tag under
  `dataset: version` and the snapshot DOI under `dataset: doi`. The draft
  can change, and so can the bucket's unversioned keys, which hold the latest
  snapshot. OpenNeuro's own size for a snapshot leaves out `derivatives/`,
  which can be most of the data (`size_gb` in the target list counts them;
  `snapshot_size_gb` does not).
- **Reading.** Everything is public, with no account. List a snapshot's files
  by POSTing a query to `https://openneuro.org/crn/graphql`:

  ```graphql
  { snapshot(datasetId: "ds002778", tag: "1.0.5") {
      description { Name ReferencesAndLinks HowToAcknowledge }
      files(recursive: true) { filename size annexed directory id urls } } }
  ```

  Each file's `urls[0]` is pinned to that snapshot: a large (git-annex) file is
  an S3 object version in the public bucket `openneuro.org` (us-east-1),
  `https://s3.amazonaws.com/openneuro.org/<id>/<path>?versionId=<version>`,
  sometimes under another dataset's prefix when the file is shared; a small
  file kept in git (TSV, JSON, README) may instead be
  `https://openneuro.org/crn/datasets/<id>/objects/<git blob>?filename=<path>`.
  Use the URL as given. Read TSV and JSON files whole
  (`pandas.read_csv(url, sep="\t")`, `json.load`); open large files with
  `fsspec.open(url, block_size=2**20)`, which reads ranges of the S3 object
  version, and read only what a claim needs (`mne` reads EDF and BDF headers,
  `nibabel` NIfTI headers). The git object addresses answer no range
  requests. Do not download whole files or datasets to disk; imaging files
  (NIfTI) and recordings run to hundreds of megabytes each. `s3fs` with
  `anon=True` and `version_aware=True` reads the same object versions, and
  `datalad` or git-annex clones the GitHub mirror at the snapshot's tag, but
  neither is needed.
- **Checksums.** A file's `id` is its checksum: for an annexed file, a
  git-annex key, `MD5E-s<size>--<md5>.<ext>` or `SHA256E-s<size>--<sha256>.<ext>`;
  for a file in git, the git blob's SHA-1 (`sha1(b"blob <size>\0" + content)`,
  `git hash-object`). Give in the notebook header the snapshot's tag and the
  `id` of each file read. (The S3 ETag is an MD5 only for objects uploaded in
  one part, so do not rely on it.)
- **BIDS.** Start from `dataset_description.json`, the `README`,
  `participants.tsv` and its `participants.json`, then the task's `*_events.tsv`
  files and their JSON sidecars (`*_events.json`, `*_bold.json`, `*_eeg.json`),
  which a BIDS inheritance rule lets sit at the top level for all subjects.
  Behaviour is in `*_events.tsv` (trial conditions, responses, response
  times), in `*_beh.tsv`, or in `participants.tsv` (scores, ages); some
  datasets have none (a movie-watching fMRI study, a resting-state EEG one
  with only trigger codes), and their README may then describe the design in
  prose. Processed data, when any, are under `derivatives/<pipeline>/`, not
  always in BIDS. The BIDS validator's warnings are common and usually
  harmless; its errors (a missing coordinate system, a wrongly typed TSV
  value) are worth checking against the files read.
- **In an entry.** The entry names the dataset as `openneuro:<id>/<tag>`
  under `related`, and gives in the notebook header the `id` of each file read.
