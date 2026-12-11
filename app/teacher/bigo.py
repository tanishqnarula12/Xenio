"""Comparing big-O complexities: is the learner's accepted code as fast as the problem expects?

Every variable stands for "the input size" (n, m, k, V, E, ...), so O(n·m) ranks with O(n²) and O(V + E) with O(n). A
complexity becomes (growth, degree, log power): growth 0 polynomial, 1 exponential (2^n), 2 factorial; degree the highest power
of a product term (√n = 0.5); log power the logs in that term. ``None`` when it cannot be read: then nothing is claimed.
"""

from __future__ import annotations

import re

_SUP = str.maketrans({"²": "^2", "³": "^3", "⁴": "^4", "·": "*", "×": "*", "√": "sqrt"})


def _term(t: str) -> tuple[int, float, int] | None:
    """One product term, e.g. "n^2logn", "2^n", "sqrt(n)", "k*n"."""
    t = t.strip()
    if not t:
        return None
    t = re.sub(r"[a-z_]\w*\.(?:length|size\(\)|size)|len\([a-z_]\w*\)", "n", t)  # nums.length, len(s): the input size
    if re.fullmatch(r"[\d.]+", t):
        return (0, 0.0, 0)
    if re.search(r"!|factorial", t):
        return (2, 0.0, 0)
    if re.search(r"\d+\^\(?[a-z]", t) or re.search(r"\d+\*\*[a-z]", t):
        return (1, 0.0, 0)
    degree, logs = 0.0, 0
    for pat, kind in ((r"log\^?(\d*)\(?([a-z])?\)?", "log"), (r"sqrt\(?([a-z])\)?", "sqrt"), (r"([a-z])(?:\^\(?(\d+(?:\.\d+)?)\)?|\*\*(\d+))?", "var")):
        for m in re.finditer(pat, t):
            if kind == "log":
                logs += int(m.group(1) or 1)
            elif kind == "sqrt":
                degree += 0.5
            else:
                degree += float(m.group(2) or m.group(3) or 1)
        t = re.sub(pat, " ", t)
    if re.sub(r"[\s*()\d.]", "", t):
        return None  # something left that is not a size, a power or a constant: not claimed
    return (0, degree, logs)


def rank(text: str | None) -> tuple[int, float, int] | None:
    """O(n log n) → (0, 1.0, 1). None when unclear."""
    if not text:
        return None
    s = str(text).translate(_SUP).lower().replace(" ", "")
    m = re.fullmatch(r"o\((.+)\)", s)
    if not m:
        return None
    body = m.group(1)
    # split on top-level + (and "max(a,b)" as a sum)
    body = re.sub(r"max\((.+?),(.+?)\)", r"\1+\2", body)
    parts, depth, cur = [], 0, ""
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "+" and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    terms = [_term(p) for p in parts]
    if not terms or any(t is None for t in terms):
        return None
    return max(terms)  # the fastest-growing term decides


def compare(mine: str | None, expected: str | None) -> str:
    """'same', 'slower' (mine grows faster), 'faster', or 'unknown'."""
    a, b = rank(mine), rank(expected)
    if a is None or b is None:
        return "unknown"
    if a > b and _letters(mine) - _letters(expected) - {"n"}:
        return "unknown"  # O(n·k) against O(n): k may be a small constant (26 letters): not claimed
    return "same" if a == b else "slower" if a > b else "faster"


def _letters(text: str | None) -> set[str]:
    s = re.sub(r"[a-z_]\w*\.(?:length|size\(\)|size)|len\([a-z_]\w*\)|log|sqrt|max", " ", str(text or "").translate(_SUP).lower())
    return set(re.findall(r"(?<![a-z])[a-z](?![a-z])", s.replace("o(", " (", 1)))
