"""No audio files, models or network access required."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tinyasr" / "src"))
with patch("ctypes.CDLL"):
    from recognizer import Recognizer, context_title
    from server import make_recognizer


class ContextTests(unittest.TestCase):
    def test_title(self):
        self.assertEqual(context_title(["  otevři  lamely!", "otevři lamely", " ", "žaluzie"]),
                         "otevři lamely. žaluzie.".encode())
        for bad in ["text", [None], ["\0"], ["ž" * 1024], [str(i) for i in range(33)]]:
            with self.assertRaises(ValueError):
                context_title(bad)

    def test_options(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"BEAM": "5"}):
            path = Path(tmp) / "options.json"
            self.assertFalse(make_recognizer(path).context)
            for score in (-1, 3.1, "bad", None):
                path.write_text(json.dumps({"context_phrases": ["private"], "context_score": score}))
                with self.assertLogs("tinyasr", "WARNING") as logs:
                    self.assertFalse(make_recognizer(path).context)
                self.assertNotIn("private", str(logs.output))
            path.write_text('{"context_phrases":["otevři lamely"]}', encoding="utf-8")
            with self.assertLogs("tinyasr", "INFO") as logs:
                r = make_recognizer(path)
            self.assertNotIn("lamely", str(logs.output))
            self.assertEqual((r.score, r.context), (1.3, "otevři lamely.".encode()))

    def run_job(self, r, lib):
        lib.tinyasr_file_new.return_value = 1
        lib.tinyasr_file_next.return_value = None
        with patch("recognizer._lib", lib), patch.object(r, "model", return_value=2):
            r.transcribe(bytes(320), "test", "cs")

    def test_disabled(self):
        for r in (Recognizer(1, 5), Recognizer(1, 1, ["abc"]), Recognizer(1, 5, ["abc"], 0)):
            lib = Mock()
            self.run_job(r, lib)
            lib.tinyasr_file_set_context.assert_not_called()

    def test_before_audio_on_each_file(self):
        r = Recognizer(2, 5, ["lamely"], 1.3)
        lib = Mock()
        for _ in range(2):
            self.run_job(r, lib)
        self.assertEqual(lib.tinyasr_file_set_context.call_args_list,
                         [call(1, b"lamely.", None, None, 1.3)] * 2)
        self.assertEqual([x[0] for x in lib.mock_calls[:3]],
                         ["tinyasr_file_new", "tinyasr_file_set_context", "tinyasr_file_push"])

    def test_comparison_uses_selected_context_only(self):
        r = Recognizer(2, 5, ["manual"], 1.3, 64)
        r.automatic = {("cs", 128): b"more", "cs": b"normal"}
        lib = Mock()
        lib.tinyasr_file_new.return_value = 1
        lib.tinyasr_file_next.return_value = None
        with patch("recognizer._lib", lib), patch.object(r, "model", return_value=2):
            r.transcribe(bytes(320), "test", "cs", 1, 1.6, 128)
            r.transcribe(bytes(320), "test", "cs", 4, 0, 128)
            lib.tinyasr_file_ha_context.assert_not_called()
            r.transcribe(bytes(320), "test", "cs", 4, 1.6, 128)
            lib.tinyasr_file_ha_context.assert_called_once_with(1, b"manual.", b"more", 1.6, 128)
            r.transcribe(bytes(320), "test", "cs")
            lib.tinyasr_file_ha_context.assert_called_with(1, b"manual.", b"normal", 1.3, 64)

    def test_cleanup_on_error(self):
        lib = Mock()
        lib.tinyasr_file_set_context.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            self.run_job(Recognizer(2, 5, ["abc"]), lib)
        lib.tinyasr_file_free.assert_called_once_with(1)

    def test_automatic_limits_and_manual_priority(self):
        for limit in (32, 64, 128, 256):
            r = Recognizer(2, 5, ["manual"], 1.3, limit)
            r.automatic = {"cs": b"desk\nhall"}
            lib = Mock()
            lib.tinyasr_file_ha_context.return_value = 3
            self.run_job(r, lib)
            lib.tinyasr_file_ha_context.assert_called_once_with(1, b"manual.", b"desk\nhall", 1.3, limit)
        with self.assertRaises(ValueError):
            Recognizer(2, 5, limit=1024)
