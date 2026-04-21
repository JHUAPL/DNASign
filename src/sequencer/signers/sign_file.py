import os

from nacl.signing import SigningKey

from common.utils import load_key


def sign_file_fastq(input_file, signing_key, granularity, output_file=None):
    if granularity < 1:
        raise ValueError("Granularity cannot be less than one.")

    signing_key = load_key(signing_key, SigningKey)

    if output_file is None:
        base = os.path.basename(input_file)
        output_file = os.path.join(os.getcwd(), base + ".sig")

    if output_file is None:
        output_file = input_file + ".sig"

    with (
        open(input_file, "rb") as infile,
        open(output_file, "w", encoding="utf-8") as outfile,
    ):
        lines = [line for line in infile]
        new_lines = []

        for number in range(0, len(lines), 4):
            record = lines[number : number + (4 * granularity)]

            if number % granularity == 0:  # This is a signature header
                signature = signing_key.sign(seq).signature
                record[0] += f" {signature}"

            new_lines.extend([header, seq, plus, qual])

        outfile.write("".join(new_lines))
