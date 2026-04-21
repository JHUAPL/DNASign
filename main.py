#! /home/administrator/Desktop/dnasign/.venv/bin/python

import argparse
from sequencer.signers import sign_genomic_data_file_inline
from repository.verifiers import (
    hyper_verify_genomic_file_inline,
)  # TODO: generalize to FASTA

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Sign or verify a FASTA/FASTQ file using Ed25519 keys"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # === SIGN ===
    sign_parser = subparsers.add_parser("sign", help="Sign a file (inline)")
    sign_parser.add_argument(
        "--input", required=True, help="Path to input file [FASTA/FASTQ]"
    )
    sign_parser.add_argument(
        "--key", required=True, help="Path to private key used for signing"
    )
    sign_parser.add_argument(
        "--output", help="Path to output signed file [.sig]", default=None
    )

    sign_mode = sign_parser.add_mutually_exclusive_group()
    sign_mode.add_argument(
        "--granularity",
        type=int,
        default=1,
        help="Number of records per signature (default: 1)",
    )
    sign_mode.add_argument(
        "--single-signature",
        action="store_true",
        help="Use a single signature for the entire file",
    )

    # === VERIFY ===
    verify_parser = subparsers.add_parser("verify", help="Verify a signed file")
    verify_parser.add_argument(
        "--input", required=True, help="Path to signed input file [FASTA/FASTQ]"
    )
    verify_parser.add_argument(
        "--key", required=True, help="Path to public key used for verifying"
    )
    verify_parser.add_argument(
        "--sig", help="Path to detached .sig file [optional]", default=None
    )
    verify_parser.add_argument(
        "--inline", help="Verify inline signature(s)", action="store_true"
    )

    # === Dispatch ===
    args = parser.parse_args()

    if args.command == "sign":
        sign_genomic_data_file_inline(
            input_file=args.input,
            private_key=args.key,
            output_file=args.output,
            granularity=args.granularity,
            single_signature=args.single_signature,
        )

    elif args.command == "verify":
        hyper_verify_genomic_file_inline(args.input, args.key)
