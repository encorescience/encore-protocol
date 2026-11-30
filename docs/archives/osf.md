# OSF

- **Datasets.** A public project, component or registration on OSF
  (`osf.io`), the Open Science Framework of the Center for Open Science, named
  by its GUID: `https://osf.io/qpc2d/` is `OSF:qpc2d`, in folders `osf-qpc2d`.
  GUIDs are five characters and ignore case. A project's DOI, when its owners
  have had one minted, is `10.17605/OSF.IO/<GUID>`; a registration always has
  one. Most public OSF projects hold study materials, preregistrations or
  course pages rather than data, so the registry's list, `targets/osf.json`,
  is built from chosen GUIDs by `tools/build_osf_targets.py`, which reads each
  project's metadata, files and papers from OSF's public API v2. A project
  rarely names its paper in its metadata. The builder takes the papers from a
  registration's article DOI and from the preprints (PsyArXiv and the other
  OSF preprint servers) that name the project as their supplemental
  materials, with the journal article each preprint was published as;
  otherwise give the paper's DOI to the builder (`<GUID>=<paper DOI>`). A
  preprint's GUID may also be given: the builder takes the project it links.
- **Components.** A project can hold components, each a node with its own
  GUID, files, contributors and sometimes its own DOI, nested to any depth. A
  dataset is often spread across them (one component per experiment, or one
  for data and one for code). The builder lists the files of every public
  component below the project with the component's GUID first in the path
  (`xyz23/licks.csv`), and the components themselves, with their titles,
  under `components`. A component can also be a target of its own.
- **Versions.** A project is not versioned as a whole. Each file in OSF
  Storage keeps its own numbered versions, with an MD5 and a SHA-256 for each,
  and an older version stays downloadable. So the target list pins a dataset
  file by file: each file's `version` and hashes, as the builder read them.
  `published_version` is the time the project was last modified when the list
  was built (`date_modified`), which changes with any edit, files or not, so
  it dates the list rather than pinning anything. A registration is a frozen
  copy of a project, its files and components, and its `published_version` is
  the time it was registered. Record `published_version` under
  `dataset: version` and the DOI, if any, under `dataset: doi`, and give in
  the notebook header the version and SHA-256 of each file read.
- **Reading.** Everything in a public project is readable with no account.
  The API is JSON:API: an item's related listings are at
  `relationships.<name>.links.related.href`, and a listing is paged, with the
  next page at `links.next` (`page[size]=100` is the largest page). List a
  project's storage providers at `https://api.osf.io/v2/nodes/<GUID>/files/`
  (`registrations/` for a registration); each provider's top folder, and each
  folder in it, lists its items at its `relationships.files` address. A
  file's attributes give its `materialized_path`, `size`, `current_version`
  and `extra.hashes` (`md5`, `sha256`), and its `links.download` is an
  address on `osf.io` (`https://osf.io/download/<id>/`). That address
  redirects to WaterButler on `files.osf.io` (or a regional host such as
  `files.de-1.osf.io`), which redirects in turn to OSF's object storage on
  Oracle Cloud (`*.compat.objectstorage.<region>.oraclecloud.com`), where
  range requests work. Add `?version=<n>` to the download address to read a
  given version; a version that does not exist gives 400 Bad Request. The
  sizes of every version are at `https://api.osf.io/v2/files/<id>/versions/`,
  and their hashes at the WaterButler address with `?revisions` added. Open
  the file with `fsspec.filesystem("http").open(url, block_size=2**20,
  size=<size>)` and read it into memory; do not download whole files to
  disk. Give the size: WaterButler answers a HEAD request with the size of
  the file's first version, whatever version is asked for, and fsspec, left
  to find the size that way, stops reading a later version that is larger at
  the first version's size, with no error. Check the SHA-256 of what you read
  against the target list. `pandas.read_csv(url)` reads the whole file with
  one request and is not affected. The project's wiki
  (`/nodes/<GUID>/wikis/`) and a README among its files, when there is one,
  describe the data; the description in the target list is the project's
  own.
- **Registrations.** A registration's files are copies with ids of their
  own, each at version 1, so their download addresses never change. In
  recent registrations the files of OSF Storage sit under a folder named
  `Archive of OSF Storage/`, which the target list keeps in their paths; in
  older ones they sit at the top. A registration's contributors are those of
  the project when it was registered.
- **Storage add-ons.** Besides OSF Storage (`osfstorage`), a project can link
  folders from GitHub, Google Drive, Dropbox, Box, Figshare, Amazon S3 and
  others. Their files are listed and read through the same API, named in the
  target list with the provider first (`github/analysis.py`), but OSF does not
  version them: what an add-on folder holds can change with no new version,
  and its files may have no size or hashes. The API still gives such a file a
  `current_version` of 1, but its download address answers `?version=1` with
  404 Not Found, so the target list gives it no version; read it at its
  download address as it is. The builder warns when a project has such
  files. A GitHub, GitLab or Bitbucket add-on is listed under `code`.
- **In an entry.** The entry names the dataset as
  `osf:<GUID>/<published_version>` under `related`, and gives in the notebook
  header the version and SHA-256 of each file read.
