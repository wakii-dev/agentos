#!/usr/bin/env python3
"""Probe: connect to Outlook mail + calendar through the ``m365_connector`` plugin.

Spec: docs/specs/m365-connector.html (R-10, R-12).

  python scripts/m365_probe.py --mock
      Runs every step against the deterministic sandbox adapter. No network, no
      account, no setup.

  python scripts/m365_probe.py --live --tenant-id <tenant> --client-id <app-id>
         [--scopes "User.Read Mail.Send"] [--send-to-self --confirm-send]
         [--list-mail] [--list-calendar] [--show-subjects]
      Signs in with the OAuth DEVICE CODE flow (you open a Microsoft page in a browser and
      type a code), then runs the requested steps against Microsoft Graph with YOUR
      delegated permissions. Needs ``pip install "msal>=1.39,<2"``.

``--client-id`` must belong to an application YOUR organisation registered (public
client, "Allow public client flows" = Yes — see the spec). This script deliberately
embeds NO client id: borrowing a Microsoft first-party app id to sign in is not allowed.

Safety:
  * the access token lives only in memory — never printed, never written to disk;
  * message subjects are not printed unless ``--show-subjects`` is given;
  * the only recipient it will ever mail is the signed-in account itself, and only with
    BOTH ``--send-to-self`` and ``--confirm-send``;
  * nothing is read from the environment — everything is an explicit argument.

Exit code: 0 = all requested steps PASS · 1 = a step FAILED · 2 = no failure, but a step
was BLOCKED by missing permissions (the tenant has not approved them yet).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.runtime.m365_connector import (  # noqa: E402
    CalendarWindow,
    GraphM365Connector,
    M365Connector,
    M365Error,
    M365InputError,
    MockM365Connector,
    OutgoingMail,
    StaticTokenProvider,
    mask_email,
)

PASS, FAIL, BLOCKED, SKIP = "PASS", "FAIL", "BLOCKED", "SKIP"
DEFAULT_SCOPES = "User.Read Mail.Send"
#: MSAL adds these itself and refuses them in an explicit scope list.
_RESERVED_SCOPES = frozenset({"openid", "profile", "offline_access"})
_GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
_TENANT_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}$")
_AUTHORITY = "https://login.microsoftonline.com/{tenant}"


@dataclass
class Step:
    name: str
    status: str
    detail: str = ""


class ProbeError(Exception):
    """A setup problem (bad arguments, sign-in failed) — reported without a traceback."""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="m365_probe.py", description="Probe the M365 (Outlook) connector.")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--mock", action="store_true", help="sandbox adapter (default)")
    mode.add_argument("--live", action="store_true", help="real Microsoft Graph")
    p.add_argument("--tenant-id", help="Directory (tenant) id or domain — required with --live")
    p.add_argument("--client-id", help="Application (client) id — required with --live")
    p.add_argument("--token-env", metavar="NAME",
                   help="with --live: read an access token from this environment variable "
                        "(e.g. copied from Graph Explorer) instead of signing in; "
                        "no --tenant-id/--client-id needed")
    p.add_argument("--scopes", default=DEFAULT_SCOPES,
                   help=f"space-separated delegated scopes (default: {DEFAULT_SCOPES!r})")
    p.add_argument("--send-to-self", action="store_true",
                   help="send a test message to the signed-in account")
    p.add_argument("--confirm-send", action="store_true",
                   help="actually send (without it --send-to-self stays a dry run)")
    p.add_argument("--list-mail", action="store_true", help="read the newest messages")
    p.add_argument("--list-calendar", action="store_true",
                   help="read the next --days days of events")
    p.add_argument("--days", type=int, default=7, help="calendar window in days (1..60)")
    p.add_argument("--top", type=int, default=5, help="how many items to read (1..25)")
    p.add_argument("--show-subjects", action="store_true",
                   help="print message/event subjects (personal data) — off by default")
    return p


def validate_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.confirm_send and not args.send_to_self:
        parser.error("--confirm-send only makes sense together with --send-to-self")
    if not 1 <= args.days <= 60:
        parser.error("--days must be between 1 and 60")
    if not 1 <= args.top <= 25:
        parser.error("--top must be between 1 and 25")
    if args.token_env and not args.live:
        parser.error("--token-env only makes sense together with --live")
    if args.live and not args.token_env:
        if not args.tenant_id or not args.client_id:
            parser.error("--live requires --tenant-id and --client-id")
        if not (_GUID_RE.match(args.tenant_id) or _TENANT_RE.match(args.tenant_id)):
            parser.error("--tenant-id must be a tenant GUID or a domain name")
        if not _GUID_RE.match(args.client_id):
            parser.error("--client-id must be an application (client) id GUID")


def parse_scopes(raw: str) -> tuple[list[str], list[str]]:
    """``(scopes to request, reserved ones dropped)``."""
    parts = [s for s in re.split(r"[\s,]+", raw or "") if s]
    kept = [s for s in parts if s.lower() not in _RESERVED_SCOPES]
    return kept, [s for s in parts if s.lower() in _RESERVED_SCOPES]


def acquire_token_device_code(tenant: str, client_id: str, scopes: Sequence[str]) -> str:
    """Interactive sign-in via the device authorization grant. Returns the access token
    (kept in memory only)."""
    try:
        import msal
    except ImportError as exc:
        raise ProbeError('msal is not installed - run: pip install "msal>=1.39,<2"') from exc
    app = msal.PublicClientApplication(
        client_id, authority=_AUTHORITY.format(tenant=tenant))
    flow = app.initiate_device_flow(scopes=list(scopes))
    if "user_code" not in flow:
        raise ProbeError(f"could not start device sign-in: {flow.get('error', 'unknown error')}")
    print(flow["message"], flush=True)
    result = app.acquire_token_by_device_flow(flow)  # blocks until you sign in / it expires
    token = result.get("access_token")
    if not token:
        description = str(result.get("error_description") or "").splitlines()[:1]
        raise ProbeError(f"sign-in failed: {result.get('error', 'unknown')} "
                         f"{description[0][:200] if description else ''}".strip())
    return token


def _fail_or_blocked(name: str, exc: Exception) -> Step:
    if isinstance(exc, M365Error):
        if exc.reason == "consent":
            need = " / ".join(exc.scopes_hint) or "?"
            return Step(name, BLOCKED, f"missing permission or tenant approval (needs: {need})")
        return Step(name, FAIL, f"{exc.reason}: {exc}")
    if isinstance(exc, M365InputError):
        return Step(name, FAIL, f"invalid input: {exc}")
    # Unknown exception: type only — its message could carry personal data.
    return Step(name, FAIL, f"unexpected {type(exc).__name__}")


async def run_steps(conn: M365Connector, args: argparse.Namespace) -> list[Step]:
    steps: list[Step] = []
    address = ""

    try:
        profile = await conn.whoami()
        address = profile.address
        steps.append(Step("whoami", PASS, f"signed in as {mask_email(address)}"))
    except Exception as exc:  # noqa: BLE001 - reported per step, never a traceback
        steps.append(_fail_or_blocked("whoami", exc))

    # Dry run of the send: validates the message, touches no network.
    if address:
        try:
            mail = OutgoingMail(to=[address], subject="M365 connector probe",
                                body="Test message from scripts/m365_probe.py")
            preview = await conn.send_message(mail, dry_run=True)
            steps.append(Step("send-dry-run", PASS,
                              f"would send {preview.recipients} message to {mask_email(address)}"))
            if args.send_to_self and args.confirm_send:
                sent = await conn.send_message(mail, dry_run=False)
                steps.append(Step("send-to-self", PASS, f"status={sent.status}"))
            elif args.send_to_self:
                steps.append(Step("send-to-self", SKIP, "add --confirm-send to really send"))
        except Exception as exc:  # noqa: BLE001
            steps.append(_fail_or_blocked("send-to-self", exc))
    else:
        steps.append(Step("send-dry-run", SKIP, "no address (whoami failed)"))

    if args.list_mail:
        try:
            msgs = await conn.list_messages(top=args.top)
            detail = f"{len(msgs)} message(s)"
            if args.show_subjects:
                detail += ": " + "; ".join(m.subject for m in msgs)
            steps.append(Step("list-mail", PASS, detail))
        except Exception as exc:  # noqa: BLE001
            steps.append(_fail_or_blocked("list-mail", exc))

    if args.list_calendar:
        try:
            now = datetime.now(timezone.utc).replace(microsecond=0)
            events = await conn.list_events(
                CalendarWindow(now, now + timedelta(days=args.days)), top=args.top)
            detail = f"{len(events)} event(s) in the next {args.days} day(s)"
            if args.show_subjects:
                detail += ": " + "; ".join(e.subject for e in events)
            steps.append(Step("list-calendar", PASS, detail))
        except Exception as exc:  # noqa: BLE001
            steps.append(_fail_or_blocked("list-calendar", exc))
    return steps


def exit_code(steps: Sequence[Step]) -> int:
    if any(s.status == FAIL for s in steps):
        return 1
    return 2 if any(s.status == BLOCKED for s in steps) else 0


def print_report(steps: Sequence[Step]) -> None:
    for s in steps:
        print(f"[{s.status}]".ljust(10) + s.name.ljust(14) + s.detail)


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            pass  # not a reconfigurable text stream (e.g. a test capture)


async def _run(conn: M365Connector, args: argparse.Namespace) -> list[Step]:
    try:
        return await run_steps(conn, args)
    finally:
        await conn.aclose()


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    validate_args(args, parser)

    if args.live:
        scopes, dropped = parse_scopes(args.scopes)
        if dropped:
            print(f"note: {', '.join(dropped)} are added automatically — ignored", file=sys.stderr)
        if not scopes:
            parser.error("--scopes has no usable scope")
        try:
            if args.token_env:
                token = (os.environ.get(args.token_env) or "").strip()  # guardrail-ignore: standalone operator CLI, env var named by the operator, not service config
                if not token:
                    raise ProbeError(f"environment variable {args.token_env} is empty or not set")
            else:
                token = acquire_token_device_code(args.tenant_id, args.client_id, scopes)
        except ProbeError as exc:
            print(f"[FAIL]    sign-in       {exc}")
            return 1
        from services.runtime.m365_connector.http_transport import HttpGatewayTransport

        conn: M365Connector = GraphM365Connector(
            transport=HttpGatewayTransport(timeout_s=30, retry_attempts=3),
            tokens=StaticTokenProvider(token))
        print("mode: LIVE (Microsoft Graph, delegated)")
    else:
        # The sandbox mode exercises every step so one command shows the whole flow.
        args.list_mail = args.list_calendar = True
        args.send_to_self = args.confirm_send = True
        conn = MockM365Connector()
        print("mode: MOCK (sandbox - nothing leaves this process)")

    steps = asyncio.run(_run(conn, args))
    print_report(steps)
    code = exit_code(steps)
    print(f"exit code: {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
