"""ctypes wrapper around libtinyasr.so (C API: include/tinyasr.h in github.com/dkaraush/tinyasr)."""
import ctypes as C
import gzip
import hashlib
import json
import logging
import os
import threading
import time
import urllib.request

import numpy as np

from packs import BASE_URL, LANGUAGES, PACKS
from vocabulary import LIMITS

HERE = os.path.dirname(os.path.abspath(__file__))
VAD = os.path.join(HERE, "silero_vad.onnx")
MODELS = os.environ.get("MODELS_DIR", "/data/models")
log = logging.getLogger("tinyasr")
RATE = 16000

_ptr, _str, _size, _floats = C.c_void_p, C.c_char_p, C.c_size_t, C.POINTER(C.c_float)
_lib = C.CDLL(os.path.join(HERE, "libtinyasr.so"))
for _name, _result, _args in (
    ("tinyasr_load_file", _ptr, [_str, _str, _str, _size]),
    ("tinyasr_set_threads", None, [_ptr, C.c_uint32]),
    ("tinyasr_file_new", _ptr, [_ptr, _str, C.c_uint32, _str, _size]),
    ("tinyasr_file_set_context", None, [_ptr, _str, _str, _str, C.c_float]),
    ("tinyasr_file_ha_context", _size, [_ptr, _str, _str, C.c_float, C.c_uint32]),
    ("tinyasr_file_push", None, [_ptr, _floats, _size]),
    ("tinyasr_file_finish", None, [_ptr]),
    ("tinyasr_file_next", _str, [_ptr]),
    ("tinyasr_file_free", None, [_ptr]),
):
    _func = getattr(_lib, _name)
    _func.restype, _func.argtypes = _result, _args


def resolve(tag: str) -> tuple[str, str] | None:
    """(pack, code) for a language tag; an unknown region falls back to the plain language."""
    known = {k.lower(): v for k, v in LANGUAGES.items()}
    tag = tag.replace("_", "-").lower()
    while tag:
        if tag in known:
            return known[tag]
        tag = tag.rpartition("-")[0]
    return None


def fetch(pack: str) -> str:
    """Path of the pack, downloading and checking it first if needed."""
    path = os.path.join(MODELS, pack)
    if os.path.exists(path):
        return path
    os.makedirs(MODELS, exist_ok=True)
    start = time.perf_counter()
    with urllib.request.urlopen(BASE_URL + pack + ".gz", timeout=30) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != PACKS[pack]:
        raise RuntimeError(f"{pack}: checksum mismatch")
    with open(path + ".part", "wb") as f:
        f.write(gzip.decompress(data))
    os.replace(path + ".part", path)  # a half-written file never gets the final name
    log.info("downloaded %s in %.1f s", pack, time.perf_counter() - start)
    return path


def context_title(phrases: list[str]) -> bytes:
    """Keep adjacent entries separate when the engine extracts word pairs."""
    if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
        raise ValueError("context_phrases must be a list of strings")
    words = [" ".join(p.split()).rstrip(".!?…").strip() for p in phrases]
    unique = list(dict.fromkeys(p for p in words if p))
    title = "".join(p + ". " for p in unique).rstrip().encode("utf-8")
    if len(unique) > 32 or len(title) > 2048 or b"\0" in title:
        raise ValueError("Use up to 32 short context phrases (2048 bytes total, no NUL)")
    return title


class Recognizer:
    def __init__(self, threads: int, beam: int, phrases: list[str] | None = None,
                 score: float = 1.3, limit: int = 64) -> None:
        self.threads, self.beam = threads, beam
        if not 0 <= score <= 3:
            raise ValueError("context_score must be between 0 and 3")
        self.context = context_title(phrases if phrases is not None else [])
        self.score = score
        if limit not in LIMITS:
            raise ValueError("Invalid context limit")
        self.limit = limit
        self.automatic: dict[str | tuple[str, int], bytes] = {}
        self.last_usage = None
        self.lock = threading.Lock()  # one recognition at a time: the CPU is shared with Home Assistant
        self.models = {}
        self.loading = {pack: threading.Lock() for pack in PACKS}

    def model(self, pack: str):
        """The loaded pack. Loads it on first use; other packs stay usable meanwhile."""
        with self.loading[pack]:
            if pack not in self.models:
                path = fetch(pack)
                start = time.perf_counter()
                err = C.create_string_buffer(512)
                model = _lib.tinyasr_load_file(path.encode(), VAD.encode(), err, len(err))
                if not model:
                    os.remove(path)  # damaged on disk: download it again next time
                    raise RuntimeError(f"{pack}: {err.value.decode()}")
                _lib.tinyasr_set_threads(model, self.threads)
                self.models[pack] = model
                log.info("loaded %s in %.2f s", pack, time.perf_counter() - start)
            return self.models[pack]

    def transcribe(self, pcm: bytes, pack: str, code: str, beam: int | None = None,
                   score: float | None = None, limit: int | None = None) -> str:
        """16 kHz mono PCM. Test overrides never change the live settings."""
        beam = self.beam if beam is None else beam
        score = self.score if score is None else score
        limit = self.limit if limit is None else limit
        audio = np.frombuffer(pcm[:len(pcm) // 2 * 2], "<i2").astype(np.float32) / 32768
        if not len(audio):
            return ""
        model = self.model(pack)
        words = []
        with self.lock:
            err = C.create_string_buffer(512)
            job = _lib.tinyasr_file_new(model, code.encode(), beam, err, len(err))
            if not job:
                raise RuntimeError(err.value.decode())
            try:
                # The C API interprets zero as the default bonus. Skip it to disable.
                if score > 0 and beam > 1:
                    snapshot = self.automatic
                    key = "cs" if code == "cs" else ""
                    names = snapshot.get((key, limit), snapshot.get(key, b""))
                    if names:
                        used = _lib.tinyasr_file_ha_context(job, self.context, names, score, limit)
                        if self.last_usage != (code, used, limit):
                            log.info("Context graph for %s uses %d/%d phrases", code, used, limit)
                            self.last_usage = (code, used, limit)
                    elif self.context:
                        _lib.tinyasr_file_set_context(job, self.context, None, None, score)
                for i in range(0, len(audio), 10 * RATE):
                    part = audio[i:i + 10 * RATE]
                    _lib.tinyasr_file_push(job, part.ctypes.data_as(_floats), len(part))
                    self._drain(job, words)
                _lib.tinyasr_file_finish(job)
                self._drain(job, words)
            finally:
                _lib.tinyasr_file_free(job)
        text = ""
        for word in words:
            text += word["text"] if word.get("join") or not text else " " + word["text"]
        return " ".join(text.split())

    @staticmethod
    def _drain(job, words: list) -> None:
        while (piece := _lib.tinyasr_file_next(job)) is not None:
            words.extend(json.loads(piece))
