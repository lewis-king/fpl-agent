"""Run the WhatsApp notifier: `fplagent notify`.

`--serve` is what the always-on machine runs. It checks every few minutes and
also listens on 127.0.0.1 for replies handed over by the OpenClaw plugin in
`deploy/openclaw-plugin`. `--once` runs a single check, and `--dry-run` prints
the message instead of sending it.

The WhatsApp group id is read from the environment (FPLAGENT_WA_TO), which the
service loads from ~/.config/fplagent.env, so it is never in the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

from .models import WorkspaceView
from .notifier import DEFAULT_STATE, Notifier

LOG = DEFAULT_STATE.with_name("notifier-log.jsonl")


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve", action="store_true", help="check on a loop and answer replies")
    mode.add_argument("--once", action="store_true", help="run one check and exit (default)")
    mode.add_argument("--say", metavar="TEXT", help="answer TEXT as if it came from the group")
    parser.add_argument("--dry-run", action="store_true", help="print messages, send nothing")
    parser.add_argument("--interval", type=float, default=300.0, help="seconds between checks")
    parser.add_argument("--port", type=int, default=8766, help="local port for replies")


def _log(kind: str, text: str | None) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"at": datetime.now(UTC).isoformat(), "kind": kind, "text": text}) + "\n"
        )


def _active_chip(workspace: WorkspaceView) -> str | None:
    """The chip already switched on in FPL, as the published decision recorded it."""
    try:
        receipt = json.loads(Path(workspace.decision.weekly.receipt_path).read_text("utf-8"))
        return (receipt.get("chip_strategy") or {}).get("active_chip")
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _sender(dry_run: bool):
    def send(text: str) -> bool:
        if dry_run:
            print(text, flush=True)
            return True
        target = os.environ.get("FPLAGENT_WA_TO", "").strip()
        binary = shutil.which("openclaw")
        if not target or not binary:
            _log("send_failed", "FPLAGENT_WA_TO or openclaw is missing")
            return False
        try:
            done = subprocess.run(
                [binary, "message", "send", "--channel", "whatsapp", "--target", target,
                 "-m", text],
                capture_output=True, text=True, timeout=120, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            _log("send_failed", str(error))
            return False
        ok = done.returncode == 0
        _log("sent" if ok else "send_failed", text if ok else done.stderr[-400:])
        return ok

    return send


def build(args: argparse.Namespace) -> tuple[Notifier, httpx.Client]:
    client = httpx.Client(base_url=args.api_url.rstrip("/"), timeout=120, trust_env=False)

    def api(method: str, path: str) -> dict[str, Any]:
        body = {"json": {"reason": "manual"}} if path.endswith("/workspace/refresh") and method == "POST" else {}
        response = client.request(method, path, **body)
        if response.status_code >= 500:
            response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError(f"{path} did not return an object")
        return payload

    return Notifier(
        api=api, send=_sender(args.dry_run), active_chip=_active_chip, leagues=_leagues
    ), client


def _leagues(entry_id: int) -> tuple[int, str] | None:
    from fplagent_engine.league_report import league_message

    return league_message(entry_id)


def _tick(notifier: Notifier) -> bool:
    try:
        notifier.tick()
    except Exception as error:  # noqa: BLE001 - one bad check must not stop the service
        _log("tick_failed", f"{type(error).__name__}: {error}"[:400])
        print(f"check failed: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        return False
    return True


def _serve(notifier: Notifier, args: argparse.Namespace) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            reply: str | None = None
            try:
                size = int(self.headers.get("content-length") or 0)
                text = str(json.loads(self.rfile.read(size) or b"{}").get("text") or "")
                _log("heard", text[:200])
                reply = notifier.answer(text)
                if reply:
                    _log("replied", reply)
            except Exception as error:  # noqa: BLE001 - always answer the plugin
                _log("answer_failed", f"{type(error).__name__}: {error}"[:400])
                reply = "FPL Agent hit a problem reading the plan. Nothing was changed."
            body = json.dumps({"text": reply}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="fplagent-replies").start()
    print(f"notifier running; replies on 127.0.0.1:{args.port}", flush=True)
    while True:
        # After a failed check (the app is usually still starting) look again in a minute.
        time.sleep(args.interval if _tick(notifier) else min(60.0, args.interval))


def run(args: argparse.Namespace) -> int:
    notifier, client = build(args)
    with client:
        if args.serve:
            _serve(notifier, args)
        elif args.say is not None:
            print(notifier.answer(args.say) or "(no reply)")
        else:
            sent = notifier.tick()
            if sent is None:
                print("nothing to send", file=sys.stderr)
    return 0
