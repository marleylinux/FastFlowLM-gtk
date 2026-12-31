"""Unit tests for FastFlowLM-gtk parsing, themes, and session helpers."""
import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import init_gi  # noqa: F401
from gi.repository import Gtk, Pango

import sessions
import theme
import utils


class TestFastFlowLM(unittest.TestCase):
    def test_markdown_to_pango_valid_markup(self):
        samples = [
            "Hello **bold** and *italic* and ***bold italic***",
            "___triple under___ and __double__ and _single_ and snake_case_var",
            "Inline `a < b && c > d` with `my_func_name()`",
            "- bullet one\n* bullet two\n  - nested",
            "Escaping & <tag> > 0",
        ]
        for s in samples:
            markup = utils.markdown_to_pango(s)
            ok, *_ = Pango.parse_markup(markup, -1, "\x00")
            self.assertTrue(ok, f"Invalid Pango markup for {s!r}: {markup!r}")

    def test_markdown_bold_italic_tag_nesting(self):
        markup = utils.markdown_to_pango("***bold italic***")
        self.assertEqual(markup, "<b><i>bold italic</i></b>")

    def test_parse_message_fenced_code(self):
        msg = "Before\n```python\nprint('hi')\n```\nAfter"
        chunks = utils.parse_message(msg)
        types = [c[0] for c in chunks]
        self.assertIn("code", types)
        code_chunk = next(c for c in chunks if c[0] == "code")
        self.assertEqual(code_chunk[1].strip(), "print('hi')")
        self.assertEqual(code_chunk[2], "python")

    def test_model_logos_exist_in_assets(self):
        assets_dir = os.path.join(SRC_DIR, "assets")
        families = [
            "qwen3:4b",
            "gemma3:4b",
            "llama3.2:3b",
            "deepseek-r1:8b",
            "lfm2:1.2b",
            "whisper-v3",
            "nanbeige-3b",
            "gpt-oss:20b",
            "mistral:7b",
            "phi4:mini",
        ]
        for model in families:
            logo = utils.get_model_logo_file(model)
            self.assertIsNotNone(logo, f"Missing logo mapping for {model}")
            self.assertTrue(
                os.path.isfile(os.path.join(assets_dir, logo)),
                f"Missing asset file {logo}",
            )

    def test_theme_css_parses_and_geforce_has_dark_fg(self):
        errors = []
        provider = Gtk.CssProvider()
        provider.connect("parsing-error", lambda _p, _s, err: errors.append(err.message))
        provider.load_from_string(utils.CSS)
        self.assertEqual(errors, [], f"Base CSS parse errors: {errors}")

        for name in theme.THEME_PALETTES:
            errors.clear()
            css = theme.build_theme_css(name)
            provider.load_from_string(css)
            self.assertEqual(errors, [], f"Theme {name} CSS parse errors: {errors}")

        geforce_css = theme.build_theme_css("geforce")
        self.assertIn("--accent-fg-color: #0b1400;", geforce_css)

    def test_session_save_and_load_metadata(self):
        class _DummyApp:
            def __init__(self, history_dir):
                self.history_dir = history_dir
                self.current_session_id = "sess1"
                self.current_model = "qwen3:4b"
                self.system_prompt = "You are helpful."
                self.temperature = 0.7
                self.history = [{"role": "user", "content": "Hi there"}]
                self.sessions_metadata = []

            def update_history_ui(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            app = _DummyApp(tmp)
            sessions.save_session(app)
            app.sessions_metadata = []
            sessions.load_history_metadata(app)
            self.assertEqual(len(app.sessions_metadata), 1)
            self.assertEqual(app.sessions_metadata[0]["id"], "sess1")
            self.assertEqual(app.sessions_metadata[0]["title"], "Hi there")


if __name__ == "__main__":
    unittest.main()
