"""Formal concept analysis over the (entity × property) incidence relation.

Each closed concept is an (extent, intent) pair: a set of entities and the properties
they all share. Unlike a flat "group similar entities" heuristic this yields the
multi-level lattice directly — which is what `Account → FinancialAccount → Checking`
requires.

Computed by intersection closure: start from each entity's property set and intersect with
the others, round by round, until nothing new appears. The number of concepts can be
exponential, so each round keeps at most ``max_concepts``, the most general ones, and the
caller is told when any were dropped. Property and entity sets are integers with one bit per
name, in name order: fast to intersect, and the same whatever order the entities arrive in.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Concept:
    extent: frozenset[str]
    intent: frozenset[str]

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Concept({sorted(self.extent)}, {sorted(self.intent)})"


def concepts(
    objects: dict[str, frozenset[str]],
    *,
    min_extent: int = 2,
    min_intent: int = 3,
    max_concepts: int = 512,
) -> list[Concept]:
    """Closed concepts meeting the extent/intent floors.

    Boilerplate is deliberately *not* stripped from ``objects`` before this runs. Doing so
    is unsafe: in a schema that is mostly one taxonomy, the shared property core is carried
    by every entity and therefore looks exactly like boilerplate, so stripping it removes
    the very evidence that defines the abstraction. Suppression is applied when *reporting*
    a concept's shared properties, not when forming it.

    At most ``max_concepts`` are returned, the most general of those found.
    """
    return search(objects, min_extent=min_extent, min_intent=min_intent, max_concepts=max_concepts)[
        0
    ]


def search(
    objects: dict[str, frozenset[str]],
    *,
    min_extent: int,
    min_intent: int,
    max_concepts: int,
    uncounted: frozenset[str] = frozenset(),
) -> tuple[list[Concept], bool]:
    """``concepts``, and whether the cap was exceeded, so that some may be missing.

    Properties in ``uncounted`` stay in the intents but do not help to reach ``min_intent``.
    """
    max_concepts = max(max_concepts, 0)
    # A concept needs this many entities to count towards the cap.
    shared_by = min(min_extent, 2)
    names = sorted(objects)
    carried_by: dict[str, int] = {}
    for i, name in enumerate(names):
        for prop in objects[name]:
            carried_by[prop] = carried_by.get(prop, 0) | 1 << i
    # A property only one entity has is in no shared set. Most columns of a real schema are
    # like that, and leaving them out is what keeps the property sets small.
    properties = sorted(p for p, who in carried_by.items() if who.bit_count() >= shared_by)
    carriers = [carried_by[prop] for prop in properties]
    bit = {prop: 1 << i for i, prop in enumerate(properties)}
    intents = {name: sum(bit[p] for p in objects[name] if p in bit) for name in names}

    counted = sum(bit[p] for p in properties if p not in uncounted)

    everyone = (1 << len(names)) - 1
    # Who carries each combination of eight neighbouring properties, so that an extent takes
    # one step per byte of the intent rather than one per property.
    tables: list[list[int]] = []
    for start in range(0, len(properties), 8):
        table = [everyone]
        for carrier in carriers[start : start + 8]:
            table += [extent & carrier for extent in table]
        tables.append(table)

    def extent_of(intent: int) -> int:
        extent = everyone
        for table, byte in zip(tables, intent.to_bytes(len(tables), "little"), strict=True):
            if byte:
                extent &= table[byte]
        return extent

    def generality(item: tuple[int, int]) -> tuple[int, int, int]:
        """Most entities first, then most shared properties, then by name."""
        intent, extent = item
        return -extent.bit_count(), -intent.bit_count(), extent

    entities = {i for i in intents.values() if i and (i & counted).bit_count() >= min_intent}
    seen = set(entities)
    frontier = entities
    # An entity's own property set is a concept only if another entity has all of it too.
    # The rest are where the search starts from, and must not use up the cap.
    found = {i: e for i in entities if (e := extent_of(i)).bit_count() >= shared_by}
    truncated = False
    while frontier:
        frontier = {
            shared
            for intent in frontier
            for entity in entities
            if ((shared := intent & entity) & counted).bit_count() >= min_intent
        } - seen
        seen |= frontier
        found.update((intent, extent_of(intent)) for intent in frontier)
        if len(found) > max_concepts:
            truncated = True
            found = dict(sorted(found.items(), key=generality)[:max_concepts])
            frontier &= found.keys()

    def members(mask: int, of: list[str]) -> frozenset[str]:
        return frozenset(name for i, name in enumerate(of) if mask >> i & 1)

    # No upper bound on extent. A concept spanning *every* entity is legitimate when the
    # schema is a single taxonomy with no unrelated entities to contrast against, which is
    # exactly the case a `len(extent) >= total` guard used to silently discard.
    out = [
        Concept(extent=members(extent, names), intent=members(intent, properties))
        for intent, extent in found.items()
        if extent.bit_count() >= min_extent
    ]
    # Largest extents first (most general concepts first), then lexicographic for stability.
    return sorted(out, key=lambda c: (-len(c.extent), sorted(c.extent))), truncated


def immediate_parent(target: Concept, candidates: list[Concept]) -> Concept | None:
    """Smallest concept strictly containing ``target``'s extent — its lattice parent."""
    supersets = [c for c in candidates if target.extent < c.extent]
    if not supersets:
        return None
    return min(supersets, key=lambda c: (len(c.extent), sorted(c.extent)))
