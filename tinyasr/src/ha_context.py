"""Read HA vocabulary through Supervisor. No audio or recognized text is sent."""
import asyncio
import json
import logging
import os
import time

from websockets.sync.client import connect, unix_connect

from vocabulary import DOMAINS, LIMITS, eligible, ranked

log = logging.getLogger("tinyasr")
URI = "ws://supervisor/core/websocket"
NAMES = "{{ hint_ids | map('state_attr', 'friendly_name') | list }}"


class Reader:
    def __init__(self, socket, token):
        self.socket = socket
        self.sequence = 0
        self.deadline = time.monotonic() + 45
        if self.receive()["type"] != "auth_required":
            raise RuntimeError("Unexpected handshake")
        socket.send(json.dumps({"type": "auth", "access_token": token}))
        if self.receive()["type"] != "auth_ok":
            raise PermissionError("Supervisor authentication failed")

    def receive(self):
        return json.loads(self.socket.recv(timeout=max(0, min(10, self.deadline - time.monotonic()))))

    def request(self, command, **args):
        self.sequence += 1
        self.socket.send(json.dumps(dict(id=self.sequence, type=command, **args)))
        while True:
            msg = self.receive()
            if msg.get("id") != self.sequence:
                continue
            if msg.get("type") == "result":
                if not msg.get("success"):
                    raise RuntimeError(command)
                if command != "render_template":
                    return msg.get("result")
            elif command == "render_template" and msg.get("type") == "event":
                values = msg["event"].get("result")
                if not isinstance(values, list) or len(values) != len(args["variables"]["hint_ids"]):
                    raise ValueError("Unexpected friendly names")
                return values

    def names(self, ids):
        # Never interpolate a registry name into template source. Only fetch the
        # friendly_name attribute of eligible IDs, without fetching all states.
        values = self.request("render_template", template=NAMES, variables={"hint_ids": ids})
        self.request("unsubscribe_events", subscription=self.sequence)
        return values


def inventory(reader, opts):
    result = {"entities": []}
    for group, prefix in (("areas", "area"), ("floors", "floor")):
        if opts.get(prefix + "_names", True) or opts.get(prefix + "_aliases", True):
            result[group] = reader.request(f"config/{prefix}_registry/list")
    if opts.get("sentence_hints", False):
        try:
            sentences = reader.request("conversation/sentences/list")["trigger_sentences"]
            if not isinstance(sentences, list):
                raise ValueError("Unexpected sentence list")
            result["sentences"] = sentences
        except (RuntimeError, ValueError, KeyError, TypeError, TimeoutError):
            log.warning("Sentence hints unavailable. Continuing with names and aliases.")
    if not (opts.get("entity_names", True) or opts.get("entity_aliases", True)):
        return result
    exposed = reader.request("homeassistant/expose_entity/list")["exposed_entities"]
    if opts.get("exposed_only", True):
        ids = [key for key, flags in exposed.items() if flags.get("conversation") is True]
    else:
        ids = [row["entity_id"] for row in reader.request("config/entity_registry/list")]
    ids = sorted(key for key in ids if key.partition(".")[0] in DOMAINS)
    for start in range(0, len(ids), 100):
        batch = ids[start:start + 100]
        entries = reader.request("config/entity_registry/get_entries", entity_ids=batch)
        selected = {}
        for key in batch:
            record = entries.get(key)
            if not record:
                continue
            row = dict(domain=key.partition(".")[0], aliases=record.get("aliases"),
                       hidden=record.get("hidden_by"), disabled=record.get("disabled_by"),
                       category=record.get("entity_category"),
                       exposed=exposed.get(key, {}).get("conversation") is True)
            if eligible(row, opts):
                selected[key] = row
        if selected and opts.get("entity_names", True):
            for row, name in zip(selected.values(), reader.names(list(selected))):
                row["name"] = name
        result["entities"].extend(selected.values())
    return result


def read_names(opts):
    socket_path = os.environ.get("SUPERVISOR_SOCKET")
    kwargs = dict(uri=URI, max_size=16 * 1024 * 1024, proxy=None, open_timeout=8, close_timeout=2)
    with (unix_connect(path=socket_path, **kwargs) if socket_path else connect(**kwargs)) as ws:
        return inventory(Reader(ws, os.environ["SUPERVISOR_TOKEN"]), opts)


def build_lists(data, opts):
    # Rebuild on the refresh thread. A comparison can switch limits without
    # a synchronous HA query or using the wrong sentence budget.
    lists = {}
    for code in ("", "cs"):
        for limit in (LIMITS if data.get("sentences") else (int(opts.get("context_limit", 64)),)):
            settings = dict(opts, context_limit=limit)
            lists[code, limit] = "\n".join(ranked(data, settings, code)).encode("utf-8")
        lists[code] = lists[code, int(opts.get("context_limit", 64))]
    return lists


async def refresh(recognizer, opts):
    """Refresh outside the audio loop. On failure keep manual hints only."""
    delay = 15
    while True:
        try:
            data = await asyncio.to_thread(read_names, opts)
            lists = await asyncio.to_thread(build_lists, data, opts)
            if lists != recognizer.automatic:
                recognizer.automatic = lists
                log.info("HA context refreshed (%d areas, %d floors, %d eligible entities, %d sentence templates, limit %d)",
                         len(data.get("areas", [])), len(data.get("floors", [])),
                         len(data["entities"]), len(data.get("sentences", [])), recognizer.limit)
            delay = 15
            await asyncio.sleep(120)
        except Exception as exc:
            recognizer.automatic = {}
            log.warning("HA context unavailable (%s). Using manual hints. Retry in %d s.",
                        type(exc).__name__, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)
