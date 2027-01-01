"""Build a bounded vocabulary. No HA commands are created."""
import re
import unicodedata
from collections import Counter
from itertools import zip_longest

DOMAINS = {"light", "switch", "cover", "climate", "media_player", "fan", "scene",
           "weather", "sensor", "binary_sensor", "humidifier", "water_heater",
           "air_quality", "vacuum", "remote", "valve", "lawn_mower", "todo"}
LIMITS = (32, 64, 128, 256)
GROUP = re.compile(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]")


def clean(value):
    if not isinstance(value, str):
        return ""
    text = " ".join(unicodedata.normalize("NFC", value).split())
    if (not 2 <= len(text) <= 64 or len(text.split()) > 6 or len(text.encode()) > 192
            or re.search(r"[_/\\@:=+#()\[\]{}<>]|\d{3}|[^\s]*[a-zA-Z]\d+[a-zA-Z\d]", text)
            or any(unicodedata.category(c).startswith("C") for c in text)
            or sum(c.isalpha() for c in text) < 2):
        return ""
    return text


def eligible(row, opts):
    return (row.get("domain") in DOMAINS and not row.get("category") and not row.get("hidden")
            and not row.get("disabled") and (row.get("exposed") or not opts.get("exposed_only", True)))


def sentence_hints(sentences, budget):
    """Sample short literals without expanding HA grammars or filling slots."""
    candidates = {}
    templates = {s for s in sentences[:2048] if isinstance(s, str) and len(s) <= 1024
                 and not any(c in s for c in (";", "\\", "{{", "{%", "\n", "\r"))}
    # Also sample a second leading word when multiple distinct groups use it.
    # Avoid promoting every spelling in a list of aliases.
    alternatives = {}
    for template in templates:
        group = GROUP.match(template)
        if not group or not group[1]:
            continue
        words = group[1].split("|")
        if len(words) >= 2 and words[0].isalpha() and words[1].isalpha():
            alternatives.setdefault(words[1], {}).setdefault(group[1], []).append(
                words[1] + template[group.end():])
    for groups in alternatives.values():
        if len(groups) > 1:
            for variants in groups.values():
                templates.update(variants)
    for template in templates:
        # Keep the first spelling in each alternative. Later alternatives can
        # be workarounds for recognition errors. Try optional words both ways.
        for optional in (False, True):
            text = template
            for _ in range(6):
                text, count = GROUP.subn(
                    lambda m: (m[1] if m[1] is not None else m[2] if optional else "")
                    .partition("|")[0], text)
                if not count:
                    break
            if any(c in text for c in "()[]|"):
                continue
            prefix, slot, _ = text.partition("{")
            phrase = clean(prefix.strip(" .?!,"))
            if not phrase or (slot and len(phrase.split()) < 2):
                continue
            key = phrase.casefold()
            candidate = (bool(slot), phrase)
            if key not in candidates or candidate < candidates[key]:
                candidates[key] = candidate
    # Prefer complete commands with shared words over isolated variants.
    counts = Counter(word for key in candidates for word in set(key.split()))
    def priority(key):
        words = key.split()
        return (candidates[key][0], min(counts[w] for w in words) == 1, len(words), key)

    return [candidates[k][1] for k in sorted(candidates, key=priority)[:budget]]


def ranked(inventory, opts, language=""):
    """Reserve variety before accepting long lists of inflections from a single room."""
    pools = []
    actions = set()
    for group, prefix in (("areas", "area"), ("floors", "floor"), ("entities", "entity")):
        for row in inventory.get(group, []):
            if group == "entities" and not eligible(row, opts):
                continue
            name = clean(row.get("name")) if opts.get(prefix + "_names", True) else ""
            aliases = (row.get("aliases") or []) if opts.get(prefix + "_aliases", True) else []
            choices = {clean(value) for value in aliases} | {name}
            choices.discard("")
            if not choices:
                continue
            if language == "cs":
                domain = row.get("domain")
                if domain == "light":
                    actions.update(("rozsviť světlo", "zhasni světlo"))
                if domain == "cover":
                    actions.update(("otevři žaluzie", "zavři žaluzie"))
                if domain in ("media_player", "switch"):
                    for value in choices:
                        if len(value.split()) == 1 and len(value) >= 4:
                            actions.update(("zapni " + value, "vypni " + value))

            def priority(value):
                nickname = value != name and value[0].isupper() and len(value.split()) == 1
                return (not nickname, len(value.split()), value != name, len(value), value.casefold(), value)

            order = sorted(choices, key=priority)
            # Round-robin within each tier. Prefer short proper aliases and distinctive devices.
            if row.get("domain") == "media_player" or not priority(order[0])[0]:
                tier = 0
            elif group != "entities":
                tier = 1
            elif row.get("domain") in ("sensor", "binary_sensor"):
                tier = 3
            else:
                tier = 2
            pools.append((tier, order))
    if actions:
        pools.extend((0, [a]) for a in sorted(actions))
    seen = set()
    output = []
    for tier in range(4):
        rows = sorted(values for t, values in pools if t == tier)
        for i, batch in enumerate(zip_longest(*rows)):
            if i >= (4 if tier == 0 else 1):
                break
            for value in batch:
                if value and value.casefold() not in seen:
                    seen.add(value.casefold())
                    output.append(value)
    # Backfill with remaining aliases, including longer inflections.
    for batch in zip_longest(*(values for _, values in sorted(pools))):
        for value in batch:
            if value and value.casefold() not in seen:
                seen.add(value.casefold())
                output.append(value)
    if opts.get("sentence_hints", False):
        budget = min(64, max(0, int(opts.get("context_limit", 64)) // 4))
        hints = sentence_hints(inventory.get("sentences", []), budget)
        used = {value.casefold() for value in hints}
        output = hints + [value for value in output if value.casefold() not in used]
    return output[:768]
