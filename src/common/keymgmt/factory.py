# common/keymgmt/factory.py
from __future__ import annotations
import os
from pathlib import Path
from typing import Optional

from common.keymgmt.base import KeyManager
from common.keymgmt.json_manager import MemoryJsonKeyManager


def get_key_manager(
    *,
    kind: Optional[str] = None,
    data_dir: Optional[Path] = None,
    keys_json_path: Optional[Path] = None,
) -> KeyManager:
    """
    Select a key manager by env or args.

    Supported:
      - KEY_MANAGER = "json_manager" (default)
      - KEYS_JSON_PATH overrides the default location (<DATA_DIR>/keys.json)
    """
    kind = (kind or os.getenv("KEY_MANAGER") or "json_manager").lower()
    if keys_json_path is None:
        base = data_dir or Path(os.getenv("DATA_DIR", "./data"))
        keys_json_path = base / "keys.json"

    if kind == "json_manager":
        return MemoryJsonKeyManager(keys_json_path)

    raise ValueError(f"Unsupported KEY_MANAGER: {kind}")
