# EBRAINS

- **Datasets.** A dataset version in the EBRAINS Knowledge Graph. The registry
  names it by its DOI's suffix: `10.25493/Q0FG-1X8` is `EBRAINS:Q0FG-1X8`, in
  folders `ebrains-q0fg-1x8` (EBRAINS DOIs ignore case). The version's
  Knowledge Graph id, a UUID, is `kg_id` in the registry's list,
  `targets/ebrains.json`; its record is at
  `https://search.kg.ebrains.eu/instances/<kg_id>`, and its public metadata,
  with no account, at
  `https://search.kg.ebrains.eu/api/groups/public/documents/<kg_id>`. Only
  datasets whose files the data proxy lists without an account can be read;
  most EBRAINS datasets need a login.
- **The target list.** `tools/build_ebrains_targets.py` builds
  `targets/ebrains.json`. The Knowledge Graph's search needs an account, but
  every EBRAINS DOI (prefix `10.25493`) is in DataCite, which is public. The
  builder reads them all and keeps the datasets that name a paper (a DOI
  outside `10.25493` that the DOI's record relates as `IsDocumentedBy`, or
  among the publications of the Knowledge Graph record), whose files the data
  proxy lists anonymously, one version per dataset (the newest it serves).
  Of these candidates, the registry chooses which become targets in
  `targets/ebrains_choices.yaml`: each included dataset under the group it
  was chosen for, and each group left out with why. Reference atlases and
  maps with no findings to test are left out. `keep` copies a target of the
  current list unchanged. `--candidates FILE` writes every candidate, for
  choosing, and the builder warns of a candidate the choices do not name.
  The papers are titled from Crossref. A target lists its files (path, size
  and the object store's ETag) when it has at most 500, and gives the
  version's data descriptor, other versions, species, approaches and
  techniques.
- **Versions.** Each version has its own DOI and Knowledge Graph id, so either pins it. Record the
  version's name (`v1`) under `dataset: version` and its DOI under
  `dataset: doi`.
- **Reading.** List the files with
  `https://data-proxy.ebrains.eu/api/v1/public/datasets/<kg_id>?limit=500` (JSON,
  under `objects`). Read a file at
  `https://data-proxy.ebrains.eu/api/v1/public/datasets/<kg_id>/<file>`, which
  redirects to the object at CSCS; open it with `fsspec` and read it into memory
  (`scipy.io.loadmat` for MATLAB files, `h5py` for MATLAB 7.3 or HDF5). The
  data proxy answers no HEAD requests, so open files for reading only. Do not
  download whole files to disk. The dataset's data descriptor (a PDF among its
  files) describes them.
- **In an entry.** The entry names the dataset as `ebrains:<doi suffix>/<version>`
  under `related`.
