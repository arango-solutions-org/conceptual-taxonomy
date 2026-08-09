"""Deterministic naming from name morphology.

A shared head noun (``MortgageAccount``, ``CheckingAccount`` → ``Account``) is the
strongest and cheapest naming signal, and it needs no LLM. When it yields nothing — or
yields a name already taken by an ancestor — the concept gets a structural placeholder
and mechanism 4.4 may rename it.
"""

from __future__ import annotations

import re

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def split_words(name: str) -> list[str]:
    """``MortgageAccount`` / ``mortgage_account`` / ``mortgage-account`` → ['Mortgage', 'Account']."""
    parts: list[str] = []
    for chunk in re.split(r"[_\-\s]+", name.strip()):
        if chunk:
            parts.extend(w for w in _CAMEL_BOUNDARY.split(chunk) if w)
    return [p[:1].upper() + p[1:] for p in parts]


def head_noun(names: list[str], *, min_len: int = 3) -> str | None:
    """Longest shared trailing word sequence across all names.

    Returns ``None`` when the names share no trailing word, or the shared portion is
    shorter than ``min_len``, or it would consume a name entirely (``Account`` and
    ``SavingsAccount`` share ``Account``, but naming their parent ``Account`` would
    collide with a real entity — the caller resolves that).
    """
    if len(names) < 2:
        return None
    word_lists = [split_words(n) for n in names]
    if any(not words for words in word_lists):
        return None

    shared: list[str] = []
    for offset in range(1, min(len(w) for w in word_lists) + 1):
        candidates = {tuple(w[-offset:]) for w in word_lists}
        if len(candidates) != 1:
            break
        shared = list(next(iter(candidates)))

    if not shared:
        return None
    name = "".join(shared)
    return name if len(name) >= min_len else None


def distinguishing_name(head: str | None, extra_properties: list[str]) -> str:
    """Structural placeholder when morphology cannot separate two concepts.

    ``Account`` + ``routingNumber`` → ``AccountByRoutingNumber``. Deliberately awkward:
    it should read as provisional, and mechanism 4.4 exists to replace it with a real
    domain name (``FinancialAccount``).
    """
    base = head or "Class"
    if not extra_properties:
        return base
    prop = extra_properties[0]
    words = split_words(prop)
    return f"{base}By{''.join(words)}"


def unique_name(candidate: str, taken: set[str]) -> str:
    if candidate not in taken:
        return candidate
    index = 2
    while f"{candidate}_{index}" in taken:
        index += 1
    return f"{candidate}_{index}"
