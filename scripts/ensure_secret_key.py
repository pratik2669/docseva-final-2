#!/usr/bin/env python
"""Make sure the local .env has a SECRET_KEY.

The repository ships no default secret, so a fresh checkout has an empty
`SECRET_KEY=` line. This helper fills it with a freshly generated, unique key.

Behaviour:
  * `SECRET_KEY=` (empty)          -> replaced with a generated key
  * no `SECRET_KEY` line at all    -> generated key appended
  * `SECRET_KEY=<something>`       -> left untouched (safe to re-run)

Usage (from the project root):  python scripts/ensure_secret_key.py [.env]
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)"
KEY_LENGTH = 50


def generate_key() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(KEY_LENGTH))


def ensure_secret_key(env_path: Path) -> str:
    """Return one of: 'present', 'replaced', 'appended', 'missing-file'."""
    if not env_path.exists():
        return "missing-file"

    lines = env_path.read_text(encoding="utf-8").splitlines()
    key_line = f"SECRET_KEY={generate_key()}"

    out: list[str] = []
    replaced = False
    for line in lines:
        if line.strip().startswith("SECRET_KEY="):
            if line.split("=", 1)[1].strip():
                return "present"  # already has a real value — never overwrite
            if not replaced:
                out.append(key_line)
                replaced = True
                continue
        out.append(line)

    if not replaced:
        out.append(key_line)

    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return "replaced" if replaced else "appended"


def main(argv: list[str]) -> int:
    env_path = Path(argv[1] if len(argv) > 1 else ".env")
    result = ensure_secret_key(env_path)

    messages = {
        "present": f"{env_path} already has a SECRET_KEY — left unchanged.",
        "replaced": f"Generated a fresh SECRET_KEY and wrote it to {env_path}.",
        "appended": f"Generated a fresh SECRET_KEY and added it to {env_path}.",
        "missing-file": f"{env_path} not found — create it first (cp .env.example .env).",
    }
    print(messages[result])
    return 1 if result == "missing-file" else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
