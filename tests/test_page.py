"""Run with python -m unittest discover -s tests. No models or native library required."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tinyasr" / "src"))
with patch("ctypes.CDLL"):
    import page
    from corrections import Corrections
ADMIN = {"X-Remote-User-Groups": "system-admin"}


class PageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.model = Mock(beam=4, score=1.3, limit=64)
        self.model.transcribe.side_effect = lambda pcm, pack, code, beam, score, limit: "turn on the lamp" if beam > 2 else "turn on lamb"
        self.recordings = page.Recordings(True)
        self.page = page.Page(self.model, Corrections([]), self.recordings)
        self.options = {"threads": 3, "corrections": []}
        self.supervisor = AsyncMock(side_effect=self.fake_supervisor)
        for p in (patch.object(page, "supervisor", self.supervisor), patch.object(page, "INGRESS", "127.0.0.1")):
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(TestServer(self.page.app()), headers=ADMIN)
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def fake_supervisor(self, method, path, body=None):
        if method == "POST":
            self.options = body["options"]
        return dict(self.options)

    def record(self, n=1, heard="Turn on the lamb."):
        for _ in range(n):
            self.recordings.add(bytes(32000), heard, "en-US", "pack", "en")

    async def post(self, path, **body):
        response = await self.client.post("/api/" + path, json=body)
        return response.status, await (response.json() if response.status == 200 else response.text())

    async def test_access(self):
        for groups in ("", "system-users", "not-system-admin"):
            self.assertEqual((await self.client.get("/", headers={"X-Remote-User-Groups": groups})).status, 403)
        self.assertEqual((await self.client.get("/")).status, 200)
        self.assertEqual((await self.client.post("/api/forget", data="{}")).status, 415)
        with patch.object(page, "INGRESS", "172.30.32.2"):
            self.assertEqual((await self.client.get("/api/state")).status, 403)

    async def test_limits_and_off(self):
        self.record(25)
        self.recordings.add(bytes(31 * 32000), "long", "en", "pack", "en")
        self.assertEqual([r["id"] for r in self.recordings.items], list(range(6, 26)))
        self.assertEqual((await self.client.get("/api/recordings/25.wav")).status, 200)
        self.assertEqual((await self.client.get("/api/recordings/1.wav")).status, 404)
        status, state = await self.post("keep", keep=False)
        self.assertEqual((status, state["recordings"], self.options["keep_recordings"]), (200, [], False))
        self.record()
        self.assertFalse(self.recordings.items)

    async def test_off_erases_even_if_saving_fails(self):
        self.record()
        self.supervisor.side_effect = ValueError("no")
        with self.assertLogs("tinyasr", "ERROR"):
            self.assertEqual((await self.post("keep", keep=False))[0], 502)
        self.assertFalse(self.recordings.items or self.recordings.keep)

    async def test_compare(self):
        self.record(2)
        self.assertEqual((await self.post("compare", beam=4, ids=[1, 2]))[0], 400)
        await self.post("recordings/1", said="Turn on the lamp")
        _, good = await self.post("compare", beam=4, ids=[1, 2])
        _, bad = await self.post("compare", beam=1, ids=[1, 2])
        self.assertEqual((good["count"], good["exact"], good["wrong"], good["total"]), (1, 1, 0, 4))
        self.assertEqual((bad["exact"], bad["wrong"]), (0, 2))
        for beam in (0, 9, "4", None, True):
            self.assertEqual((await self.post("compare", beam=beam, ids=[1]))[0], 400)

    async def test_context_profiles(self):
        self.record()
        await self.post("recordings/1", said="Turn on the lamp")
        status, result = await self.post("compare", beam=5, ids=[1], score=0, limit=128)
        self.assertEqual((status, result["score"], result["limit"]), (200, 0, 128))
        self.assertEqual(self.model.transcribe.call_args.args[-3:], (5, 0, 128))
        self.assertEqual((self.model.beam, self.model.score, self.model.limit), (4, 1.3, 64))
        self.supervisor.assert_not_called()
        for score, limit in ((-1, 64), (3.1, 64), (True, 64), (1, 90), (1, "64")):
            self.assertEqual((await self.post("compare", beam=5, ids=[1], score=score, limit=limit))[0], 400)
        status, data = await self.post("beam", beam=5, score=1.6, limit=128)
        self.assertEqual((status, data["score"], data["limit"]), (200, 1.6, 128))
        self.assertEqual(self.options["context_limit"], "128")
        self.assertEqual(self.options["threads"], 3)

    async def test_corrections(self):
        self.record()
        _, state = await self.post("corrections", heard="the lamb", meant="the lamp")
        self.assertEqual(state["recordings"][0]["sent"], "Turn on the lamp.")
        self.assertEqual(self.options, {"threads": 3, "corrections": [{"heard": "the lamb", "meant": "the lamp"}]})
        _, state = await self.post("corrections", heard="The Lamb!", meant="the light")
        self.assertEqual(state["corrections"], [{"heard": "The Lamb!", "meant": "the light"}])
        for heard, meant in (("", "x"), ("x", ""), ("X.", "x")):
            self.assertEqual((await self.post("corrections", heard=heard, meant=meant))[0], 400)
        _, state = await self.post("corrections/remove", heard="The Lamb!", meant="the light")
        self.assertEqual((state["corrections"], self.options["corrections"]), ([], []))

    async def test_failed_save_changes_nothing(self):
        self.supervisor.side_effect = ValueError("no")
        with self.assertLogs("tinyasr", "ERROR"):
            self.assertEqual((await self.post("corrections", heard="a", meant="b"))[0], 502)
            self.assertEqual((await self.post("beam", beam=2))[0], 502)
        self.assertEqual((self.page.corrections.entries, self.model.beam), ([], 4))

    async def test_beam(self):
        self.assertEqual((await self.post("beam", beam=2))[1]["beam"], 2)
        self.assertEqual(self.options["beam"], 2)


if __name__ == "__main__":
    unittest.main()
