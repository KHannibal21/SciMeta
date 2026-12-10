#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Админ құру / бар пайдаланушыға админ құқығын беру.

    python scripts/create_admin.py --email admin@scimeta.kz --password admin12345
    python scripts/create_admin.py --email existing@user.kz --promote
    python scripts/create_admin.py --list
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlmodel import select

from app.auth import User, hash_password, init_auth, validate_email, validate_password
from app.database import get_session, init_db
from app.admin.security import init_admin


def main() -> int:
    parser = argparse.ArgumentParser(description="SciMeta admin bootstrap")
    parser.add_argument("--email")
    parser.add_argument("--password")
    parser.add_argument("--name", default="Administrator")
    parser.add_argument("--promote", action="store_true",
                        help="Бар пайдаланушыға is_admin беру")
    parser.add_argument("--demote", action="store_true")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    init_db()
    init_auth()
    init_admin()

    if args.list:
        with get_session() as s:
            rows = s.exec(select(User).order_by(User.id)).all()
        print(f"{'ID':<5} {'EMAIL':<34} {'ADMIN':<7} {'ACTIVE'}")
        for u in rows:
            print(f"{u.id:<5} {u.email:<34} {str(u.is_admin):<7} {u.is_active}")
        return 0

    if not args.email:
        parser.error("--email қажет")
    email = validate_email(args.email)

    with get_session() as s:
        user = s.exec(select(User).where(User.email == email)).first()

        if args.promote or args.demote:
            if user is None:
                print(f"❌ {email} табылмады")
                return 1
            user.is_admin = bool(args.promote)
            user.is_active = True
            s.add(user)
            print(f"✅ {email}: is_admin={user.is_admin}")
            return 0

        if user is not None:
            user.is_admin = True
            user.is_active = True
            if args.password:
                validate_password(args.password)
                user.password_hash, user.password_salt = hash_password(args.password)
            s.add(user)
            print(f"✅ {email} → админ (құпиясөз {'жаңартылды' if args.password else 'өзгермеді'})")
            return 0

        if not args.password:
            parser.error("жаңа админ үшін --password қажет")
        validate_password(args.password)
        ph, salt = hash_password(args.password)
        user = User(email=email, password_hash=ph, password_salt=salt,
                    display_name=args.name[:120], is_admin=True, is_active=True)
        s.add(user)
        s.flush()
        print(f"✅ Админ құрылды: {email} (id={user.id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())