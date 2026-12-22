"""Known formats. Only the text is sent to the model; everything else is kept byte for byte."""

import json
import re
from collections import Counter

NAMES = ("lines", "srt", "lrc", "json-kv")
# Control codes, placeholders, and tags that must survive unchanged.
CODES = re.compile(
    r"\\[A-Za-z]+(?:\[[^\]\n]*\]|<[^>\n]*>)?|\\[^A-Za-z\s]|%\d*\$?[sdif]|%\d+"
    r"|\{[^{}\n]*\}|</?[A-Za-z][^<>\n]*>|<\d+:\d+[.:]\d+>|⟦\d+⟧"
)
PLACEHOLDER = re.compile(r"⟦(\d+)⟧")
TIMESTAMP = r"\d+:\d{2}:\d{2}[,.]\d{1,3}"
CUE = re.compile(rf"(?m)^{TIMESTAMP}[ \t]*-->[ \t]*{TIMESTAMP}[^\n]*\n")
LRC_LINE = re.compile(r"(\ufeff?(?:\[\d+:\d{2}(?:[.:]\d{1,3})?\])+)(.*)", re.DOTALL)
JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')


class FormatError(Exception):
    pass


def mask(text):
    """Swap backslash codes for markers: the model cannot reliably write them inside JSON.

    Other codes stay visible, because the model needs them to place words around them.
    """
    codes = []

    def swap(match):
        # A marker already in the text is swapped too, so that it cannot collide.
        if "\\" not in match[0] and not match[0].startswith("⟦"):
            return match[0]
        codes.append(match[0])
        return f"⟦{len(codes) - 1}⟧"

    return CODES.sub(swap, text), codes


def unmask(text, codes):
    return PLACEHOLDER.sub(lambda m: codes[int(m[1])] if int(m[1]) < len(codes) else m[0], text)


class Document:
    """pieces join back into the file; slots are the indexes of the translatable pieces."""

    def __init__(self, preset, text):
        self.preset, self.pieces, self.slots = preset, [], []
        self.newline = "\r\n" if "\r\n" in text else "\n"
        {"lines": self._lines, "srt": self._srt, "lrc": self._lrc, "json-kv": self._json}[preset](text)
        assert "".join(self.pieces) == text

    def _add(self, segment):
        """Keep surrounding blank space and a BOM outside the translatable part."""
        lead, core, tail = re.fullmatch(r"(\ufeff?\s*)(.*?)(\s*)", segment, re.DOTALL).groups()
        self.pieces.append(lead)
        if core:
            self.slots.append(len(self.pieces))
        self.pieces += [core, tail]

    def _lines(self, text):
        for line in text.splitlines(keepends=True):
            self._add(line)

    def _lrc(self, text):
        for line in text.splitlines(keepends=True):
            match = LRC_LINE.fullmatch(line)
            if match:
                self.pieces.append(match[1])
                self._add(match[2])
            else:
                self.pieces.append(line)

    def _srt(self, text):
        end = 0
        for cue in CUE.finditer(text):
            body = re.compile(r"(?:[ \t]*\S[^\n]*(?:\n|\Z))*").match(text, cue.end())
            if "-->" in body[0]:
                raise FormatError("not valid SRT: cues must be separated by a blank line")
            self.pieces.append(text[end : cue.end()])
            self._add(body[0])
            end = body.end()
        if not end:
            raise FormatError("not valid SRT: no timestamps found")
        self.pieces.append(text[end:])

    def _json(self, text):
        try:
            data = json.loads(text.lstrip("\ufeff"))
        except ValueError as error:
            raise FormatError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict) or any(isinstance(v, (dict, list)) for v in data.values()):
            raise FormatError("json-kv needs one flat object of keys and values")
        end = 0
        for match in JSON_STRING.finditer(text):
            if text[match.end() :].lstrip().startswith(":"):
                continue  # a key
            self.pieces.append(text[end : match.start()])
            if json.loads(match[0]).strip():
                self.slots.append(len(self.pieces))
            self.pieces.append(match[0])
            end = match.end()
        self.pieces.append(text[end:])

    def units(self):
        texts = [self.pieces[i] for i in self.slots]
        if self.preset == "json-kv":
            return [json.loads(text) for text in texts]
        return [text.replace("\r\n", "\n") for text in texts]

    def problem(self, source, new):
        """Say why a translation cannot be used, or return None."""
        if not new.strip():
            return "empty"
        if Counter(CODES.findall(source)) != Counter(CODES.findall(new)):
            return "control codes changed"
        if self.preset in ("lines", "lrc") and "\n" in new.strip():
            return "line break added"
        if self.preset == "json-kv" and source.count("\n") != new.count("\n"):
            return "line breaks changed"
        if self.preset == "srt" and ("-->" in new or re.search(r"\n\s*\n", new.strip())):
            return "cue structure changed"
        return None

    def rebuild(self, translations):
        """translations maps a unit number to new text; other units stay as they are."""
        pieces = list(self.pieces)
        for number, new in translations.items():
            if self.preset == "json-kv":
                new = json.dumps(new, ensure_ascii=False)
            else:
                new = new.strip().replace("\n", self.newline)
            pieces[self.slots[number]] = new
        return "".join(pieces)
