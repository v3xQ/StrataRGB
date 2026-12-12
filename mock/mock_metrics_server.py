#!/usr/bin/env python3
"""Mock inference-engine /metrics server for local testing.

Serves the /metrics JSON shape the real engines emit and cycles the
live.state/live.phase pair through the four combinations verified by live
probe on 2026-12-12:
idle/null -> reading/"reading the prompt" -> generating/"thinking" ->
generating/"answering". The thinking case is the regression: live.state
alone says "generating" (green) but live.phase says "thinking" (yellow).

Two payload dialects (the classifier-relevant fields are identical):
    basalt (default)   live.slots is a dict; best/prefill extras
    strata             live.slots is a list; hardware/totals/parallel blocks

Usage: python mock/mock_metrics_server.py [port] [--engine basalt|strata]
Then:  python -m latent_light --dry-run --status-url http://127.0.0.1:18080/metrics
"""

import http.server
import json
import sys
import time

# (live.state, live.phase) — phase is the specific label, state the coarse one.
# Probe-verified against a real engine completion on 2026-12-12.
PHASES = [
    ("idle", None),
    ("reading", "reading the prompt"),
    ("generating", "thinking"),
    ("generating", "answering"),
]
SECONDS_PER_STATE = 4


def build_payload(state: str, phase, engine: str = "basalt") -> dict:
    busy = state != "idle"
    if engine == "strata":
        live = {
            "state": state,
            "phase": phase,
            "queued": 0,
            "slots": [{"state": "busy" if busy else "idle",
                       "tokens": 512 if state == "generating" else 0}],
            "hardware": {"vram_used_gb": 12.5},
            "totals": {"requests": 1 if busy else 0},
            "parallel": 1,
        }
    else:
        live = {
            "state": state,
            "load": None,
            "queued": 0,
            "slots": {"total": 1, "active": 1 if busy else 0, "queue_depth": 0},
            "queue": [],
            "prompt_tokens": 24453 if busy else None,
            "generated": 512 if state == "generating" else (0 if busy else None),
            "elapsed_s": round(time.time() % 60, 1) if busy else None,
            "tok_s": 58.4 if state == "generating" else None,
            "phase": phase,
            "prefill_tok_s_mean": 5800.0 if busy else None,
        }
    payload = {
        "engine": {"model": "example-model", "max_context": 131072,
                   "version": "0.7.2-mock"},
        "live": live,
        "requests": [],
        "time": time.time(),
    }
    if engine != "strata":
        payload["best"] = {}
    return payload


class Handler(http.server.BaseHTTPRequestHandler):
    engine = "basalt"

    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        state, phase = PHASES[int(time.time() // SECONDS_PER_STATE) % len(PHASES)]
        body = json.dumps(build_payload(state, phase, self.engine)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # silence
        pass


if __name__ == "__main__":
    args = sys.argv[1:]
    engine = "basalt"
    if "--engine" in args:
        i = args.index("--engine")
        engine = args[i + 1]
        del args[i:i + 2]
    if engine not in ("basalt", "strata"):
        sys.exit(f"unknown engine {engine!r} (basalt|strata)")
    port = int(args[0]) if args else 18080
    Handler.engine = engine
    http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
