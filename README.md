![LatentLight](docs/latent_light_dark_header.png)

# LatentLight

See what your inference engine is doing — in color.

LatentLight drives every OpenRGB-visible device to a color reflecting the
live state of a local LLM inference engine (Strata, basalt-ada, or anything
speaking the same `/metrics` dialect):

| Engine state              | Color         |
|---------------------------|---------------|
| reading the prompt        | blue          |
| thinking                  | yellow        |
| answering                 | green         |
| idle                      | red           |
| engine unreachable (down) | dark (black)  |

One daemon, two engine profiles (`strata` | `basalt`, default `basalt`).
Both engines speak the same `/metrics` dialect, so the profiles behave
identically today — the selector exists so engine-specific dot-paths, rules,
and colors can diverge without code changes. The daemon polls
`http://127.0.0.1:8080/metrics` (default — same machine; every 5 s,
parameterized) and classifies using the `live.phase` / `live.state` pair
(configurable dot-paths, `phase_path` / `state_path`). `live.phase` is the
specific label and is matched first — e.g. while reasoning, `live.state` is
the coarse `"generating"` (which alone looks like *answering*) and
`live.phase` is `"thinking"`. Colors, poll interval, and the matching rules
are all configurable. Python 3.10+; runs on Windows and any platform.

## Known engine combinations (probe-verified live, 2026-12-12)

| `live.state` | `live.phase`         | Color  |
|--------------|----------------------|--------|
| `idle`       | `null`               | red    |
| `reading`    | `reading the prompt` | blue   |
| `generating` | `thinking`           | yellow |
| `generating` | `answering`/`null`   | green  |

Engine unreachable (`/metrics` not answering — engine down or restarting):
the `down` state maps to RGB(0, 0, 0) — lights dark. Black is off on
virtually all devices; a few firmwares keep a minimum glow.

Any transition logs the raw pair (`state=... raw live.state=... live.phase=...`)
so unmapped combinations are visible in `latentlight.log` for rule tuning.

## Layout

- `latent_light/config.py` — YAML config, engine profiles, validated defaults
- `latent_light/status.py` — poll + classify
- `latent_light/lights.py` — OpenRGB SDK wrapper (per-device failures isolated, auto-reconnect)
- `latent_light/daemon.py` — main loop, CLI, logging
- `mock/mock_metrics_server.py` — cycles live.state idle→reading→thinking→answering; `--engine basalt|strata` payload dialects
- `tests/` — unit + end-to-end (mock metrics server, stubbed OpenRGB)

## Quick start

1. OpenRGB installed and running with the SDK server enabled
   (**Settings → General → Server**, port 6742).
2. Copy this repo somewhere permanent (e.g. `C:\LatentLight`), then:
   ```
   cd C:\LatentLight
   python -m venv venv
   venv\Scripts\pip install -r requirements.txt
   ```
3. Smoke test without touching hardware:
   `venv\Scripts\python -m latent_light --dry-run --once`
4. One live poll: `venv\Scripts\python -m latent_light --once` — watch the
   `first payload: live.state=...` log line; if a state shows as
   `unrecognized ... -> fallback`, tune `phase_rules` in `config.yaml`.
5. Run for real (console-free on Windows): `venv\Scripts\pythonw -m latent_light`

No `config.yaml` needed — the built-in defaults already target a local
engine on the same machine with the `basalt` profile. Copy
`config.example.yaml` to `config.yaml` only to tune (or switch
`engine: strata`).

## Run at logon (Windows Task Scheduler)

OpenRGB talks to USB/HID devices, so the task must run in the logged-in
user's interactive session — not as LocalSystem. PowerShell (as the user):

```powershell
$action = New-ScheduledTaskAction -Execute "C:\LatentLight\venv\Scripts\pythonw.exe" `
    -Argument "-m latent_light" -WorkingDirectory "C:\LatentLight"
$trigger = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "LatentLight" -Action $action -Trigger $trigger `
    -Description "LatentLight status lights for the local inference engine" -Force
```

`-WorkingDirectory` matters: the `latent_light` package is imported from the
repo directory and `latentlight.log` is written there. Start now with
`Start-ScheduledTask -TaskName "LatentLight"`; remove with
`Unregister-ScheduledTask -TaskName "LatentLight" -Confirm:$false`.

On Linux, run under your user session (e.g. a systemd user unit, or
`nohup venv/bin/python -m latent_light &`).

## Configuration

Precedence: CLI flags / env vars > `config.yaml` > engine-profile defaults >
built-in defaults.

CLI: `--config --engine --status-url --interval --openrgb-host --openrgb-port
--log-file --log-level --dry-run --once`

Env: `LATENTLIGHT_CONFIG`, `LATENTLIGHT_ENGINE`, `LATENTLIGHT_STATUS_URL`,
`LATENTLIGHT_POLL_INTERVAL`, `OPENRGB_HOST`, `OPENRGB_PORT`.

## Tests

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest tests.test_status -v
.venv/bin/python tests/test_e2e.py
```

## Credits

Merges StrataRGB and BasaltRGB (both v3xQ, MIT) into one daemon with engine
profiles. basalt-ada's `/metrics` vocabulary was verified identical to
Strata's by live probe on 2026-12-12.
