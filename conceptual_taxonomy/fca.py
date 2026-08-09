"""Formal concept analysis over the (entity × property) incidence relation.

Each closed concept is an (extent, intent) pair: a set of entities and the properties
they all share. Unlike a flat "group similar entities" heuristic this yields the
multi-level lattice directly — which is what `Account → FinancialAccount → Checking`
requires.

Computed by intersection closure: start from each entity's property set and close under
pairwise intersection. Worst case is exponential, but the extent/intent floors and the
concept cap bound it, and real schemas are tens to low hundreds of entities.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Concept:
    extent: frozenset[str]
    intent: frozenset[str]

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Concept({sorted(self.extent)}, {sorted(self.intent)})"


def _extent_of(intent: frozenset[str], objects: dict[str, frozenset[str]]) -> frozenset[str]:
    return frozenset(name for name, props in objects.items() if intent <= props)


def _intent_of(extent: frozenset[str], objects: dict[str, frozenset[str]]) -> frozenset[str]:
    sets = [objects[name] for name in extent if name in objects]
    if not sets:
        return frozenset()
    common = set(sets[0])
    for s in sets[1:]:
        common &= s
    return frozenset(common)


def concepts(
    objects: dict[str, frozenset[str]],
    *,
    min_extent: int = 2,
    min_intent: int = 3,
    max_concepts: int = 512,
) -> list[Concept]:
    """Closed concepts meeting the extent/intent floors.

    The top concept (every entity) and the bottom (a single entity's own property set)
    are excluded: neither describes an abstraction over a proper subset.
    """
    if not objects:
        return []

    seed = {props for props in objects.values() if props}
    closure: set[frozenset[str]] = set(seed)
    frontier = list(seed)

    while frontier:
        current = frontier.pop()
        for other in list(closure):
            intersection = current & other
            if len(intersection) < min_intent or intersection in closure:
                continue
            closure.add(intersection)
            frontier.append(intersection)
            if len(closure) >= max_concepts:
                frontier.clear()
                break

    total = len(objects)
    found: dict[frozenset[str], Concept] = {}
    for intent in closure:
        if len(intent) < min_intent:
            continue
        extent = _extent_of(intent, objects)
        if len(extent) < min_extent or len(extent) >= total:
            continue
        closed_intent = _intent_of(extent, objects)
        if len(closed_intent) < min_intent:
            continue
        found[extent] = Concept(extent=extent, intent=closed_intent)

    # Largest extents first (most general concepts first), then lexicographic for stability.
    return sorted(found.values(), key=lambda c: (-len(c.extent), sorted(c.extent)))


def immediate_parent(target: Concept, candidates: list[Concept]) -> Concept | None:
    """Smallest concept strictly containing ``target``'s extent — its lattice parent."""
    supersets = [c for c in candidates if target.extent < c.extent]
    if not supersets:
        return None
    return min(supersets, key=lambda c: (len(c.extent), sorted(c.extent)))
