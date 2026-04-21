#! /home/administrator/Desktop/dnasign/.venv/bin/python
import base64
import os

from nacl.exceptions import BadSignatureError
from common.utils import load_key


def verify_signature(input_file, pubkey, sig_file=None):
    if not os.path.isfile(input_file):
        raise FileNotFoundError(f"File not found: {input_file}")

    if sig_file is None:
        base = os.path.basename(input_file)
        sig_file = os.path.join(os.getcwd(), base)

    if not os.path.isfile(sig_file):
        raise FileNotFoundError(f"Signature file not found: {sig_file}")

    verify_key = load_key(pubkey)

    with open(sig_file, "r") as f:
        sig = base64.b64decode(f.read().strip())

    with open(input_file, "rb") as f:
        data = f.read()

    try:
        verify_key.verify(data, sig)
        print("[+] File signature is valid")
        return True
    except BadSignatureError:
        print("[-] File signature is invalid")
        return False

    # result = subprocess.run(
    #     [
    #         "gpg",
    #         "--verify",
    #         sig_file,
    #         input_file,
    #     ],
    #     capture_output=True,
    #     text=True,
    # )
    #
    # if result.returncode == 0:
    #     print("Signature is valid.")
    #     print(result.stderr.strip())
    # else:
    #     print("Signature verification failed")
    #     print(result.stderr.strip())


# if __name__ == "__main__":
#     parser = argparse.ArgumentParser(
#         description="Verify GPG signature of FASTA/FASTQ files"
#     )
#     parser.add_argument("file", help="Path to original FASTa/FASTQ file")
#     parser.add_argument("signature", help="Path to the detached .sig file")
#
#     args = parser.parse_args()
#     verify_signature(args.file, args.signature)
