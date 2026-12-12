import unittest

from latent_light.config import (
    ENGINE_PROFILES,
    Config,
    apply_engine,
    load_config,
)
from latent_light.status import classify, extract_state, fetch_status


def payload(state, phase=None):
    """Minimal /metrics-shaped payload with the given live.state/live.phase."""
    return {"engine": {"model": "x"}, "live": {"state": state, "phase": phase,
                                               "queued": 0}}


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()

    def test_sample_from_basalt_dialect_idle(self):
        # Trimmed real /metrics capture (engine/model identifiers generalized),
        # idle.
        p = {
            "engine": {"model": "example-model", "version": "0.7.2",
                       "max_context": 131072},
            "live": {"state": "idle", "load": None, "queued": 0,
                     "slots": {"total": 1, "active": 0, "queue_depth": 0},
                     "queue": [], "phase": None},
            "requests": [],
            "best": {},
        }
        self.assertEqual(classify(p, self.cfg), "idle")

    def test_captured_phase_pairs(self):
        # The four (state, phase) pairs observed live during a basalt-ada
        # completion, 2026-12-12 — identical vocabulary to Strata.
        for state, phase, want in [
            ("reading", "reading the prompt", "reading"),
            ("generating", "thinking", "thinking"),
            ("generating", "answering", "answering"),
            ("idle", None, "idle"),
        ]:
            self.assertEqual(classify(payload(state, phase), self.cfg), want)

    def test_reading(self):
        self.assertEqual(classify(payload("reading"), self.cfg), "reading")

    def test_thinking(self):
        self.assertEqual(classify(payload("thinking"), self.cfg), "thinking")

    def test_answering_variants(self):
        self.assertEqual(classify(payload("answering"), self.cfg), "answering")
        self.assertEqual(classify(payload("generating"), self.cfg), "answering")
        self.assertEqual(classify(payload("generating", "answering"), self.cfg),
                         "answering")

    def test_phase_overrides_state(self):
        # Regression: while reasoning, live.state is the coarse "generating"
        # (which alone would map to green) and live.phase is "thinking".
        self.assertEqual(classify(payload("generating", "thinking"), self.cfg),
                         "thinking")
        self.assertEqual(classify(payload("generating", "reading the prompt"),
                                   self.cfg), "reading")
        # Empty-string phase is treated as absent -> falls back to state.
        self.assertEqual(classify(payload("generating", ""), self.cfg),
                         "answering")

    def test_long_form_states(self):
        self.assertEqual(classify(payload("reading the prompt"), self.cfg), "reading")
        self.assertEqual(classify(payload("running tool: web_search"), self.cfg), "thinking")

    def test_unknown_state_falls_back(self):
        self.assertEqual(classify(payload("warming kv cache"), self.cfg), "thinking")

    def test_unreachable_goes_dark_by_default(self):
        # Engine-down default: lights dark (black), not idle-red.
        self.assertEqual(classify(None, self.cfg), "down")
        self.cfg.unreachable_state = "idle"
        self.assertEqual(classify(None, self.cfg), "idle")

    def test_case_insensitive(self):
        self.assertEqual(classify(payload("Reading The Prompt"), self.cfg), "reading")

    def test_missing_live_state(self):
        self.assertEqual(classify({"engine": {}}, self.cfg), "thinking")
        self.assertEqual(classify({"live": {}}, self.cfg), "thinking")
        self.assertEqual(classify({"live": None}, self.cfg), "thinking")

    def test_custom_state_path(self):
        cfg = Config()
        cfg.state_path = "live.slots.0.state"
        p = {"live": {"slots": [{"state": "thinking"}, {"state": "idle"}]}}
        self.assertEqual(classify(p, cfg), "thinking")


class ExtractTests(unittest.TestCase):
    def test_extract_state(self):
        self.assertEqual(extract_state({"live": {"state": "idle"}}), "idle")
        self.assertIsNone(extract_state({}, "live.state"))
        self.assertIsNone(extract_state({"live": "junk"}, "live.state"))
        self.assertIsNone(extract_state({"live": {"state": None}}, "live.state"))


class EngineProfileTests(unittest.TestCase):
    def test_default_engine(self):
        self.assertEqual(Config().engine, "basalt")
        self.assertEqual(load_config("/nonexistent/x.yaml").engine, "basalt")

    def test_yaml_engine_selects_profile(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w") as fh:
                fh.write("engine: strata\n")
            cfg = load_config(path)
        self.assertEqual(cfg.engine, "strata")
        # Same dialect today: classification behavior is identical.
        self.assertEqual(classify(payload("generating", "thinking"), cfg), "thinking")

    def test_unknown_engine_rejected(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w") as fh:
                fh.write("engine: toaster\n")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_apply_engine_switches_profile(self):
        cfg = Config()
        apply_engine(cfg, "strata")
        self.assertEqual(cfg.engine, "strata")
        with self.assertRaises(ValueError):
            apply_engine(cfg, "nope")

    def test_profiles_registered(self):
        self.assertEqual(sorted(ENGINE_PROFILES), ["basalt", "strata"])


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = Config()
        self.assertEqual(cfg.poll_seconds, 5.0)
        self.assertEqual(cfg.status_url, "http://127.0.0.1:8080/metrics")
        self.assertEqual(cfg.state_path, "live.state")
        self.assertEqual(cfg.phase_path, "live.phase")
        self.assertEqual(cfg.colors["reading"], (0, 0, 255))
        self.assertEqual(cfg.colors["idle"], (255, 0, 0))
        self.assertEqual(cfg.colors["down"], (0, 0, 0))
        self.assertEqual(cfg.unreachable_state, "down")

    def test_load_yaml_overrides(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w") as fh:
                fh.write(
                    "poll_seconds: 2\n"
                    "state_path: live.phase\n"
                    "phase_path: live.label\n"
                    "colors:\n"
                    "  idle: [10, 20, 30]\n"
                    "phase_rules:\n"
                    "  - {contains: 'decode', state: answering}\n"
                    "unreachable_state: thinking\n"
                )
            cfg = load_config(path)
        self.assertEqual(cfg.poll_seconds, 2.0)
        self.assertEqual(cfg.state_path, "live.phase")
        self.assertEqual(cfg.phase_path, "live.label")
        self.assertEqual(cfg.colors["idle"], (10, 20, 30))
        self.assertEqual(cfg.colors["reading"], (0, 0, 255))  # default kept
        self.assertEqual(cfg.phase_rules, [("decode", "answering")])
        self.assertEqual(cfg.unreachable_state, "thinking")

    def test_missing_config_file_uses_defaults(self):
        # Zero-config deployment: no config.yaml on disk.
        cfg = load_config("/nonexistent/no-such-config.yaml")
        self.assertEqual(cfg.unreachable_state, "down")
        self.assertEqual(cfg.status_url, "http://127.0.0.1:8080/metrics")
        self.assertEqual(cfg.colors["down"], (0, 0, 0))

    def test_bad_color_rejected(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w") as fh:
                fh.write("colors:\n  idle: [300, 0, 0]\n")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_bad_state_rejected(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.yaml")
            with open(path, "w") as fh:
                fh.write("unreachable_state: purple\n")
            with self.assertRaises(ValueError):
                load_config(path)


class FetchTests(unittest.TestCase):
    def test_unreachable_returns_none(self):
        # Port 1 on loopback: connection refused fast.
        self.assertIsNone(fetch_status("http://127.0.0.1:1/metrics", timeout_s=2))


if __name__ == "__main__":
    unittest.main()
