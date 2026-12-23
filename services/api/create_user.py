"""Seed CLI: create a local login user (plan task 1.4).

Usage:
    echo 'matkhau' | .venv/bin/python -m services.api.create_user hoi@x.local --password-stdin
    echo 'matkhau' | .venv/bin/python -m services.api.create_user bob@x.local --password-stdin --role member

The FIRST user ever created is promoted to ``admin`` automatically regardless
of --role (docs/decisions.md). Later users default to ``member``; pass
``--role admin`` to promote explicitly.
"""
from __future__ import annotations

import argparse
import sys

import psycopg

from services.api.auth_local import hash_password
from services.api.config import get_db_url


def create_user(email: str, password: str, role: str) -> str:
    email = email.strip().lower()
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
        (admin_count,) = cur.fetchone()
        # Chưa có admin nào trong DB (kể cả khi smoke/test đã tạo user member) ⇒
        # user này là admin đầu tiên — docs/decisions.md "user seed đầu = admin".
        effective_role = "admin" if admin_count == 0 else role
        cur.execute(
            "INSERT INTO users (email, password_hash, display_name, role) "
            "VALUES (%s, %s, %s, %s)",
            (email, hash_password(password), email.split("@")[0], effective_role),
        )
    return effective_role


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--password-stdin", action="store_true", required=True)
    parser.add_argument("--role", choices=("admin", "member"), default="member")
    args = parser.parse_args()
    password = sys.stdin.readline().rstrip("\n")
    if not password:
        print("lỗi: mật khẩu rỗng (đọc từ stdin)", file=sys.stderr)
        raise SystemExit(2)
    role = create_user(args.email, password, args.role)
    print(f"ok: {args.email.strip().lower()} role={role}")


if __name__ == "__main__":
    main()
