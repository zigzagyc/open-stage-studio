#!/usr/bin/env python3
"""Antigravity Side-Channel Control Session CLI for OpenStage Project Initializer.

Requires a valid Google account (matching the project initializer's .control_owner
or verified via Google OAuth token) to initialize or rotate the controller password
out-of-band over the local 0600 Unix domain socket (.antigravity_control.sock).

Commands:
  python3 antigravity_control.py init --google-email you@gmail.com [--password <pw>]
  python3 antigravity_control.py status
  python3 antigravity_control.py set-password --google-email you@gmail.com [<new_pw>]
  python3 antigravity_control.py revoke --google-email you@gmail.com
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import secrets

import aiohttp

from prompter_server import (
    DEFAULT_ADMIN_SOCK,
    DEFAULT_OWNER_PATH,
    DEFAULT_SECRET_PATH,
    is_valid_google_email,
    save_control_password,
    save_owner_email,
)


async def _unix_request(method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    connector = aiohttp.UnixConnector(path=str(DEFAULT_ADMIN_SOCK))
    async with aiohttp.ClientSession(connector=connector) as session:
        async with session.request(method, f"http://localhost{path}", json=payload) as resp:
            return resp.status, await resp.json()


def cmd_init(google_email: str, password: str | None) -> None:
    if not is_valid_google_email(google_email):
        raise SystemExit("Error: provide a valid Google account email (e.g. you@gmail.com).")
    pwd = password or secrets.token_urlsafe(8)
    save_owner_email(DEFAULT_OWNER_PATH, google_email)
    save_control_password(DEFAULT_SECRET_PATH, pwd)
    print(f"Bound project initializer Google account: {google_email.strip().lower()}")
    print(f"Saved control secret at {DEFAULT_SECRET_PATH} (chmod 0600)")
    if password is None:
        print(f"Generated initial controller password: {pwd}")


async def cmd_status() -> None:
    if not DEFAULT_ADMIN_SOCK.exists():
        print("Server not running (no .antigravity_control.sock found).")
        return
    status, data = await _unix_request("GET", "/admin/status")
    print(json.dumps({"http": status, **data}, indent=2, ensure_ascii=False))


async def cmd_set_password(
    google_email: str | None, google_token: str | None, password: str | None, keep_current: bool
) -> None:
    if not google_token and (not google_email or not is_valid_google_email(google_email)):
        raise SystemExit("Error: --google-email (or --google-token) with a valid Google account is required.")
    new_pwd = password or getpass.getpass("New controller password (min 4 chars): ").strip()
    if len(new_pwd) < 4:
        raise SystemExit("Error: password must be at least 4 characters.")

    if DEFAULT_ADMIN_SOCK.exists():
        payload = {
            "password": new_pwd,
            "revoke_current": not keep_current,
            "google_email": google_email or "",
            "google_token": google_token or "",
        }
        status, data = await _unix_request("POST", "/admin/password", payload)
        if status == 200:
            print(f"Password rotated live for {data.get('authorized_google_account')}.")
            if data.get("revoked_current_controller"):
                print("Previous active controller was stepped down to Observer Mode.")
        else:
            raise SystemExit(f"Rejected ({status}): {data}")
    else:
        save_control_password(DEFAULT_SECRET_PATH, new_pwd)
        print(f"Server offline; updated {DEFAULT_SECRET_PATH} (chmod 0600) for next launch.")


async def cmd_revoke(google_email: str | None, google_token: str | None) -> None:
    if not DEFAULT_ADMIN_SOCK.exists():
        print("Server not running.")
        return
    status, data = await _unix_request(
        "POST",
        "/admin/revoke",
        {"google_email": google_email or "", "google_token": google_token or ""},
    )
    print(json.dumps({"http": status, **data}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity Side-Channel Control Session")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Bind initializer Google account & create .control_secret")
    p_init.add_argument("--google-email", required=True, help="Valid Google account email")
    p_init.add_argument("--password", default=None, help="Optional initial password")

    sub.add_parser("status", help="Inspect live session state over side-channel")

    p_set = sub.add_parser("set-password", help="Rotate controller password out-of-band")
    p_set.add_argument("password", nargs="?", default=None, help="New password (prompts if omitted)")
    p_set.add_argument("--google-email", default=None, help="Authorized Google account email")
    p_set.add_argument("--google-token", default=None, help="Optional Google OAuth2 token")
    p_set.add_argument("--keep-current", action="store_true", help="Do not revoke current controller")

    p_rev = sub.add_parser("revoke", help="Force active controller back to Observer Mode")
    p_rev.add_argument("--google-email", default=None, help="Authorized Google account email")
    p_rev.add_argument("--google-token", default=None, help="Optional Google OAuth2 token")

    args = parser.parse_args()
    if args.cmd == "init":
        cmd_init(args.google_email, args.password)
    elif args.cmd == "status":
        asyncio.run(cmd_status())
    elif args.cmd == "set-password":
        asyncio.run(cmd_set_password(args.google_email, args.google_token, args.password, args.keep_current))
    elif args.cmd == "revoke":
        asyncio.run(cmd_revoke(args.google_email, args.google_token))


if __name__ == "__main__":
    main()
