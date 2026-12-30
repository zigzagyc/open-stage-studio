# OpenStage Prompter Cue API & Control Specification (v0.2 Lab Prototype)

> **Status:** Lab Prototype — Hardware bar display is disabled by default (`--enable-hardware-prompter` to re-enable).

## 1. Access Modes & Password Protection

* **All Plays Password Protected:** `prompter_server.py` rejects empty/short passwords (`< 4` chars) and auto-generates a random password into `.control_secret` (`chmod 0600`) if none is provided.
* **Observer Mode (Default, Read-Only):**
  * Clients open in read-only Observer Mode (`is_controller: false`).
  * When `play_in_progress` is `true`, setup/editor panels are hidden for a simplified live view.
  * Observers can independently switch languages via `set_observer_lang` (`source`, `zh-Hant`, `zh-Hans`, `en`, `es`, `ja`, `ko`) without affecting the main show.
* **Self-Practice Mode (Isolated Tab):**
  * Available automatically when no prompter service is running, or anytime via **Self-Practice** without communicating with the server or other users.
* **Controller Mode (Password-Gated):**
  * Requires `{"type": "claim_control", "password": "..."}`.
  * Server issues a session `control_token` in `control_granted` and enforces `sender is active_controller` on all show-mutating commands (`cue`, `blackout`, `config`, `sync_script`, `end_show`) and `X-Control-Token` / `X-Control-Password` on `POST /api/translate`.
  * When `play_in_progress` is `true`, taking control inherits the active show script and current cue index without resetting the stage.

## 2. Antigravity Side-Channel Control Session

* Local-only `0600` Unix domain socket: `.antigravity_control.sock` (never exposed over TCP).
* CLI: `antigravity_control.py` (`init`, `status`, `set-password`, `revoke`).
* `set-password` and `revoke` require a **valid Google account** matching `.control_owner` (`--google-email` or verified `--google-token` via Google `tokeninfo`).

## 3. WebSocket & HTTP Endpoints

* `GET /console` — Observer / Controller / Self-Practice UI (`test_console.html`)
* `GET /bar` & `WS /ws?role=display` — Hardware bar display (returns `503` / closes `1008` unless `--enable-hardware-prompter` is passed)
* `GET /api/languages` — Supported UI/translation languages
* `POST /api/translate` — Protected by `X-Control-Token` or `X-Control-Password`
* `WS /ws?role=console` — Live `session_state`, `cue`, `blackout`, `observer_script`, `claim_control`, `release_control`, `set_observer_lang`
