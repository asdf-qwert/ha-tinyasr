"""Run with python -m unittest discover -s tests. No models or native library required."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tinyasr" / "src"))
with patch("ctypes.CDLL"):
    from corrections import Corrections
    from server import Handler


def fix(text, *rules, lang="en"):
    return Corrections([{"heard": h, "meant": m} for h, m in rules]).apply(text, lang)


class CorrectionTests(unittest.IsolatedAsyncioTestCase):
    def test_phrase(self):
        rule = ("otevřila melina terase", "otevři lamely na terase")
        self.assertEqual(fix("Otevřila Melina terase.", rule), "Otevři lamely na terase.")
        self.assertEqual(fix("Prosím, otevřila, Melina  terase!", rule), "Prosím, otevři lamely na terase!")
        self.assertEqual(fix("Otevr\u030cila Melina terase.", rule), "Otevři lamely na terase.")
        self.assertEqual(fix("Melina je na terase.", rule), "Melina je na terase.")

    def test_whole_words_only(self):
        self.assertEqual(fix("Turn on the lamps, lamp one.", ("lamp", "light")), "Turn on the lamps, light one.")
        self.assertEqual(fix("की क", ("क", "ख"), lang="hi"), "की ख")  # the vowel sign belongs to the word

    def test_single_pass_and_longest_first(self):
        self.assertEqual(fix("a b", ("a", "b"), ("b", "a")), "b a")
        self.assertEqual(fix("den light", ("den", "x"), ("den light", "y")), "y")

    def test_arabic(self):
        self.assertEqual(fix("شغل المكيب.", ("المكيب", "المكيف"), lang="ar"), "شغل المكيف.")
        self.assertEqual(fix("شغل\u200f المكيب؟", ("شغل المكيب", "شغل المكيف"), lang="ar"), "شغل المكيف؟")

    def test_unspaced(self):
        self.assertEqual(fix("打开可听灯。", ("可听", "客厅"), lang="zh-Hans"), "打开客厅灯。")

    def test_case(self):
        self.assertEqual(fix("Turn on the den.", ("den", "Den TV")), "Turn on the Den TV.")

    def test_bad_entries(self):
        with self.assertLogs("tinyasr", "ERROR") as logs:
            for entry in ({"heard": "", "meant": "x"}, {"heard": "x", "meant": ""}, {"heard": "?!", "meant": "x"}, {}):
                self.assertEqual(Corrections([entry]).apply("x y", "en"), "x y")
        self.assertEqual(len(logs.output), 4)
        for text in ("", "[]", "null"):
            self.assertEqual(Corrections.from_json(text).apply("as  is", "en"), "as  is")

    async def test_server(self):
        model = Mock()
        model.transcribe.return_value = "Turn on the lamb."
        rules = Corrections.from_json('[{"heard": "lamb", "meant": "lamp"}]')
        handler = Handler(model, None, None, fallback="en", corrections=rules)
        self.assertEqual((await handler.recognize()).data["text"], "Turn on the lamp.")


if __name__ == "__main__":
    unittest.main()
