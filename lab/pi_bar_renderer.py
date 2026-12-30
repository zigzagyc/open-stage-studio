#!/usr/bin/env python3
"""Target Raspberry Pi Native Bar-Display Renderer (SDL2/Pygame, no Chromium).

Intended for Raspberry Pi OS Lite (KMS/DRM) with:
  sudo apt install python3-pygame python3-aiohttp fonts-noto-cjk
Not required to run the Mac browser simulator; kept here for Pi hardware testing.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import aiohttp

try:
    import pygame
except ImportError:
    print("pygame is required on the Raspberry Pi: sudo apt install python3-pygame")
    sys.exit(1)

CACHE_FILE = Path(__file__).resolve().parent / "cached_script.json"
WIDTH, HEIGHT = 1920, 515


class NativeBarRenderer:
    def __init__(self) -> None:
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.NOFRAME)
        pygame.mouse.set_visible(False)
        self.font_main = pygame.font.SysFont("Noto Sans CJK TC,PingFang TC,sans-serif", 52, bold=True)
        self.font_meta = pygame.font.SysFont("Noto Sans CJK TC,PingFang TC,sans-serif", 28, bold=True)
        self.font_next = pygame.font.SysFont("Noto Sans CJK TC,PingFang TC,sans-serif", 26)
        self.blackout = False
        self.flip_x = False
        self.cue: dict[str, Any] = {
            "speaker": "OPENSTAGE",
            "speaker_color": "#FFD166",
            "scene": "Standby",
            "line": "Waiting for console cue...",
            "next_line": "",
            "progress": 0.0,
        }

    def draw(self) -> None:
        self.screen.fill((0, 0, 0))
        if not self.blackout:
            speaker_surf = self.font_meta.render(f" {self.cue.get('speaker', '')} ", True, (0, 0, 0), (255, 209, 102))
            scene_surf = self.font_meta.render(self.cue.get("scene", ""), True, (140, 150, 165))
            line_surf = self.font_main.render(self.cue.get("line", ""), True, (255, 255, 255))
            next_surf = self.font_next.render(f"NEXT: {self.cue.get('next_line', '')}", True, (125, 133, 148))

            self.screen.blit(speaker_surf, (48, 36))
            self.screen.blit(scene_surf, (WIDTH - scene_surf.get_width() - 48, 38))
            self.screen.blit(line_surf, (48, 175))
            self.screen.blit(next_surf, (48, 410))

            prog = max(0.0, min(1.0, float(self.cue.get("progress", 0.0))))
            pygame.draw.rect(self.screen, (255, 209, 102), (0, HEIGHT - 6, int(WIDTH * prog), 6))

            if self.flip_x:
                flipped = pygame.transform.flip(self.screen, True, False)
                self.screen.blit(flipped, (0, 0))

        pygame.display.flip()


async def run_client(ws_url: str) -> None:
    renderer = NativeBarRenderer()
    renderer.draw()
    retry = 0.5
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.ws_connect(ws_url, heartbeat=15) as ws:
                    retry = 0.5
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            data = json.loads(msg.data)
                            t = data.get("type")
                            if t == "cue":
                                renderer.cue = data
                            elif t == "blackout":
                                renderer.blackout = bool(data.get("active", False))
                            elif t == "config":
                                renderer.flip_x = bool(data.get("flip_x", False))
                            renderer.draw()
            except Exception:
                await asyncio.sleep(retry)
                retry = min(5.0, retry * 1.5)


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://localhost:8765/ws?role=display"
    asyncio.run(run_client(url))
