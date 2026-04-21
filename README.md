# DNASign: Digital Nucleotide Authentication Signature

## Objective
This project provides a cryptographic signature-based scheme for ensuring data integrity when sharing nucleotide sequences online. 
The state-of-the-art methods, user authentication via user ID (e.g. ORCID) and file integrity check via checksum, do not offer
user verification or assured integrity (e.g. checksums can be recalculated by adversaries).

This solution supports FASTA and FASTQ genomic data files, but its design provides a model for broader application.   

# Installation

Follow these steps to install **DNASign** in a clean Python environment.

## Prerequisites
- Git
- Python **3.12+** (recommended)
- (Recommended) Docker & Docker Compose if you plan to run the full stack

## Steps

1. **Clone the repository**
   ~~~bash
   git clone http://gitlab.local/dnasign/dnasign.git
   cd dnasign
   ~~~

2. **Create and activate a virtual environment**

   - macOS/Linux
   ~~~bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   ~~~

   - Windows (PowerShell)
   ~~~powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   ~~~

3. **Install DNASign**
   - Standard install:
     ~~~bash
     pip install .
     ~~~
   - Editable (developer) install:
     ~~~bash
     pip install -e .
     ~~~

4. **Import sample data (optional, only required for verification)**

   - Add the decompressed sample data included with the latest release to the `dnasign/data/sample_data` folder.
   - Sample command (if `samples.tar.gz` is in the same directory as `dnasign`):
     ~~~bash
     tar -cxvf samples.tar.gz dnasign/data/tar.gz
     ~~~

# Verification

Below are two end-to-end checks, one for **ingress** (MITM between *sequencer → repository*) and one for **egress** (MITM between *repository → user*).

> `./run.sh` starts stacks **detached** by default.
> If you prefer foreground logs, add `-n` (e.g., `./run.sh ingress -n`) and run tests from a second terminal.

## Ingress path (sequencer → MITM → repository)

1. From the project root:
   ~~~bash
   ./run.sh ingress
   ~~~
2. Run the ingress-compatible tests:
   ~~~bash
   cd tests
   pytest --mode ingress
   ~~~
   **Expected Results:** All tests pass; `test_egress_mitm.py` is **skipped** (not run).
3. Tear down the ingress stack:
   ~~~bash
   cd ..
   docker compose -f docker-compose.yml -f docker-compose.ingress.yml down --remove-orphans
   ~~~
   *You can skip this teardown if you’re about to start the egress stack; `./run.sh egress` will tear down ingress for you.*

## Egress path (repository → MITM → user)

1. From the project root:
   ~~~bash
   ./run.sh egress
   ~~~
2. Run the egress-compatible tests:
   ~~~bash
   cd tests
   pytest --mode egress
   ~~~
   **Expected Results:** All tests pass; `test_ingress_mitm.py` is **skipped** (not run).
3. Tear down the egress stack:
   ~~~bash
   cd ..
   docker compose -f docker-compose.yml -f docker-compose.egress.yml down --remove-orphans
   ~~~

> Tip: If you start with `./run.sh ingress -n` or `./run.sh egress -n`, stop with `Ctrl+C` in that terminal when finished.

## Directory Structure
~~~text
.
├── data
│   ├── keys
│   │   └── keys.json  # in memory storage for key pairs
│   ├── sample_data
│   │   ├── GCF_000001735.4_TAIR10.1_genomic_bad_format1.fna
│   │   └── etc.
│   └── uploads  # default storage location for repository
│       ├── signed.fastq.sig
│       └── etc.
├── docker-compose.egress.yml  # contains Docker config for egress MITM
├── docker-compose.ingress.yml  # contains Docker config for egress MITM
├── docker-compose.yml  # contains default/shared Docker config
├── Keys
│   ├── ed25519.key
│   └── ed25519.pub
├── logs
│   └── genomic_sign_verify.log   # contains otel data for signers and verifiers
├── main.py
├── pyproject.toml
├── README.md
├── requirements.txt
├── run.sh  # sets up docker environments for testing/usage
├── Samples
├── scrambler.sh
├── setup.py
├── src
│   ├── common  # contains common code for sequencer and repository
│   │   ├── __init__.py
│   │   ├── inline_sig_common.py
│   │   ├── otel_setup.py
│   │   ├── utils.py
│   │   └── verify_file_formats.py
│   ├── __init__.py
│   ├── mitm  # contains scripts run by mitm to undermine genomic data integrity
│   │   ├── __init__.py
│   │   ├── modify_download.py
│   │   ├── modify_upload.py
│   │   ├── scramble.py
│   │   └── scrambler.sh
│   ├── repository  # implements repository with verification upon download
│   │   ├── backend
│   │   │   ├── backend.py  # contains endpoints for registering, uploading, etc. 
│   │   │   ├── config.py
│   │   │   └── __init__.py
│   │   ├── Dockerfile
│   │   ├── __init__.py
│   │   └── verifiers
│   │       ├── hyper_verify.py  # proof of concept for performant verification of massive files
│   │       ├── __init__.py
│   │       └── simple_verify.py  # basic verification code
│   └── sequencer
│       ├── backend
│       │   ├── backend.py
│       │   └── __init__.py
│       ├── Dockerfile
│       ├── __init__.py
│       └── signers
│           ├── hyper_sign.py  # proof of concept for performant signing of massive files
│           ├── __init__.py
│           └── simple_sign.py  # basic signing code
├── tests
│   ├── conftest.py
│   ├── __init__.py
│   ├── test_backend.py
│   ├── test_egress_mitm.py
│   ├── test_format_verifiers.py
│   ├── test_hyper_sign_and_verify.py
│   ├── test_ingress_mitm.py
│   ├── test_performance_compare.py
│   ├── test_scrambler_logic.py
│   ├── test_simple_sign_and_verify.py
│   └── utils.py
~~~
