"""Per-user seed passwords for any sandbox reachable beyond this machine (spec dev-env-eks).

Sibling of ``seed-local-users.py`` (``--password-file``); kept apart so the seeder stays
within its size budget."""
from __future__ import annotations

import json
import os
import secrets


def load_password_file(path: str, usernames: list, apply: bool) -> dict:
    """Per-user passwords from a 0600 JSON file; generate + persist the missing ones.

    The file is the ONLY copy (never printed, never logged — only counts are). A user
    already in it keeps its password, so a re-run is idempotent. Generated values are
    strong (``secrets.token_urlsafe``), never the shared dev default."""
    data = {}
    if os.path.exists(path):
        if os.stat(path).st_mode & 0o077:
            raise SystemExit("password file %s must be owner-only (chmod 600)" % path)
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise SystemExit("password file %s must be a JSON object {username: password}"
                             % path)
    missing = [u for u in usernames if not data.get(u)]
    for user in missing:
        data[user] = secrets.token_urlsafe(18)
    if missing and apply:
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    print("[seed-local-users] per-user passwords: %d from %s, %d newly generated "
          "(values not printed)" % (len(usernames) - len(missing), os.path.basename(path), len(missing)))
    return data
