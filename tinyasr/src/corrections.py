"""User-defined replacements for phrases the recognizer keeps getting wrong."""
import json
import logging
import unicodedata

log = logging.getLogger("tinyasr")
# Written without spaces between words, so a phrase may start or end anywhere.
UNSPACED = {"zh", "yue", "ja", "th", "lo", "km", "my"}


def _words(text: str) -> list[tuple[str, int, int]]:
    """(comparable form, start, end) of each word. Marks belong to their word: Indic vowels, Arabic diacritics."""
    words, start = [], None
    for i, char in enumerate(text + " "):
        inside = unicodedata.category(char)[0] in "LMN" or unicodedata.category(char) == "Cf"
        if inside and start is None:
            start = i
        elif not inside and start is not None:
            words.append((_key(text[start:i]), start, i))
            start = None
    return [w for w in words if w[0]]


def _key(text: str) -> str:
    """Ignores case and invisible characters such as direction marks."""
    return unicodedata.normalize("NFC", "".join(c for c in text.casefold() if unicodedata.category(c) != "Cf"))


def split(text: str, lang: str) -> list[tuple[str, int, int]]:
    """Words, or single characters in languages written without spaces. text: NFC."""
    if lang.split("-")[0] in UNSPACED:
        return [(_key(c), i, i + 1) for i, c in enumerate(text) if unicodedata.category(c)[0] in "LMN"]
    return _words(text)


class Corrections:
    def __init__(self, entries: list[dict]) -> None:
        self.replace(entries)

    def replace(self, entries: list[dict]) -> None:
        self.entries = entries
        self.rules = []  # ([word, ...], replacement), longest first
        for entry in entries:
            heard, meant = (unicodedata.normalize("NFC", str(entry.get(k) or "")).strip() for k in ("heard", "meant"))
            words = [w[0] for w in _words(heard)]
            if words and meant:
                self.rules.append((words, meant))
            else:
                log.error("Correction ignored, both heard and meant are required")
        self.rules.sort(key=lambda rule: (len(rule[0]), sum(map(len, rule[0]))), reverse=True)

    @classmethod
    def from_json(cls, text: str) -> "Corrections":
        return cls(json.loads(text or "[]") or [])

    def apply(self, text: str, lang: str) -> str:
        """One pass: the longest match wins and replaced text is not corrected again."""
        if not self.rules:
            return text
        original, text = text, unicodedata.normalize("NFC", text)
        words, rules = split(text, lang), self.rules
        if lang.split("-")[0] in UNSPACED:
            rules = [([c for word in heard for c in word], meant) for heard, meant in self.rules]
            rules.sort(key=lambda rule: len(rule[0]), reverse=True)
        keys = [w[0] for w in words]
        out, done, i = [], 0, 0
        while i < len(words):
            for heard, meant in rules:
                if keys[i:i + len(heard)] == heard:
                    start, end = words[i][1], words[i + len(heard) - 1][2]
                    if text[start].isupper():
                        meant = meant[0].upper() + meant[1:]
                    out += [text[done:start], meant]
                    done = end
                    i += len(heard)
                    break
            else:
                i += 1
        return "".join(out) + text[done:] if out else original
