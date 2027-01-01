"""Registry, refresh, and phrase-priority checks with synthetic data."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tinyasr" / "src"))
from ha_context import Reader, inventory, refresh
from vocabulary import clean, ranked, sentence_hints

AREAS = [{"name": "Office", "aliases": ["Desk", "DESK", "Study", None]}]
DATA = {
    "areas": AREAS,
    "floors": [{"name": "Ground", "aliases": ["Downstairs"]}],
    "entities": [
        {"domain": "light", "exposed": True, "name": "Floor lamp", "aliases": [None, "Reading"]},
        {"domain": "switch", "exposed": False, "name": "Optional"},
        {"domain": "sensor", "exposed": True, "category": "diagnostic", "name": "Internal"},
        {"domain": "button", "exposed": True, "name": "Reset"},
        {"domain": "light", "exposed": True, "hidden": True, "name": "Hidden"},
        {"domain": "cover", "exposed": True, "disabled": True, "name": "Disabled"},
    ],
}


class VocabularyTests(unittest.TestCase):
    def test_sentences(self):
        examples = ["(zapni|spusť) [režim] koupání", "(zapni|spusť|aktivuj) kino",
                    "otevři (lamely|lamili) {misto}", "set the lights to {0..100:level}",
                    "(start|run) [a (movie|film)] night", "Écoute la radio", "éCOUTE la radio"]
        hints = sentence_hints(examples, 64)
        self.assertIn("zapni režim koupání", hints)
        self.assertIn("spusť koupání", hints)
        self.assertIn("otevři lamely", hints)
        self.assertIn("start a movie night", hints)
        self.assertNotIn("otevři lamili", hints)
        self.assertNotIn("run night", hints)
        self.assertEqual(len([s for s in hints if s.casefold() == "écoute la radio"]), 1)
        self.assertEqual(hints, sentence_hints(examples[::-1], 64))
        self.assertFalse(any("{" in s or "[" in s or "|" in s for s in hints))

    def test_sentence_limits_and_opt_in(self):
        bad = ["{name}", "(unclosed", "a;b", "x" * 1025, "a {{ command }}",
               "hello\nworld", "((((((" + "(one|two)" + "))))))", None, 42]
        self.assertEqual(sentence_hints(bad, 16), [])
        data = {"sentences": ["play music " + chr(0x410+i) for i in range(24)]}
        self.assertFalse(ranked(data, {}))
        self.assertEqual(len(ranked(data, {"sentence_hints": True, "context_limit": "32"})), 8)

    def test_optional_sentence_api(self):
        opts = dict(entity_aliases=False, entity_names=False, sentence_hints=True)
        def request(kind):
            if kind == "conversation/sentences/list":
                return {"trigger_sentences": ["movie night"]}
            return AREAS if kind == "config/area_registry/list" else []
        client = Mock(request=request)
        self.assertIn("movie night", ranked(inventory(client, opts), opts))
        client = Mock()
        client.request.side_effect = [AREAS, [], RuntimeError("private")]
        with self.assertLogs("tinyasr", "WARNING") as logs:
            names = ranked(inventory(client, opts), opts)
        self.assertIn("Office", names)
        self.assertNotIn("private", str(logs.output))

    def test_scopes_and_deduplication(self):
        names = [name.casefold() for name in ranked(DATA, {})]
        self.assertCountEqual(names, ["office", "desk", "study", "ground", "downstairs",
                                     "floor lamp", "reading"])
        self.assertIn("Optional", ranked(DATA, {"exposed_only": False}))
        self.assertIn("rozsviť světlo", ranked(DATA, {}, "cs"))
        self.assertNotIn("rozsviť světlo", names)
        for prefix, example in (("area_names", "Office"), ("area_aliases", "Study"),
                                ("floor_names", "Ground"), ("floor_aliases", "Downstairs"),
                                ("entity_names", "Floor lamp"), ("entity_aliases", "Reading")):
            self.assertNotIn(example, ranked(DATA, {prefix: False}))

    def test_stability_and_bound(self):
        rows = [{"name": str(chr(0x410 + i // 32)) + chr(0x410 + i % 32)} for i in range(900)]
        self.assertEqual(len(ranked({"areas": rows}, {})), 768)
        self.assertEqual(ranked({"areas": rows}, {}), ranked({"areas": rows[::-1]}, {}))
        for bad in (None, "switch_abc", "Kitchen/zone1", "abc123", "Text\0x", "192.168.1.1"):
            self.assertFalse(clean(bad))

    def test_registry_scope(self):
        requests = []
        def request(kind, **kwargs):
            requests.append((kind, kwargs))
            return {"config/area_registry/list": [], "config/floor_registry/list": [],
                    "homeassistant/expose_entity/list": {"exposed_entities": {
                        "light.one": {"conversation": True}, "switch.two": {"conversation": False},
                        "light.three": {"other": True}, "button.reset": {"conversation": True}}},
                    "config/entity_registry/get_entries": {"light.one": {"aliases": [None, "Lamp"]}}}[kind]
        client = Mock(request=request)
        client.names.return_value = ["Wall"]
        self.assertEqual(set(ranked(inventory(client, {}), {})), {"Lamp", "Wall"})
        self.assertEqual(requests[-1][1]["entity_ids"], ["light.one"])
        client.names.assert_called_once_with(["light.one"])

    def test_subscription(self):
        socket = Mock()
        socket.recv.side_effect = [json.dumps(msg) for msg in (
            {"type": "auth_required"}, {"type": "auth_ok"},
            {"id": 1, "type": "result", "success": True},
            {"id": 1, "type": "event", "event": {"result": ["Test"]}},
            {"id": 2, "type": "result", "success": True})]
        self.assertEqual(Reader(socket, "test").names(["light.test"]), ["Test"])
        self.assertEqual(json.loads(socket.send.call_args.args[0])["subscription"], 1)


class RefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_updates_and_fallback(self):
        r = SimpleNamespace(automatic={}, limit=64)
        snapshots = []
        async def tick(_):
            snapshots.append(r.automatic)
            if len(snapshots) == 4:
                raise asyncio.CancelledError
        with patch("ha_context.asyncio.sleep", tick), patch("ha_context.read_names",
                side_effect=[DATA, {"entities": []}, RuntimeError("private"), DATA]), \
                self.assertLogs("tinyasr", "INFO") as logs, self.assertRaises(asyncio.CancelledError):
            await refresh(r, {})
        self.assertIn(b"Office", snapshots[0][""])
        self.assertFalse(snapshots[1][""])
        self.assertFalse(snapshots[2])
        self.assertEqual(snapshots[0], snapshots[3])
        self.assertNotIn("private", str(logs.output))
