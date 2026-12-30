#!/usr/bin/env python3
"""Automated tests for Props & Stagehand Crew state machine & Module Lab endpoint."""

from __future__ import annotations

import asyncio
from pathlib import Path

from aiohttp import web

from prompter_server import create_app
from props_stagehand import build_stagehand_cues, validate_prop_transitions


def test_props_validation() -> None:
    presets = {"table": "backstage_left", "mic_gold": "backstage_left", "mic_blue": "backstage_right"}
    valid_tl = [
        {"id": "L01", "prop_moves": []},
        {
            "id": "L02",
            "prop_moves": [
                {"prop_id": "table", "prop_name": "長桌", "to_zone": "stage_left", "carrier": "場務-左翼"}
            ],
        },
        {"id": "L03", "prop_moves": []},
        {
            "id": "L04",
            "prop_moves": [
                {"prop_id": "table", "prop_name": "長桌", "to_zone": "backstage_left", "carrier": "場務-左翼"}
            ],
        },
    ]
    assert validate_prop_transitions(presets, valid_tl) == []
    cues = build_stagehand_cues(presets, valid_tl, lead_steps=2)
    assert len(cues) == 2
    assert cues[0]["warn_step_id"] == "L01"
    assert cues[1]["warn_step_id"] == "L02"

    # Cross-wing jump must be caught
    bad_tl = [{"id": "L01", "prop_moves": [{"prop_id": "table", "to_zone": "backstage_right", "carrier": "場務"}]}]
    errs = validate_prop_transitions(presets, bad_tl)
    assert len(errs) == 1 and "Cross-wing jump" in errs[0].reason

    # Teleportation without carrier must be caught
    tele_tl = [{"id": "L01", "prop_moves": [{"prop_id": "table", "to_zone": "center"}]}]
    errs2 = validate_prop_transitions(presets, tele_tl)
    assert len(errs2) == 1 and "Teleportation" in errs2[0].reason


async def test_modules_route() -> None:
    import aiohttp

    app = create_app(control_password="secret-stage-pin")
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"http://127.0.0.1:{port}/modules") as r:
                assert r.status == 200
                text = await r.text()
                assert "props-stagehand-crew" in text
            async with session.get(f"http://127.0.0.1:{port}/dance-lab") as r:
                assert r.status == 200
                dtext = await r.text()
                assert "測試功能" in dtext and "MediaPipe" in dtext
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    test_props_validation()
    asyncio.run(test_modules_route())
    print("ALL MODULE TESTS PASSED (props_stagehand + /modules lab)")
