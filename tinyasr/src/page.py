"""The accuracy test page: recent recordings, a comparison of beam widths, and corrections."""
import asyncio
import io
import logging
import os
import statistics
import time
import unicodedata
import wave
from collections import deque

from aiohttp import UnixConnector, ClientError, ClientSession, ClientTimeout, web

from corrections import Corrections, split
from recognizer import RATE, Recognizer
from vocabulary import LIMITS

log = logging.getLogger("tinyasr")
PORT = 8099
INGRESS = "172.30.32.2"  # the Supervisor; nothing else may open the page
LIMIT = 20
MAX_SECONDS = 30
HERE = os.path.dirname(os.path.abspath(__file__))


def edits(reference: list[str], hypothesis: list[str]) -> int:
    """Word insertions, deletions and substitutions. By asdf-qwert (github.com/al-faheem/ha-tinyasr/pull/3)."""
    row = list(range(len(hypothesis) + 1))
    for word in reference:
        new = [row[0] + 1]
        for j, other in enumerate(hypothesis):
            new.append(min(row[j + 1] + 1, new[-1] + 1, row[j] + (word != other)))
        row = new
    return row[-1]


def words(text: str, lang: str) -> list[str]:
    return [w[0] for w in split(unicodedata.normalize("NFC", text), lang)]


class Recordings:
    """The last voice commands, in memory only."""

    def __init__(self, keep: bool = False) -> None:
        self.keep = keep
        self.items = deque(maxlen=LIMIT)
        self.last_id = 0

    def add(self, pcm: bytes, heard: str, lang: str, pack: str, code: str) -> None:
        if not self.keep or not pcm or len(pcm) > MAX_SECONDS * RATE * 2:
            return
        self.last_id += 1
        self.items.append({"id": self.last_id, "time": time.time(), "pcm": pcm, "heard": heard, "lang": lang,
                           "pack": pack, "code": code, "said": None})

    def set_keep(self, keep: bool) -> None:
        self.keep = keep
        if not keep:
            self.items.clear()

    def get(self, number: int) -> dict:
        for item in self.items:
            if item["id"] == number:
                return item
        raise web.HTTPNotFound(text="This recording is no longer kept.")


async def supervisor(method: str, path: str, body: dict | None = None) -> dict:
    headers = {"Authorization": "Bearer " + os.environ.get("SUPERVISOR_TOKEN", "")}
    socket_path = os.environ.get("SUPERVISOR_SOCKET")
    connector = UnixConnector(path=socket_path) if socket_path else None
    async with ClientSession(timeout=ClientTimeout(total=15), headers=headers, connector=connector) as session:
        async with session.request(method, "http://supervisor/addons/self/" + path, json=body) as response:
            answer = await response.json()
            if response.status != 200:
                raise ValueError(answer.get("message") or f"HTTP {response.status}")
            return answer.get("data") or {}


@web.middleware
async def guard(request: web.Request, handler) -> web.StreamResponse:
    if request.remote != INGRESS:
        raise web.HTTPForbidden(text="Open this page from Home Assistant.")
    if "system-admin" not in request.headers.get("X-Remote-User-Groups", "").split(","):
        raise web.HTTPForbidden(text="Only administrators can open this page. If you are one, update the Supervisor.")
    if request.method == "POST" and request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType()  # other sites cannot send this type
    response = await handler(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Page:
    def __init__(self, recognizer: Recognizer, corrections: Corrections, recordings: Recordings) -> None:
        self.recognizer, self.corrections, self.recordings = recognizer, corrections, recordings
        self.saving = asyncio.Lock()
        self.testing = asyncio.Lock()

    def app(self) -> web.Application:
        app = web.Application(middlewares=[guard])
        app.add_routes([
            web.get("/", self.index), web.get("/api/state", self.state),
            web.get(r"/api/recordings/{id:\d+}.wav", self.audio),
            web.post(r"/api/recordings/{id:\d+}", self.said),
            web.post("/api/forget", self.forget), web.post("/api/keep", self.keep), web.post("/api/beam", self.beam),
            web.post("/api/compare", self.compare),
            web.post("/api/corrections", self.correct), web.post("/api/corrections/remove", self.uncorrect),
        ])
        return app

    async def start(self) -> None:
        runner = web.AppRunner(self.app(), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()

    async def save(self, **changes) -> None:
        """Store options, so they survive a restart and show up in the app's configuration."""
        try:
            options = await supervisor("GET", "options/config")
            await supervisor("POST", "options", {"options": options | changes})
        except (ClientError, TimeoutError, ValueError) as err:
            log.error("Failed to save options (%s)", type(err).__name__)
            raise web.HTTPBadGateway(text="Home Assistant did not save the change.")

    async def index(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(os.path.join(HERE, "page.html"))

    async def state(self, request: web.Request) -> web.Response:
        return web.json_response({
            "score": self.recognizer.score, "limit": self.recognizer.limit,
            "automatic": bool(self.recognizer.automatic), "manual": bool(self.recognizer.context),
            "keep": self.recordings.keep, "beam": self.recognizer.beam, "corrections": self.corrections.entries,
            "recordings": [{
                "id": r["id"], "time": r["time"], "lang": r["lang"], "seconds": len(r["pcm"]) / 2 / RATE,
                "heard": r["heard"], "sent": self.corrections.apply(r["heard"], r["code"]), "said": r["said"],
                "right": r["said"] is not None and words(r["said"], r["code"]) == words(r["heard"], r["code"]),
            } for r in reversed(self.recordings.items)]})

    async def audio(self, request: web.Request) -> web.Response:
        item = self.recordings.get(int(request.match_info["id"]))
        out = io.BytesIO()
        with wave.open(out, "wb") as f:
            f.setparams((1, 2, RATE, 0, "NONE", ""))
            f.writeframes(item["pcm"])
        return web.Response(body=out.getvalue(), content_type="audio/wav")

    async def said(self, request: web.Request) -> web.Response:
        item = self.recordings.get(int(request.match_info["id"]))
        text = str((await request.json()).get("said") or "").strip()
        item["said"] = text if words(text, item["code"]) else None
        return await self.state(request)

    async def forget(self, request: web.Request) -> web.Response:
        number = (await request.json()).get("id")
        if number is None:
            self.recordings.items.clear()
        else:
            self.recordings.items.remove(self.recordings.get(number))
        return await self.state(request)

    async def keep(self, request: web.Request) -> web.Response:
        keep = (await request.json()).get("keep") is True
        async with self.saving:
            if not keep:
                self.recordings.set_keep(False)  # erase even if saving fails
            await self.save(keep_recordings=keep)
            self.recordings.set_keep(keep)
        return await self.state(request)

    async def beam(self, request: web.Request) -> web.Response:
        beam, score, limit = self.profile(await request.json())
        async with self.saving:
            await self.save(beam=beam, context_score=score, context_limit=str(limit))
            self.recognizer.beam, self.recognizer.score, self.recognizer.limit = beam, score, limit
        return await self.state(request)

    @staticmethod
    def valid_beam(body: dict) -> int:
        beam = body.get("beam")
        if type(beam) is not int or not 1 <= beam <= 8:
            raise web.HTTPBadRequest(text="The beam width must be from 1 to 8.")
        return beam

    def profile(self, body: dict) -> tuple[int, float, int]:
        beam = self.valid_beam(body)
        score = body.get("score", self.recognizer.score)
        limit = body.get("limit", self.recognizer.limit)
        if type(score) not in (int, float) or not 0 <= score <= 3:
            raise web.HTTPBadRequest(text="Invalid context strength.")
        if type(limit) is not int or limit not in LIMITS:
            raise web.HTTPBadRequest(text="Invalid phrase limit.")
        return beam, float(score), limit

    async def compare(self, request: web.Request) -> web.Response:
        if self.testing.locked():
            raise web.HTTPConflict(text="Comparison already running.")
        async with self.testing:
            return await self.measure(await request.json())

    async def measure(self, body: dict) -> web.Response:
        beam, score, limit = self.profile(body)
        items = [r for r in self.recordings.items if r["id"] in body.get("ids", []) and r["said"]]
        if not items:
            raise web.HTTPBadRequest(text="Fill in what you said for at least one recording.")
        # Do not keep removed recordings alive for the duration of a batch.
        selected = [(r["id"], r["said"]) for r in items]
        del items
        run = asyncio.get_running_loop().run_in_executor
        times, exact, wrong, total = [], 0, 0, 0
        try:
            for i, (number, reference) in enumerate([selected[0], *selected]):
                item = self.recordings.get(number)
                if not self.recordings.keep or reference != item["said"]:
                    raise web.HTTPConflict(text="Recording list changed.")
                start = time.perf_counter()
                text = await run(None, self.recognizer.transcribe, item["pcm"], item["pack"], item["code"], beam, score, limit)
                if not self.recordings.keep or self.recordings.get(number)["said"] != reference:
                    raise web.HTTPConflict(text="Recording list changed.")
                if i == 0:
                    continue  # the first run only warms up
                times.append(time.perf_counter() - start)
                said, heard = words(item["said"], item["code"]), words(text, item["code"])
                errors = edits(said, heard)
                exact, wrong, total = exact + (errors == 0), wrong + errors, total + len(said)
        except web.HTTPException:
            raise
        except Exception as err:
            log.exception("comparison failed")
            raise web.HTTPInternalServerError(text=f"Recognition failed: {type(err).__name__}")
        return web.json_response({"beam": beam, "score": score, "limit": limit, "count": len(selected), "exact": exact, "wrong": wrong, "total": total,
                                  "median": statistics.median(times), "slowest": max(times)})

    async def correct(self, request: web.Request) -> web.Response:
        body = await request.json()
        entry = {k: " ".join(str(body.get(k) or "").split()) for k in ("heard", "meant")}
        key = words(entry["heard"], "")
        if not key or not entry["meant"]:
            raise web.HTTPBadRequest(text="Fill in both texts.")
        if key == words(entry["meant"], ""):
            raise web.HTTPBadRequest(text="Both texts are the same.")
        await self.save_corrections(lambda old: [e for e in old if words(str(e.get("heard")), "") != key] + [entry])
        return await self.state(request)

    async def uncorrect(self, request: web.Request) -> web.Response:
        body = await request.json()
        entry = {k: body.get(k) for k in ("heard", "meant")}
        await self.save_corrections(lambda old: [e for e in old if e != entry])
        return await self.state(request)

    async def save_corrections(self, change) -> None:
        async with self.saving:
            entries = change(self.corrections.entries)
            await self.save(corrections=entries)
            self.corrections.replace(entries)
