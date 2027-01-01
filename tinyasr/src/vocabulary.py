"""Build a bounded, deterministic list from names only. No HA commands are created."""
import re
import unicodedata
from itertools import zip_longest

DOMAINS = {"light", "switch", "cover", "climate", "media_player", "fan", "scene",
           "weather", "sensor", "binary_sensor", "humidifier", "water_heater",
           "air_quality", "vacuum", "remote", "valve", "lawn_mower", "todo"}
LIMITS = (32, 64, 128, 256)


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
    return output[:768]
