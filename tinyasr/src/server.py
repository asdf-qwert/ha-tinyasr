"""Wyoming speech-to-text server for TinyASR (CPU)."""
import argparse
import asyncio
import json
import logging
import os
import time
from functools import partial
from pathlib import Path

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioChunkConverter, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import Event
from wyoming.info import AsrModel, AsrProgram, Attribution, Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

from corrections import Corrections
from packs import LANGUAGES
from page import Page, Recordings
from recognizer import RATE, Recognizer, resolve

log = logging.getLogger("tinyasr")
VERSION = "0.7.0"
MAX_BYTES = 5 * 60 * RATE * 2  # ignore anything after 5 minutes
ATTRIBUTION = Attribution(name="TelegramMessenger/TinyASR (GPL-3.0)", url="https://huggingface.co/TelegramMessenger/TinyASR")
LOG_TEXT = os.environ.get("LOG_TEXT") == "true"
INFO = Info(asr=[AsrProgram(
    name="TinyASR Context", description="TinyASR with optional hints", attribution=ATTRIBUTION, installed=True, version=VERSION,
    models=[AsrModel(name="tinyasr", description="TinyASR INT4", attribution=ATTRIBUTION, installed=True,
                     version=VERSION, languages=sorted(LANGUAGES))])])


def default_language(tags: list[str]) -> str:
    """Prefer a sole valid preload for clients that omit the language."""
    if len(tags) == 1 and resolve(tags[0]) is not None:
        return tags[0]
    return "ar"  # preserve legacy behaviour when the choice is ambiguous


class Handler(AsyncEventHandler):
    def __init__(self, recognizer: Recognizer, *args, fallback: str = "ar",
                 corrections: Corrections | None = None, recordings: Recordings | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.recognizer = recognizer
        self.fallback = fallback
        self.corrections = corrections or Corrections([])
        self.recordings = recordings or Recordings()
        self.lang = fallback
        self.audio = bytearray()
        self.converter = AudioChunkConverter(rate=RATE, width=2, channels=1)

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(INFO.event())
        elif Transcribe.is_type(event.type):
            self.lang = Transcribe.from_event(event).language or self.fallback
            if target := resolve(self.lang):  # get the model ready while the user is still speaking
                asyncio.get_running_loop().run_in_executor(None, prepare, self.recognizer, target[0])
        elif AudioStart.is_type(event.type):
            self.audio.clear()
            self.converter = AudioChunkConverter(rate=RATE, width=2, channels=1)
        elif AudioChunk.is_type(event.type):
            if len(self.audio) < MAX_BYTES:
                self.audio += self.converter.convert(AudioChunk.from_event(event)).audio
        elif AudioStop.is_type(event.type):
            await self.write_event(await self.recognize())
            return False
        return True

    async def recognize(self) -> Event:
        target = resolve(self.lang)
        if target is None:
            log.error("language %r is not supported", self.lang)
            return Error(text=f"Language {self.lang} is not supported", code="unsupported-language").event()
        start = time.perf_counter()
        try:
            heard = await asyncio.get_running_loop().run_in_executor(
                None, self.recognizer.transcribe, bytes(self.audio), *target)
        except Exception as err:
            log.exception("recognition failed")
            return Error(text=f"Recognition failed: {type(err).__name__}", code="recognition-failed").event()
        text = self.corrections.apply(heard, target[1])
        log.info("%s: %.2f s for %.1f s of audio, %d characters%s", self.lang, time.perf_counter() - start,
                 len(self.audio) / 2 / RATE, len(text), f" {heard!r}" if LOG_TEXT else "")
        if text != heard:
            log.info("corrected%s", f" to {text!r}" if LOG_TEXT else "")
        self.recordings.add(bytes(self.audio), heard, self.lang, *target)
        return Transcript(text=text, language=self.lang).event()


def prepare(recognizer: Recognizer, pack: str) -> None:
    try:
        recognizer.model(pack)
    except Exception as err:  # e.g. no internet: tried again when the language is used
        log.error("could not prepare %s: %r", pack, err)


def preload(recognizer: Recognizer, tags: list[str]) -> None:
    for tag in tags:
        if target := resolve(tag):
            prepare(recognizer, target[0])
        else:
            log.error("preload: language %r is not supported", tag)
    log.info("preload finished: %s", ", ".join(tags) or "nothing to preload")


def make_recognizer(path: Path = Path("/data/options.json")) -> Recognizer:
    # Read UTF-8 lists directly. Never print hints or pass them on a command line.
    options = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    threads = int(os.environ.get("THREADS", "3"))
    beam = int(os.environ.get("BEAM", "4"))
    try:
        phrases = options.get("context_phrases") if options.get("manual_context", True) else []
        recognizer = Recognizer(threads, beam, phrases, float(options.get("context_score", 1.3)),
                                int(options.get("context_limit", 64)))
    except (ValueError, TypeError):
        log.warning("Invalid context options. Continuing without hints. Check the phrase and score limits.")
        return Recognizer(threads, beam, score=0)
    if (recognizer.context or options.get("auto_context", True)) and recognizer.score > 0:
        if beam > 1:
            log.info("Context hints enabled (score %g, beam %d)", recognizer.score, beam)
        else:
            log.warning("Context hints require beam >= 2. Continuing without hints.")
    return recognizer


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uri", default="tcp://0.0.0.0:10320")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    recognizer = make_recognizer()
    log.info("%d language tags, listening on %s", len(LANGUAGES), args.uri)
    tags = [t for t in os.environ.get("PRELOAD", "").split() if t != "null"]  # "null": empty list
    asyncio.get_running_loop().run_in_executor(None, preload, recognizer, tags)
    path = Path("/data/options.json")
    options = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    corrections = Corrections(options.get("corrections") or [])
    recordings = Recordings(options.get("keep_recordings") is True)
    task = None
    if path.is_file() and options.get("auto_context", True):
        from ha_context import refresh
        task = asyncio.create_task(refresh(recognizer, options))
    try:
        try:
            await Page(recognizer, corrections, recordings).start()
        except OSError:
            log.exception("The accuracy page is not available")
        await AsyncServer.from_uri(args.uri).run(partial(
            Handler, recognizer, fallback=default_language(tags), corrections=corrections, recordings=recordings))
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
