"""PhysioNet (physionet.org), physiological signals and clinical data from the MIT Laboratory for Computational
Physiology: docs/archives.md, "PhysioNet".

A dataset is a published PhysioNet project, named by its slug (https://physionet.org/content/sleep-accel/1.0.0/ is
PHYSIONET:sleep-accel, folder physionet-sleep-accel). A project is published in numbered versions (1.0.0), each
with its own DOI (10.13026/...) and files that do not change; published_version is the version number, which pins
it. Each version publishes the SHA-256 of every file in SHA256SUMS.txt, which the target list copies, so a file read
whole is checked against it.

Only open-access projects are targets: anyone can read their files without an account. A project that PhysioNet
marks restricted, credentialed or contributor-review needs a signed data use agreement, training or an approved
account (MIMIC-IV, eICU and most clinical text), which an agent's commands cannot hold, and the registry does not
stage them: tools/build_physionet_targets.py refuses them. So agents read the files directly: no stage(), no
secrets.
"""

from . import Archive

ARCHIVE = Archive(
    key="physionet", label="PHYSIONET", name="PhysioNet", url="https://physionet.org/content/{id}/",
    access=("Read the files of the pinned version ({published_version}, DOI {doi}) anonymously, as docs/archives.md "
            "says under \"PhysioNet\". The target list gives every file with its path, size and SHA-256, copied "
            "from https://physionet.org/files/{id}/{published_version}/SHA256SUMS.txt. Read each file from "
            "https://physionet.org/files/{id}/{published_version}/<path>, which for most projects redirects to the "
            "public bucket physionet-open on S3, with pandas or fsspec (block_size=2**20), into memory, and check "
            "its SHA-256 against the list when you read it whole. Read a WFDB record (.hea with .dat and "
            "annotation files) with the wfdb package, giving pn_dir=\"{id}/{published_version}\" so that it reads "
            "this version. Start from the project's page, its description in the target list, and a README, "
            "RECORDS or data dictionary among the files. Do not download whole datasets to disk, and do not read "
            "https://physionet.org/files/{id}/ without the version, which follows the latest."),
    list="physionet.json", builder="tools/build_physionet_targets.py",
    hosts=("physionet.org", "*.physionet.org", "*.amazonaws.com"),
)
