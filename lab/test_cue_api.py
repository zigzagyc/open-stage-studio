#!/usr/bin/env python3
"""Automated end-to-end test for OpenStage Prompter Cue API, Observer Mode & Password Lock."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import aiohttp
from aiohttp import web

from prompter_server import create_admin_app, create_app, load_control_password


async def recv_until(ws: aiohttp.ClientWebSocketResponse, msg_type: str) -> dict:
    while True:
        msg = json.loads(await ws.receive_str())
        if msg.get("type") == msg_type:
            return msg


async def main() -> None:
    cache_file = Path(__file__).resolve().parent / "test_cached_script.json"
    secret_file = Path(__file__).resolve().parent / "test_control_secret"
    owner_file = Path(__file__).resolve().parent / "test_control_owner"
    sock_file = Path(__file__).resolve().parent / "test_admin.sock"
    for p in (cache_file, secret_file, owner_file, sock_file):
        if p.exists():
            p.unlink()

    app = create_app(
        cache_path=cache_file,
        control_password="secret-stage-pin",
        owner_google_email="founder@gmail.com",
    )
    admin_app = create_admin_app(app["hub"], secret_path=secret_file, owner_path=owner_file)
    runner = web.AppRunner(app)
    admin_runner = web.AppRunner(admin_app)
    await runner.setup()
    await admin_runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    unix_site = web.UnixSite(admin_runner, str(sock_file))
    await site.start()
    await unix_site.start()
    port = site._server.sockets[0].getsockname()[1]
    base_http = f"http://127.0.0.1:{port}"
    base_ws = f"ws://127.0.0.1:{port}/ws"

    try:
        # 0. Verify empty/short password is rejected at server creation
        try:
            create_app(cache_path=cache_file, control_password="")
            raise AssertionError("Empty password should not be allowed")
        except ValueError:
            pass

        async with aiohttp.ClientSession() as session:
            # 1. Verify /api/languages and password-protected /api/translate
            async with session.get(f"{base_http}/api/languages") as r:
                assert r.status == 200
                langs = (await r.json())["languages"]
                assert "zh-Hant" in langs and "en" in langs and "es" in langs

            sample_md = (
                "# 第四幕 · 法庭交鋒\n"
                "**鮑西亞**: 慈悲不是出於勉強，它像甘霖一樣從天降下。\n"
                "**夏洛克**: 我的行為由我承擔！我只要法律，照約執行那一磅肉！"
            )
            # Unauthenticated /api/translate must be rejected (403)
            async with session.post(
                f"{base_http}/api/translate",
                json={"script_text": sample_md, "source_lang": "zh-Hant", "target_lang": "en", "use_llm": False},
            ) as r:
                assert r.status == 403

            async with session.post(
                f"{base_http}/api/translate",
                headers={"X-Control-Password": "secret-stage-pin"},
                json={"script_text": sample_md, "source_lang": "zh-Hant", "target_lang": "en", "use_llm": False},
            ) as r:
                assert r.status == 200
                t_data = await r.json()
                assert t_data["translated_template"]["cues"][0]["speaker"] == "Portia"

            # 1b. Verify hardware prompter is disabled by default
            async with session.get(f"{base_http}/bar") as r:
                assert r.status == 503
            async with session.ws_connect(f"{base_ws}?role=display") as disabled_disp:
                hw_err = await recv_until(disabled_disp, "error")
                assert "disabled" in hw_err["message"].lower()

            # 2. Connect main controller (starts as observer until password verified)
            async with session.ws_connect(f"{base_ws}?role=console") as main_ws:
                init_state = await recv_until(main_ws, "session_state")
                assert init_state["is_controller"] is False
                assert init_state["play_in_progress"] is False

                # Unauthenticated cue must be rejected
                await main_ws.send_str(json.dumps({"type": "cue", "seq": 1, "line": "Hack"}))
                err = await recv_until(main_ws, "error")
                assert "Observer mode" in err["message"]

                # Wrong password must be denied
                await main_ws.send_str(json.dumps({"type": "claim_control", "password": "wrong"}))
                denied = await recv_until(main_ws, "control_denied")
                assert "Incorrect" in denied["message"]

                # Correct password grants control
                await main_ws.send_str(json.dumps({"type": "claim_control", "password": "secret-stage-pin"}))
                await recv_until(main_ws, "control_granted")

                # Main controller syncs script & sends cue
                cues = t_data["source_template"]["cues"]
                await main_ws.send_str(
                    json.dumps({"type": "sync_script", "source_lang": "zh-Hant", "cues": cues}, ensure_ascii=False)
                )
                cue = {"type": "cue", "idx": 0, "seq": 7, "speaker": "鮑西亞", "line": cues[0]["line"], "progress": 0.5}
                await main_ws.send_str(json.dumps(cue, ensure_ascii=False))
                assert (await recv_until(main_ws, "cue"))["seq"] == 7

                # 3. Connect an Observer while play is in progress
                async with session.ws_connect(f"{base_ws}?role=console") as obs_ws:
                    obs_state = await recv_until(obs_ws, "session_state")
                    assert obs_state["play_in_progress"] is True
                    assert obs_state["is_controller"] is False
                    assert obs_state["hardware_prompter_enabled"] is False

                    # Observer cannot mutate show (wrong touch protection)
                    await obs_ws.send_str(json.dumps({"type": "blackout", "active": True}))
                    obs_err = await recv_until(obs_ws, "error")
                    assert "Observer mode" in obs_err["message"]

                    # Observer switches to English translation independently
                    await obs_ws.send_str(json.dumps({"type": "set_observer_lang", "lang": "en"}))
                    obs_script = await recv_until(obs_ws, "observer_script")
                    assert obs_script["lang"] == "en"
                    assert obs_script["cues"][0]["speaker"] == "Portia"
                    assert "quality of mercy" in obs_script["cues"][0]["line"]

                # Main controller toggles blackout
                await main_ws.send_str(json.dumps({"type": "blackout", "active": True}))
                assert (await recv_until(main_ws, "blackout"))["active"] is True

                # 4. Antigravity Side-Channel Control Session: requires valid matching Google account
                unix_conn = aiohttp.UnixConnector(path=str(sock_file))
                async with aiohttp.ClientSession(connector=unix_conn) as admin_sess:
                    async with admin_sess.get("http://localhost/admin/status") as r:
                        assert r.status == 200
                        st = await r.json()
                        assert st["has_controller"] is True
                        assert st["play_in_progress"] is True
                        assert st["owner_google_email"] == "founder@gmail.com"

                    # Invalid email rejected (403)
                    async with admin_sess.post(
                        "http://localhost/admin/password",
                        json={"password": "hacked-pin", "google_email": "not-an-email"},
                    ) as r:
                        assert r.status == 403

                    # Different Google account rejected (403)
                    async with admin_sess.post(
                        "http://localhost/admin/password",
                        json={"password": "hacked-pin", "google_email": "intruder@gmail.com"},
                    ) as r:
                        assert r.status == 403

                    # Valid matching Google account succeeds (200)
                    async with admin_sess.post(
                        "http://localhost/admin/password",
                        json={
                            "password": "new-rotated-pin",
                            "google_email": "founder@gmail.com",
                            "revoke_current": True,
                        },
                    ) as r:
                        assert r.status == 200
                        res = await r.json()
                        assert res["revoked_current_controller"] is True
                        assert res["authorized_google_account"] == "founder@gmail.com"

                # Old controller must be revoked, old password denied, new password granted
                revoked_msg = await recv_until(main_ws, "control_revoked")
                assert "side-channel" in revoked_msg["reason"]
                assert load_control_password(secret_file) == "new-rotated-pin"

                await main_ws.send_str(json.dumps({"type": "claim_control", "password": "secret-stage-pin"}))
                await recv_until(main_ws, "control_denied")

                await main_ws.send_str(json.dumps({"type": "claim_control", "password": "new-rotated-pin"}))
                await recv_until(main_ws, "control_granted")

        print("ALL CUE API + OBSERVER + PASSWORD LOCK + SIDE-CHANNEL TESTS PASSED")
    finally:
        for p in (cache_file, secret_file, owner_file, sock_file):
            if p.exists():
                p.unlink()
        await runner.cleanup()
        await admin_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
