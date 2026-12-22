"""Cut text that is too large for one request, without losing a character."""

import re

# Best boundary first: headings, blank lines, lines, sentences.
BOUNDARIES = (r"(?m)^(?=#{1,6} )", r"\n(?:[ \t\r]*\n)+", r"\n", r"[.!?][ \t]+|[。！？]")


def estimate_tokens(text):
    # About one token per Japanese character, and fewer than one per three English characters.
    return len(text.encode()) // 3


def pack(items, limit, size, count=float("inf")):
    """Group neighbouring items so that each group stays within the limits where possible."""
    groups, used = [], 0
    for item in items:
        length = size(item)
        if not groups or used + length > limit or len(groups[-1]) >= count:
            groups.append([])
            used = 0
        groups[-1].append(item)
        used += length
    return groups


def split(text, limit, level=0):
    """Return pieces of at most limit estimated tokens. Joined, they are the text."""
    if estimate_tokens(text) <= limit:
        return [text]
    if level == len(BOUNDARIES):
        step = max(1, limit * 3 // 4)  # a character is at most 4 bytes
        return [text[start : start + step] for start in range(0, len(text), step)]
    ends = [match.end() for match in re.finditer(BOUNDARIES[level], text)]
    points = [0, *(end for end in ends if 0 < end < len(text)), len(text)]
    pieces = []
    for start, end in zip(points, points[1:]):
        pieces += split(text[start:end], limit, level + 1)
    groups = pack(pieces, limit * 3, lambda piece: len(piece.encode()))
    return ["".join(group) for group in groups]
