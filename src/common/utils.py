# common/utils.py
import base64
from pathlib import Path
from typing import Type
from nacl.signing import VerifyKey, SigningKey


def load_key(
    key_input: VerifyKey | SigningKey | str | Path,
    key_type: Type[VerifyKey | SigningKey],
) -> VerifyKey | SigningKey:
    """
    Load or parse an Ed25519 signing or verify key.

    - If you pass an existing SigningKey/VerifyKey, it's returned as-is.
    - If you pass a path (str or Path) to a file containing a Base64 key, it reads and decodes it.
    - Otherwise, it treats the string as a raw Base64 key.

    Raises ValueError on invalid types or formats.
    """
    # already the right type?
    if isinstance(key_input, key_type):
        return key_input

    # must be path-like or raw string
    if not isinstance(key_input, (str, Path)):
        raise ValueError(
            f"Invalid input type {type(key_input)}. Pass a {key_type}, string, or Path."
        )

    # read from file if it exists
    key_path = Path(key_input)
    if key_path.exists():
        key_b64 = key_path.read_text().strip()
    else:
        key_b64 = str(key_input).strip()

    try:
        key_bytes = base64.b64decode(key_b64)
        return key_type(key_bytes)
    except Exception as e:
        raise ValueError("Invalid key format") from e


def normalize_file_lines(path: str | Path) -> list[str]:
    """
    Read a text file (str or Path), strip trailing whitespace from each line,
    and drop leading/trailing blank lines.
    """
    file_path = Path(path)
    lines = file_path.read_text().splitlines()

    # strip trailing whitespace
    stripped = [line.rstrip() for line in lines]

    # drop leading blank lines
    while stripped and stripped[0] == "":
        stripped.pop(0)
    # drop trailing blank lines
    while stripped and stripped[-1] == "":
        stripped.pop()

    return stripped
