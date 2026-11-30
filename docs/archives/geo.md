# GEO

- **Datasets.** A series in NCBI's Gene Expression Omnibus
  (`www.ncbi.nlm.nih.gov/geo`), named by its accession, which ignores case:
  `GSE85149` is `GEO:GSE85149`, in folders `geo-gse85149`. GEO holds
  functional genomics data: expression arrays, RNA-seq, single-cell, ChIP-seq
  and methylation, most of it outside neuroscience. A series groups samples
  (`GSM` accessions) measured on platforms (`GPL`). A SuperSeries groups other
  series, and a paper often cites it in place of its parts, so the target
  list gives the SuperSeries a series belongs to (`superseries`). The
  registry's list, `targets/geo.json`, is built from chosen accessions by
  `tools/build_geo_targets.py`, which reads each series' SOFT text and its
  file listings. A series names its papers by PubMed ID
  (`!Series_pubmed_id`), which the builder turns into DOIs. Give the paper's
  DOI to the builder (`GSE<n>=<paper DOI>`) when the series names none or
  names the wrong one.
- **What is not a target's files.** Raw sequencing reads are in SRA, not
  GEO; a series links to them (`!Series_relation = SRA: ...`), but they are
  large and not listed. Controlled-access human data is in dbGaP and needs
  an approved request; it is never a target's files. An agent works from
  what GEO itself holds: the processed data in the supplementary files and
  the series matrix.
- **Versions.** A series is not versioned. NCBI records the date it was
  last updated (`!Series_last_update_date`), and the submitter can replace
  files without a new accession. The builder pins a series by that date
  (`published_version`, as `YYYY-MM-DD`) and by the size and modification
  time of every file it lists, and records the SHA-256 of every file it read
  whole (`--hash-mb` sets the largest; a larger file has `sha256: null`).
  GEO publishes no checksums of its own. A submitter's file whose size,
  modification time or SHA-256 no longer matches the list means the series
  has changed since it was pinned: the agent says so and stops, and the list
  is built again. The series matrix is the exception: NCBI rebuilds it from
  the series' records from time to time, long after the last update (the
  matrix of GSE85149, last updated in 2016, is dated 2026), so the list
  marks it `regenerated`, and a matrix that differs from the list is read
  all the same, with the copy read noted in the notebook. Record
  the date under `dataset: version`, and under `dataset: modified` the
  latest modification time of the files read. A series has no DOI.
- **Reading.** No account is needed. All files are on NCBI's public file
  server over HTTPS, which answers range requests. A series' files are under
  `https://ftp.ncbi.nlm.nih.gov/geo/series/<GSE…nnn>/<GSE>/`, where the
  middle folder is the accession with its last three digits replaced by
  `nnn` (`GSE85nnn/GSE85149`): its supplementary files in `suppl/` and its
  series matrix (`<GSE>_series_matrix.txt.gz`, one for each platform, as
  `<GSE>-<GPL>_series_matrix.txt.gz`) in `matrix/`. Each sample's
  supplementary files are under
  `https://ftp.ncbi.nlm.nih.gov/geo/samples/<GSM…nnn>/<GSM>/suppl/`. A
  series' `<GSE>_RAW.tar` bundles the samples' files, and `filelist.txt`
  beside it names them; the target list gives each at its sample's own
  address and leaves out the tar, so read them there. Read tables whole
  (`pandas.read_csv(url, sep="\t", compression="gzip")`), and larger files
  with `fsspec.open(url, block_size=2**20)`; open a `.tar` in place with
  `tarfile` on that file object. The series matrix holds the samples'
  characteristics in its `!Sample_` header lines and, for arrays, the
  processed values in its table; `GEOparse` reads it, and the SOFT text
  (`acc.cgi?acc=<GSE>&targ=all&form=text&view=brief`) gives the same
  metadata. A platform's annotation (probe to gene) is the platform's SOFT
  text (`acc.cgi?acc=<GPL>&targ=self&form=text&view=full`). Many array
  series give raw files (Affymetrix `.CEL.gz`, Illumina `.idat`) whose
  standard processing is in R and Bioconductor; where no Python reader
  reproduces that processing, use the processed values the series gives and
  say so. Do not download raw reads from SRA, and do not download whole
  datasets to disk.
- **In an entry.** The entry names the dataset as
  `geo:<GSE>/<last update date>` under `related`, and gives in the notebook
  header the size, modification time and SHA-256 of each file read.
