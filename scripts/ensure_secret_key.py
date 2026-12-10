#!/usr/bin/env python
"""Fill an empty SECRET_KEY in an env file with a freshly generated one.

Idempotent: an existing key is never overwritten.

    python scripts/ensure_secret_key.py .env
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)"
KEY_LENGTH = 50


def ensure(env_path: Path) -> str:
    if not env_path.exists():
        return "missing"

    lines = env_path.read_text(encoding="utf-8").splitlines()
    generated = "SECRET_KEY=" + "".join(secrets.choice(ALPHABET) for _ in range(KEY_LENGTH))

    out, replaced = [], False
    for line in lines:
        if line.strip().startswith("SECRET_KEY="):
            if line.split("=", 1)[1].strip():
                return "present"
            if not replaced:
                out.append(generated)
                replaced = True
                continue
        out.append(line)

    if not replaced:
        out.append(generated)

    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return "replaced" if replaced else "appended"


def main(argv: list[str]) -> int:
    path = Path(argv[1] if len(argv) > 1 else ".env")
    result = ensure(path)
    messages = {
        "present": f"{path} already has a SECRET_KEY — unchanged.",
        "replaced": f"Generated a SECRET_KEY and wrote it to {path}.",
        "appended": f"Generated a SECRET_KEY and added it to {path}.",
        "missing": f"{path} not found — run: cp .env.local.example .env",
    }
    print(messages[result])
    return 1 if result == "missing" else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
