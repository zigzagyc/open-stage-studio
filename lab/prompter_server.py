#!/usr/bin/env python3
"""OpenStage Prompter Cue Relay Server (Lab Prototype).

Runs on port 8765 (HTTP + WebSocket):
  - GET  /console  -> test_console.html (Observer-by-default + Password-locked Controller)
  - GET  /bar      -> bar_display_sim.html (1920x515 Bar Display simulator)
  - GET  /api/languages -> Supported languages
  - POST /api/translate -> Translate play template
  - WS   /ws       -> Prompter Cue API (?role=console|display)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp import WSMsgType, web

from template_translator import SUPPORTED_LANGUAGES, parse_script_text, translate_template

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SECRET_PATH = BASE_DIR / ".control_secret"
DEFAULT_OWNER_PATH = BASE_DIR / ".control_owner"
DEFAULT_ADMIN_SOCK = BASE_DIR / ".antigravity_control.sock"

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_google_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email.strip()))


def load_owner_email(owner_path: Path) -> str | None:
    if owner_path.exists():
        val = owner_path.read_text(encoding="utf-8").strip().lower()
        if val and is_valid_google_email(val):
            return val
    return None


def save_owner_email(owner_path: Path, email: str) -> None:
    owner_path.write_text(email.strip().lower() + "\n", encoding="utf-8")
    os.chmod(owner_path, 0o600)


async def verify_google_token(token: str) -> str | None:
    """Verify a Google OAuth2 id_token or access_token and return verified email."""
    async with aiohttp.ClientSession() as session:
        for param in ("id_token", "access_token"):
            try:
                async with session.get(
                    f"https://oauth2.googleapis.com/tokeninfo?{param}={token}",
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as resp:
                    if resp.status == 200:
                        info = await resp.json()
                        email = str(info.get("email", "")).strip().lower()
                        verified = str(info.get("email_verified", "")).lower() in ("true", "1")
                        if email and verified and is_valid_google_email(email):
                            return email
            except Exception:
                continue
    return None


def load_control_password(secret_path: Path, fallback: str | None = None) -> str | None:
    if secret_path.exists():
        val = secret_path.read_text(encoding="utf-8").strip()
        if len(val) >= 4:
            return val
    return fallback


def save_control_password(secret_path: Path, password: str) -> None:
    secret_path.write_text(password + "\n", encoding="utf-8")
    os.chmod(secret_path, 0o600)


class PrompterHub:
    """In-memory state hub with password-protected control & per-observer language tracks."""

    def __init__(
        self,
        cache_path: Path | None = None,
        control_password: str = "",
        enable_hardware_prompter: bool = False,
        owner_google_email: str | None = None,
    ) -> None:
        if len(control_password.strip()) < 4:
            raise ValueError("All plays must be password protected (minimum 4 characters).")
        self.consoles: set[web.WebSocketResponse] = set()
        self.displays: set[web.WebSocketResponse] = set()
        self.active_controller: web.WebSocketResponse | None = None
        self.control_password = control_password.strip()
        self.control_token: str | None = None
        self.enable_hardware_prompter = enable_hardware_prompter
        self.owner_google_email = owner_google_email.strip().lower() if owner_google_email else None

        self.play_in_progress: bool = False
        self.current_idx: int = 0
        self.latest_cue: dict[str, Any] | None = None
        self.blackout: dict[str, Any] = {"type": "blackout", "active": False}
        self.config: dict[str, Any] = {
            "type": "config",
            "font_scale": 1.0,
            "flip_x": False,
            "brightness": 0.9,
            "ui_lang": "zh-Hant",
        }
        self.cached_script: dict[str, Any] | None = None
        self.translations_cache: dict[str, list[dict[str, Any]]] = {}
        self.cache_path = cache_path

    async def send_json_safe(self, ws: web.WebSocketResponse, payload: dict[str, Any]) -> bool:
        if ws.closed:
            return False
        try:
            await ws.send_str(json.dumps(payload, ensure_ascii=False))
            return True
        except Exception:
            return False

    async def broadcast_displays(self, payload: dict[str, Any]) -> None:
        stale: list[web.WebSocketResponse] = []
        for ws in list(self.displays):
            if not await self.send_json_safe(ws, payload):
                stale.append(ws)
        for ws in stale:
            self.displays.discard(ws)

    async def broadcast_consoles(self, payload: dict[str, Any]) -> None:
        stale: list[web.WebSocketResponse] = []
        for ws in list(self.consoles):
            if not await self.send_json_safe(ws, payload):
                stale.append(ws)
        for ws in stale:
            self.consoles.discard(ws)

    def _session_state_payload(self, ws: web.WebSocketResponse) -> dict[str, Any]:
        return {
            "type": "session_state",
            "play_in_progress": self.play_in_progress,
            "has_controller": self.active_controller is not None and not self.active_controller.closed,
            "is_controller": ws is self.active_controller,
            "current_idx": self.current_idx,
            "displays_connected": len(self.displays),
            "consoles_connected": len(self.consoles),
            "has_script": self.cached_script is not None,
            "hardware_prompter_enabled": self.enable_hardware_prompter,
        }

    async def broadcast_status(self) -> None:
        for ws in list(self.consoles):
            await self.send_json_safe(ws, self._session_state_payload(ws))

    async def replay_to_display(self, ws: web.WebSocketResponse) -> None:
        await self.send_json_safe(ws, self.config)
        await self.send_json_safe(ws, self.blackout)
        if self.latest_cue is not None:
            await self.send_json_safe(ws, self.latest_cue)

    async def replay_to_console(self, ws: web.WebSocketResponse) -> None:
        await self.send_json_safe(ws, self._session_state_payload(ws))
        await self.send_json_safe(ws, self.blackout)
        if self.cached_script is not None:
            await self.send_json_safe(
                ws,
                {
                    "type": "observer_script",
                    "lang": self.cached_script.get("source_lang", "source"),
                    "cues": self.cached_script.get("cues", []),
                },
            )
        if self.latest_cue is not None:
            await self.send_json_safe(ws, self.latest_cue)

    async def _get_or_translate_cues(self, lang: str) -> list[dict[str, Any]]:
        if self.cached_script is None:
            return []
        if lang == "source" or lang == self.cached_script.get("source_lang"):
            return self.cached_script.get("cues", [])
        if lang in self.translations_cache:
            return self.translations_cache[lang]
        translated = await translate_template(self.cached_script, target_lang=lang, use_llm=True)
        cues = translated.get("cues", [])
        self.translations_cache[lang] = cues
        return cues

    async def handle_message(self, raw: str, sender: web.WebSocketResponse) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            await self.send_json_safe(sender, {"type": "error", "message": "Invalid JSON"})
            return

        msg_type = data.get("type")
        if msg_type == "ping":
            await self.send_json_safe(sender, {"type": "pong", "ts": data.get("ts")})
            return

        # Password-protected control claim
        if msg_type == "claim_control":
            pwd = str(data.get("password", ""))
            if pwd != self.control_password:
                await self.send_json_safe(
                    sender, {"type": "control_denied", "message": "Incorrect control password"}
                )
                return
            prev = self.active_controller
            self.active_controller = sender
            self.control_token = secrets.token_urlsafe(16)
            if prev is not None and prev is not sender and not prev.closed:
                await self.send_json_safe(
                    prev,
                    {"type": "control_revoked", "reason": "Control taken by another authorized player"},
                )
            await self.send_json_safe(
                sender, {"type": "control_granted", "control_token": self.control_token}
            )
            await self.broadcast_status()
            return

        if msg_type == "release_control":
            if sender is self.active_controller:
                self.active_controller = None
                self.control_token = None
                await self.send_json_safe(
                    sender, {"type": "control_revoked", "reason": "Stepped down to observer mode"}
                )
                await self.broadcast_status()
            return

        # Observer-safe language request (never mutates main show)
        if msg_type == "set_observer_lang":
            lang = str(data.get("lang", "source"))
            try:
                cues = await self._get_or_translate_cues(lang)
            except ValueError as exc:
                await self.send_json_safe(sender, {"type": "error", "message": str(exc)})
                return
            await self.send_json_safe(
                sender, {"type": "observer_script", "lang": lang, "cues": cues}
            )
            return

        # All show-mutating commands require active_controller
        if sender is not self.active_controller:
            await self.send_json_safe(
                sender,
                {"type": "error", "message": "Observer mode (read-only): control password required"},
            )
            return

        if msg_type == "cue":
            self.play_in_progress = True
            if "idx" in data:
                self.current_idx = int(data["idx"])
            self.latest_cue = data
            await self.broadcast_displays(data)
            await self.broadcast_consoles(data)
            await self.broadcast_status()
        elif msg_type == "blackout":
            self.blackout = {"type": "blackout", "active": bool(data.get("active", False))}
            await self.broadcast_displays(self.blackout)
            await self.broadcast_consoles(self.blackout)
        elif msg_type == "config":
            self.config.update({k: v for k, v in data.items() if k != "type"})
            self.config["type"] = "config"
            await self.broadcast_displays(self.config)
        elif msg_type == "sync_script":
            self.play_in_progress = True
            self.cached_script = {
                "title": data.get("title", "Show"),
                "source_lang": data.get("source_lang", "zh-Hant"),
                "cues": data.get("cues", []),
            }
            self.translations_cache.clear()
            if self.cache_path is not None:
                self.cache_path.write_text(
                    json.dumps(self.cached_script, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            await self.broadcast_displays({"type": "script_synced", "count": len(self.cached_script["cues"])})
            await self.broadcast_consoles(
                {
                    "type": "observer_script",
                    "lang": self.cached_script["source_lang"],
                    "cues": self.cached_script["cues"],
                }
            )
            await self.broadcast_status()
        elif msg_type == "end_show":
            self.play_in_progress = False
            self.current_idx = 0
            self.latest_cue = None
            await self.broadcast_status()


def create_app(
    cache_path: Path | None = None,
    control_password: str = "openstage",
    enable_hardware_prompter: bool = False,
    owner_google_email: str | None = None,
) -> web.Application:
    hub = PrompterHub(
        cache_path=cache_path,
        control_password=control_password,
        enable_hardware_prompter=enable_hardware_prompter,
        owner_google_email=owner_google_email,
    )
    app = web.Application()
    app["hub"] = hub

    async def serve_console(_: web.Request) -> web.FileResponse:
        return web.FileResponse(BASE_DIR / "test_console.html")

    async def serve_bar(_: web.Request) -> web.Response:
        if not hub.enable_hardware_prompter:
            return web.json_response(
                {"error": "Hardware prompter function is currently disabled"}, status=503
            )
        return web.FileResponse(BASE_DIR / "bar_display_sim.html")

    async def serve_modules(_: web.Request) -> web.FileResponse:
        return web.FileResponse(BASE_DIR / "modules_lab.html")

    async def serve_dance_lab(_: web.Request) -> web.FileResponse:
        return web.FileResponse(BASE_DIR / "dance_pose_lab.html")

    async def get_languages(_: web.Request) -> web.Response:
        return web.json_response({"languages": SUPPORTED_LANGUAGES})

    async def post_translate(request: web.Request) -> web.Response:
        token = request.headers.get("X-Control-Token", "").strip()
        pwd = request.headers.get("X-Control-Password", "").strip()
        authorized = (
            (hub.control_token is not None and token == hub.control_token)
            or (pwd != "" and pwd == hub.control_password)
        )
        if not authorized:
            return web.json_response(
                {"error": "Controller password or token required to translate play templates"},
                status=403,
            )

        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON body"}, status=400)

        target_lang = body.get("target_lang", "en")
        if "template" in body:
            template = body["template"]
        elif "script_text" in body:
            template = parse_script_text(
                body["script_text"],
                title=body.get("title", "Custom Play"),
                source_lang=body.get("source_lang", "zh-Hant"),
            )
        else:
            return web.json_response({"error": "Provide 'template' or 'script_text'"}, status=400)

        try:
            translated = await translate_template(
                template, target_lang=target_lang, use_llm=bool(body.get("use_llm", True))
            )
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)

        return web.json_response({"source_template": template, "translated_template": translated})

    async def ws_handler(request: web.Request) -> web.WebSocketResponse:
        role = request.query.get("role", "display")
        ws = web.WebSocketResponse(heartbeat=15.0)
        await ws.prepare(request)

        if role != "console" and not hub.enable_hardware_prompter:
            await hub.send_json_safe(
                ws, {"type": "error", "message": "Hardware prompter function is currently disabled"}
            )
            await ws.close(code=1008, message=b"Hardware prompter disabled")
            return ws

        if role == "console":
            hub.consoles.add(ws)
            await hub.replay_to_console(ws)
        else:
            hub.displays.add(ws)
            await hub.replay_to_display(ws)

        await hub.broadcast_status()

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    await hub.handle_message(msg.data, ws)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            if ws is hub.active_controller:
                hub.active_controller = None
            hub.consoles.discard(ws)
            hub.displays.discard(ws)
            await hub.broadcast_status()

        return ws

    app.router.add_get("/", serve_console)
    app.router.add_get("/console", serve_console)
    app.router.add_get("/bar", serve_bar)
    app.router.add_get("/modules", serve_modules)
    app.router.add_get("/dance-lab", serve_dance_lab)
    app.router.add_get("/api/languages", get_languages)
    app.router.add_post("/api/translate", post_translate)
    app.router.add_get("/ws", ws_handler)
    return app


def create_admin_app(
    hub: PrompterHub,
    secret_path: Path | None = None,
    owner_path: Path | None = None,
) -> web.Application:
    """Local-only side-channel admin app (bound to 0600 Unix socket, never exposed on TCP)."""
    admin_app = web.Application()

    async def _authorize_google_account(body: dict[str, Any]) -> tuple[str | None, web.Response | None]:
        token = str(body.get("google_token", "")).strip()
        email = str(body.get("google_email", "")).strip().lower()

        if token:
            verified_email = await verify_google_token(token)
            if not verified_email:
                return None, web.json_response({"error": "Invalid or unverified Google token"}, status=403)
            email = verified_email
        elif not email or not is_valid_google_email(email):
            return None, web.json_response({"error": "Valid Google account email is required"}, status=403)

        if hub.owner_google_email and email != hub.owner_google_email:
            return None, web.json_response(
                {"error": "Google account does not match project initializer"}, status=403
            )
        if not hub.owner_google_email:
            hub.owner_google_email = email
            if owner_path is not None:
                save_owner_email(owner_path, email)
        return email, None

    async def admin_status(_: web.Request) -> web.Response:
        return web.json_response(
            {
                "play_in_progress": hub.play_in_progress,
                "has_controller": hub.active_controller is not None and not hub.active_controller.closed,
                "consoles_connected": len(hub.consoles),
                "displays_connected": len(hub.displays),
                "hardware_prompter_enabled": hub.enable_hardware_prompter,
                "owner_google_email": hub.owner_google_email,
            }
        )

    async def admin_set_password(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        email, err_resp = await _authorize_google_account(body)
        if err_resp is not None:
            return err_resp

        new_pwd = str(body.get("password", "")).strip()
        if len(new_pwd) < 4:
            return web.json_response({"error": "Password must be at least 4 characters"}, status=400)

        hub.control_password = new_pwd
        if secret_path is not None:
            save_control_password(secret_path, new_pwd)

        revoked = False
        if body.get("revoke_current", True) and hub.active_controller is not None:
            prev = hub.active_controller
            hub.active_controller = None
            hub.control_token = None
            if not prev.closed:
                await hub.send_json_safe(
                    prev,
                    {
                        "type": "control_revoked",
                        "reason": "Password changed via Antigravity side-channel",
                    },
                )
            revoked = True
            await hub.broadcast_status()

        return web.json_response(
            {"ok": True, "authorized_google_account": email, "revoked_current_controller": revoked}
        )

    async def admin_revoke(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            body = {}
        _, err_resp = await _authorize_google_account(body)
        if err_resp is not None:
            return err_resp

        revoked = False
        if hub.active_controller is not None:
            prev = hub.active_controller
            hub.active_controller = None
            hub.control_token = None
            if not prev.closed:
                await hub.send_json_safe(
                    prev,
                    {"type": "control_revoked", "reason": "Revoked via Antigravity side-channel"},
                )
            revoked = True
            await hub.broadcast_status()
        return web.json_response({"ok": True, "revoked": revoked})

    admin_app.router.add_get("/admin/status", admin_status)
    admin_app.router.add_post("/admin/password", admin_set_password)
    admin_app.router.add_post("/admin/revoke", admin_revoke)
    return admin_app


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenStage Prompter Cue Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--password",
        default=None,
        help="Initial controller password (overrides .control_secret if provided)",
    )
    parser.add_argument(
        "--enable-hardware-prompter",
        action="store_true",
        help="Re-enable hardware bar display endpoints (/bar and role=display)",
    )
    args = parser.parse_args()

    cache_file = BASE_DIR / "cached_script.json"
    initial_pwd = (
        args.password
        or os.environ.get("OPENSTAGE_CONTROL_PASSWORD")
        or load_control_password(DEFAULT_SECRET_PATH)
    )
    if not initial_pwd:
        initial_pwd = secrets.token_urlsafe(8)
        save_control_password(DEFAULT_SECRET_PATH, initial_pwd)
        print(f"Generated random play password (saved to {DEFAULT_SECRET_PATH}): {initial_pwd}")
    owner_email = os.environ.get("OPENSTAGE_OWNER_EMAIL") or load_owner_email(DEFAULT_OWNER_PATH)

    async def run_both() -> None:
        app = create_app(
            cache_path=cache_file,
            control_password=initial_pwd,
            enable_hardware_prompter=args.enable_hardware_prompter,
            owner_google_email=owner_email,
        )
        hub: PrompterHub = app["hub"]
        admin_app = create_admin_app(
            hub, secret_path=DEFAULT_SECRET_PATH, owner_path=DEFAULT_OWNER_PATH
        )

        runner = web.AppRunner(app)
        admin_runner = web.AppRunner(admin_app)
        await runner.setup()
        await admin_runner.setup()

        if DEFAULT_ADMIN_SOCK.exists():
            DEFAULT_ADMIN_SOCK.unlink()
        tcp_site = web.TCPSite(runner, args.host, args.port)
        unix_site = web.UnixSite(admin_runner, str(DEFAULT_ADMIN_SOCK))
        await tcp_site.start()
        await unix_site.start()
        os.chmod(DEFAULT_ADMIN_SOCK, 0o600)

        print(f"OpenStage Prompter Lab Server running on http://{args.host}:{args.port}")
        print(f"  Console / Observer:  http://{args.host}:{args.port}/console")
        print(f"  Antigravity Control: {DEFAULT_ADMIN_SOCK} (0600 side-channel)")
        if args.enable_hardware_prompter:
            print(f"  Bar Display:         http://{args.host}:{args.port}/bar")
        else:
            print("  Hardware Prompter:   DISABLED")

        try:
            await asyncio.Event().wait()
        finally:
            await runner.cleanup()
            await admin_runner.cleanup()
            if DEFAULT_ADMIN_SOCK.exists():
                DEFAULT_ADMIN_SOCK.unlink()

    try:
        asyncio.run(run_both())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
