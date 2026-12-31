"""Orchestration: mechanisms 4.1–4.3, precedence, lattice assembly.

The load-bearing trick for layout invariance is in ``_normalized_view``: a class-table layout
stores common properties on the parent and differentia on the children, while a
concrete-table layout duplicates the common ones into every child. Pushing an explicit
parent's properties down into its children *before* running concept analysis makes the two
layouts structurally identical, which is what lets eight physical encodings produce one
conceptual answer.

Boilerplate frequency must be measured on that normalized view, not on the raw bundle — see
``normalize.boilerplate_properties``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from . import fca
from .inputs import read_items
from .naming import distinguishing_name, head_noun, split_words, unique_name
from .normalize import (
    Schema,
    audit_names,
    audit_properties,
    boilerplate_properties,
    load_schema,
    normalize_field,
    relationship_targets,
)
from .types import (
    AbstractClass,
    Discriminator,
    KeyContainment,
    Namer,
    SpecializationMeasurement,
    SubClassEdge,
    TaxonomyOptions,
    TaxonomyResult,
)

_MECHANISM_CONFIDENCE = {
    "specialization": 0.90,
    "discriminator": 0.80,
    "shared_key": 0.75,
    "sibling_abstraction": 0.50,
}


@dataclass
class _Group:
    """A candidate class plus the leaf entities it covers."""

    name: str
    extent: frozenset[str]
    mechanism: str
    parent_entity: str | None = None
    container: str | None = None
    discriminator: dict[str, Any] | None = None
    intent: frozenset[str] = frozenset()
    evidence: dict[str, Any] | None = None
    #: How many explicit parents are above this one. Orders groups with the same extent.
    depth: int = 0
    #: Constraints that hold by construction. ``None`` leaves them to a measurement.
    disjoint: bool | None = None
    complete: bool | None = None


def _match_entities_to_values(
    values: list[str], candidates: list[str], explicit: dict[str, str]
) -> dict[str, str]:
    """Map discriminator values onto entity names, comparing whole words.

    ``checking`` names ``CheckingAccount``, and ``checking_account`` names ``Checking``. The
    code ``C`` names neither, although both begin with it. Each entity answers to one value,
    the closest first, so ``savings_plus`` cannot also claim the ``Savings`` that ``savings``
    names.
    """

    def openings(name: str) -> list[str]:
        """``MoneyMarketAccount`` → ``money``, ``moneymarket``, ``moneymarketaccount``."""
        words = [w for w in map(normalize_field, split_words(name)) if w]
        return ["".join(words[: i + 1]) for i in range(len(words))]

    ranked: list[tuple[int, int, str, str]] = []
    for value in values:
        of_value = openings(value)
        for name in candidates:
            of_name = openings(name)
            if not of_value or not of_name:
                continue
            if of_value[-1] in of_name:
                extra = len(of_name) - 1 - of_name.index(of_value[-1])
                ranked.append((0, extra, name, value))
            elif of_name[-1] in of_value:
                extra = len(of_value) - 1 - of_value.index(of_name[-1])
                ranked.append((1, extra, name, value))

    mapping = dict(explicit)
    claimed = set(explicit.values())
    for _, _, name, value in sorted(ranked):
        if value not in mapping and name not in claimed:
            mapping[value] = name
            claimed.add(name)
    return mapping


def _discriminator_groups(
    schema: Schema, discriminators: list[Discriminator], keyed: dict[str, set[str]]
) -> tuple[list[_Group], dict[str, set[str]]]:
    """The groups, and for each entity the fields that only tag its type."""
    groups: list[_Group] = []
    tags: dict[str, set[str]] = {}
    below = _descendants(keyed)

    for disc in discriminators:
        # A name alone does not make an entity a subtype: ``comment.target_type`` lists
        # ``customer`` and ``product``, which are no kind of comment. The entity must also be
        # stored in the container (§4.1) or keyed on the parent (§4.3). One whose container
        # the bundle does not give cannot be ruled out.
        stored = {n for n in schema.names() if schema.container(n) == disc.container}
        related = stored | below.get(disc.parent_entity or "", frozenset())
        unknown = {n for n in schema.names() if schema.container(n) is None}
        pool = [n for n in schema.names() if n in related | unknown and n != disc.parent_entity]

        # The caller's mapping is a fact, so a value it covers is never matched by name. The
        # entity may be missing from the bundle, as when an analyzer has set aside a shard
        # family. It is then no member, and its value counts as unmatched.
        given = {v: n for v, n in disc.entities.items() if n in schema.entity_properties}
        open_values = [v for v in disc.values if v not in disc.entities]
        mapping = _match_entities_to_values(open_values, pool, given)
        members = frozenset(mapping.values())
        # The same name in an unrelated table is an ordinary property there.
        for name in related | members | {disc.parent_entity or ""}:
            tags.setdefault(name, set()).add(normalize_field(disc.field))
        if len(members) < 2:
            continue
        # Entities that no discriminator value names, and values that name no entity, are both
        # reported rather than silently dropped (SPEC §4.3). No value is expected for a parent
        # keyed under this one, which is an intermediate class, or for what is keyed under an
        # entity that has a value.
        unmatched_values = [v for v in disc.values if v not in mapping]
        covered = members.union(*(below.get(m, frozenset()) for m in members))
        unmatched_entities = [
            n for n in pool if n in related and n not in covered and n not in keyed
        ]
        # One row carries one value. That settles both constraints, but only for entities known
        # to be this container's rows, and completeness only if every value has an entity.
        rows_of_container = disc.parent_entity is None and all(
            name in stored or name in disc.entities.values() for name in members
        )
        groups.append(
            _Group(
                name=disc.parent_entity or "",
                extent=members,
                mechanism="discriminator",
                parent_entity=disc.parent_entity,
                container=disc.container,
                discriminator={
                    "entity": disc.parent_entity,
                    "container": disc.container,
                    "field": disc.field,
                    "values": list(disc.values),
                },
                evidence={
                    "unmatchedDiscriminatorValues": unmatched_values,
                    "unmatchedSubtypeEntities": unmatched_entities,
                },
                disjoint=True if rows_of_container else None,
                complete=True if rows_of_container and not unmatched_values else None,
            )
        )
    return groups, tags


def _keyed_children(
    schema: Schema, containment: list[KeyContainment], threshold: float
) -> dict[str, set[str]]:
    """Each parent, with the entities whose keys are (nearly) all among its own."""
    by_parent: dict[str, set[str]] = {}
    for item in containment:
        if item.child not in schema.entity_properties:
            continue
        if item.ratio is not None and item.ratio >= threshold:
            by_parent.setdefault(item.parent, set()).add(item.child)
    return by_parent


def _shared_key_groups(keyed: dict[str, set[str]]) -> list[_Group]:
    return [
        _Group(
            name=parent,
            extent=frozenset(children),
            mechanism="shared_key",
            parent_entity=parent,
        )
        for parent, children in sorted(keyed.items())
        if len(children) >= 2
    ]


def _resolve_nesting(groups: list[_Group]) -> list[_Group]:
    """Express every explicit group's extent in leaf entities.

    A parent can itself be a child: ``Account`` over ``FinancialAccount`` over
    ``CheckingAccount``. Parents are classes, not members (``_normalized_view`` drops them),
    so one left inside another's extent would lose its own edge upwards and be missing from
    what the members share. Replacing it by the entities below it makes the extents nest,
    which is what places one class under the other.

    Entities that contain each other hold the same keys. Neither is then the parent, so those
    links are dropped.
    """
    descendants = _descendants(_children(groups))
    kept: list[_Group] = []
    for group in groups:
        parent = group.parent_entity
        if parent:
            group.extent = frozenset(
                m for m in group.extent if m != parent and parent not in descendants.get(m, ())
            )
        if len(group.extent) >= 2:
            kept.append(group)

    # Recomputed: only a group still here makes its parent a class. Any other name is a leaf.
    descendants = _descendants(_children(kept))
    for group in kept:
        reached = group.extent.union(*(descendants.get(m, frozenset()) for m in group.extent))
        group.extent = frozenset(m for m in reached if m not in descendants)
        group.depth = sum(group.parent_entity in below for below in descendants.values())
    return kept


def _children(groups: list[_Group]) -> dict[str, set[str]]:
    children: dict[str, set[str]] = {}
    for group in groups:
        if group.parent_entity:
            children.setdefault(group.parent_entity, set()).update(group.extent)
    return children


def _descendants(children: dict[str, set[str]]) -> dict[str, frozenset[str]]:
    """Each parent, with every entity below it at any depth."""
    out: dict[str, frozenset[str]] = {}
    for parent in children:
        seen: set[str] = set()
        stack = [parent]
        while stack:
            for child in children.get(stack.pop(), set()) - seen:
                seen.add(child)
                stack.append(child)
        out[parent] = frozenset(seen)
    return out


def _merge_explicit(groups: list[_Group]) -> list[_Group]:
    """Fold everything found about one parent into one class.

    A discriminator and shared keys rarely name exactly the same children: a subtype table can
    lack a value, and a value a table. They still describe one parent, so its members are
    those either one found. Both together are the ER specialization pattern (SPEC §4.3).

    Without a parent entity, only discriminators with the same members describe one class.
    """
    by_class: dict[str | frozenset[str], list[_Group]] = {}
    for group in groups:
        by_class.setdefault(group.parent_entity or group.extent, []).append(group)
    return [_combine(found) if len(found) > 1 else found[0] for found in by_class.values()]


def _combine(found: list[_Group]) -> _Group:
    # The discriminator that names the most members speaks for the class. Sorting is stable,
    # so between equals it is the one the caller gave first.
    by_value = sorted((g for g in found if g.discriminator), key=lambda g: -len(g.extent))
    main = by_value[0] if by_value else found[0]

    named = frozenset().union(*(g.extent for g in by_value))
    reports = [g.evidence or {} for g in by_value]
    unmatched_values = [v for r in reports for v in r["unmatchedDiscriminatorValues"]]
    unmatched_entities = {n for r in reports for n in r["unmatchedSubtypeEntities"]} - named
    evidence: dict[str, Any] = {
        "unmatchedDiscriminatorValues": list(dict.fromkeys(unmatched_values)),
        "unmatchedSubtypeEntities": sorted(unmatched_entities),
    }
    if len(by_value) > 1:
        evidence["otherDiscriminators"] = [g.discriminator for g in by_value[1:]]

    return replace(
        main,
        extent=frozenset().union(*(g.extent for g in found)),
        mechanism="specialization" if len(by_value) < len(found) else main.mechanism,
        evidence=evidence,
    )


def _normalized_view(
    schema: Schema, groups: list[_Group], tags: dict[str, set[str]]
) -> dict[str, frozenset[str]]:
    """The layout-neutral view every later step works from.

    Two normalizations, both required for layout invariance:

    1. Push an explicit parent's properties down into its children, so class-table
       inheritance (common columns on the parent) looks like concrete-table inheritance
       (common columns duplicated).
    2. Drop explicit parents from the object set — they are already placed as classes, and
       leaving them in creates a spurious concept spanning a parent and its own children.
    """
    base = {
        name: frozenset(p for p in props if normalize_field(p) not in tags.get(name, ()))
        for name, props in schema.entity_properties.items()
    }

    enriched = dict(base)
    parents: set[str] = set()
    for group in groups:
        if not group.parent_entity:
            continue
        parents.add(group.parent_entity)
        inherited = base.get(group.parent_entity, frozenset())
        for member in group.extent:
            if member in enriched:
                enriched[member] = enriched[member] | inherited

    return {name: props for name, props in enriched.items() if name not in parents}


def discover_abstractions(
    bundle: dict[str, Any],
    *,
    discriminators: list[Discriminator] | list[dict[str, Any]] | None = None,
    key_containment: list[KeyContainment] | list[dict[str, Any]] | None = None,
    measurements: list[SpecializationMeasurement] | list[dict[str, Any]] | None = None,
    options: TaxonomyOptions | None = None,
    namer: Namer | None = None,
) -> TaxonomyResult:
    """Find class abstractions in a conceptual schema bundle.

    Pure function: no database access, no I/O, deterministic for a given input.
    Output is *proposals* (SPEC §5.1): every class and edge carries mechanism and
    confidence, every class also evidence, so a consumer can arbitrate or reject it.

    Raises ``TypeError``, naming the item, for an input of the wrong shape (SPEC §2).
    """
    options = options or TaxonomyOptions()
    discs = read_items(discriminators, Discriminator, "discriminators")
    containment = read_items(key_containment, KeyContainment, "key_containment")
    measured = read_items(measurements, SpecializationMeasurement, "measurements")
    measures = {m.parent: m for m in measured}

    referred = {name for item in containment for name in (item.child, item.parent)}
    for disc in discs:
        referred.update(disc.entities.values(), [disc.parent_entity or ""])
    schema = load_schema(bundle, frozenset(referred))
    keyed = _keyed_children(schema, containment, 0.9)
    disc_groups, tags = _discriminator_groups(schema, discs, keyed)
    explicit = _merge_explicit(_resolve_nesting(disc_groups + _shared_key_groups(keyed)))

    # Normalize the layout first, *then* measure boilerplate against it — measuring on the
    # raw bundle gives a different answer per encoding and breaks layout invariance.
    normalized = _normalized_view(schema, explicit, tags)
    boilerplate = boilerplate_properties(normalized, options)
    # Boilerplate is NOT removed here. In a schema that is mostly one taxonomy, the shared
    # property core sits on every entity and is indistinguishable from audit columns by
    # frequency alone — removing it deletes the evidence for the abstraction and the whole
    # taxonomy silently disappears. Suppression is applied when reporting (see `_assemble`).
    analysable = normalized

    claimed_extents = {g.extent for g in explicit}
    found, truncated = fca.search(
        analysable,
        min_extent=options.min_abstraction_extent,
        min_intent=options.min_abstraction_intent,
        max_concepts=options.max_concepts,
        uncounted=audit_properties(boilerplate, options),
    )
    candidates = [
        c
        for c in found
        # Precedence (SPEC §6): drop a candidate ONLY when its extent exactly equals an
        # existing parent's child set. Excluding claimed entities outright would lose every
        # intermediate layer beneath an explicit parent.
        if c.extent not in claimed_extents
    ]

    groups = list(explicit)
    for concept in candidates:
        groups.append(
            _Group(
                name="",
                extent=concept.extent,
                mechanism="sibling_abstraction",
                intent=concept.intent,
            )
        )
    groups.sort(key=lambda g: (-len(g.extent), sorted(g.extent), g.depth))

    # Give every group its intent the same way, whatever mechanism produced it. Explicit
    # groups arrive without one, and deriving theirs differently would let the physical
    # layout leak back in through the placeholder names.
    for group in groups:
        present = [set(analysable[m]) for m in group.extent if m in analysable]
        group.intent = frozenset(set.intersection(*present)) if present else frozenset()

    result = _assemble(groups, schema, analysable, boilerplate, measures, options, namer)
    result.truncated = truncated
    return result


def _assemble(
    groups: list[_Group],
    schema: Schema,
    analysable: dict[str, frozenset[str]],
    boilerplate: frozenset[str],
    measures: dict[str, SpecializationMeasurement],
    options: TaxonomyOptions,
    namer: Namer | None,
) -> TaxonomyResult:
    targets = relationship_targets(schema)
    audit = audit_names(options)
    taken = set(schema.names())
    named: list[tuple[_Group, str]] = []

    for group in groups:
        if group.parent_entity:
            named.append((group, group.parent_entity))
            continue
        members = sorted(group.extent)
        head = head_noun(members, min_len=options.min_head_noun_len)
        candidate = head
        if candidate is None or candidate in taken:
            parent_intent: frozenset[str] = frozenset()
            for other, _ in named:
                if group.extent < other.extent:
                    parent_intent = other.intent or parent_intent
            # ``createdAt`` would tell a reader nothing, so it names a class only as a last resort.
            extra = sorted(
                set(group.intent) - set(parent_intent),
                key=lambda p: (normalize_field(p) in audit, p in boilerplate, p),
            )
            candidate = distinguishing_name(head, extra)
        if namer is not None:
            proposed = namer(members, schema.sort_properties(group.intent), {"headNoun": head})
            if isinstance(proposed, str) and proposed.strip():
                candidate = proposed.strip()
        final = unique_name(candidate, taken)
        taken.add(final)
        named.append((group, final))

    name_by_extent = {group.extent: name for group, name in named}
    classes: list[AbstractClass] = []
    edges: list[SubClassEdge] = []

    placed, rejected = _place(named, sorted(analysable))
    for child, (parent, mechanism) in placed.items():
        edges.append(
            SubClassEdge(
                sub_class=child,
                super_class=parent,
                mechanism=mechanism,
                confidence=_MECHANISM_CONFIDENCE.get(mechanism, 0.5),
            )
        )

    for group, name in named:
        direct = sorted(
            {e.sub_class for e in edges if e.super_class == name},
            key=lambda n: (n not in name_by_extent.values(), n),
        )
        members = sorted(group.extent)

        # Uniform for every mechanism: what all members share in the normalized view.
        # Deriving an explicit parent's shared set from its own columns instead would
        # reintroduce the layout dependence normalization just removed.
        full_intent = group.intent

        # Best-effort suppression: drop boilerplate from the reported shared set only while
        # enough real properties remain. When the schema offers no contrast — every entity
        # belongs to the taxonomy, so every shared property looks like boilerplate — report
        # the honest intent and flag the ambiguity instead of reporting nothing.
        trimmed = full_intent - boilerplate
        low_contrast = len(trimmed) < options.min_abstraction_intent
        shared_set = full_intent if low_contrast else trimmed

        carriers: dict[str, list[str]] = {}
        for member in members:
            for prop in analysable.get(member, frozenset()):
                carriers.setdefault(prop, []).append(member)
        # Subtract the *full* intent, so a suppressed boilerplate property does not reappear
        # as a partial property carried by every member.
        partial = [
            {
                "name": prop,
                "presentOn": carriers[prop],
                "coverage": round(len(carriers[prop]) / len(members), 3),
            }
            for prop in schema.sort_properties(carriers.keys() - full_intent)
        ]

        if group.parent_entity and group.parent_entity in schema.physical_entities:
            realizations = [
                {"entity": group.parent_entity, **schema.physical_entities[group.parent_entity]}
            ]
        else:
            realizations = [
                {"entity": m, **schema.physical_entities.get(m, {})}
                for m in members
                if m in schema.physical_entities
            ]

        disjoint, complete, uncovered = _constraints(group, measures)
        confidence, evidence = _score(group, members, targets, options)
        evidence["suppressedBoilerplate"] = sorted(full_intent & boilerplate - shared_set)
        if name in rejected:
            evidence["rejectedParents"] = rejected[name]
        if low_contrast:
            # Every shared property looked like boilerplate, so nothing could be suppressed.
            # The abstraction is still proposed; the consumer should know the schema gave no
            # contrast to judge against.
            evidence["lowContrast"] = True
            confidence = round(max(confidence - 0.15, 0.1), 3)

        classes.append(
            AbstractClass(
                conceptual_class=name,
                sub_classes=direct,
                members=members,
                shared_properties=[
                    {"name": p, "coverage": 1.0} for p in schema.sort_properties(shared_set)
                ],
                partial_properties=partial,
                realizations=realizations,
                synthesized=group.parent_entity is None and group.container is None,
                mechanism=group.mechanism,
                confidence=confidence,
                discriminator=group.discriminator,
                disjoint=disjoint,
                complete=complete,
                uncovered_fraction=uncovered,
                evidence=evidence,
            )
        )

    edges.sort(key=lambda e: (e.super_class, e.sub_class))
    return TaxonomyResult(
        abstract_classes=classes,
        subclass_edges=edges,
        suppressed_boilerplate=sorted(boilerplate),
    )


def _place(
    named: list[tuple[_Group, str]], leaves: list[str]
) -> tuple[dict[str, tuple[str, str]], dict[str, list[dict[str, str]]]]:
    """One parent for every class and entity (SPEC §6).

    Returns ``child: (parent, mechanism)``, and for each parent the ones it was preferred to.

    A declared parent is an observation, so it is never lost to a synthesized class, which is a
    guess. The guess may still come between the two, but only if it is itself below that parent.
    Between two declared parents, neither under the other, shared keys go before a discriminator.
    """
    group_of = {name: group for group, name in named}
    position = {name: i for i, (_, name) in enumerate(named)}
    above: dict[str, frozenset[str]] = {}
    placed: dict[str, tuple[str, str]] = {}
    rejected: dict[str, list[dict[str, str]]] = {}

    def inside(lower: _Group, upper: _Group) -> bool:
        return lower.extent < upper.extent or (
            lower.extent == upper.extent and upper.depth < lower.depth
        )

    def size(name: str) -> tuple[int, int, int]:
        """The most specific class first: fewest members, then furthest down."""
        return len(group_of[name].extent), -group_of[name].depth, position[name]

    def place(child: str, holders: list[str], mechanism: str | None = None) -> None:
        above[child] = frozenset()
        if not holders:
            return
        declared = [h for h in holders if group_of[h].mechanism != "sibling_abstraction"]
        nearest = [
            d for d in declared if not any(inside(group_of[o], group_of[d]) for o in declared)
        ]
        allowed = holders
        if nearest:
            kept = min(nearest, key=lambda n: (group_of[n].mechanism == "discriminator", size(n)))
            allowed = [h for h in holders if h == kept or kept in above[h]]
        parent = min(allowed, key=size)
        placed[child] = parent, mechanism or group_of[parent].mechanism
        above[child] = above[parent] | {parent}

        # Only the closest guess, which loses to nothing but a declared parent. That guesses
        # overlap each other is common, and their members already show it.
        guesses = [h for h in holders if h not in declared]
        lost = nearest + ([min(guesses, key=size)] if guesses else [])
        for loser in lost:
            if loser not in above[child]:
                rejected.setdefault(parent, []).append({"subClass": child, "superClass": loser})

    # ``named`` has the largest classes first, so a class is placed after all that contain it.
    for group, name in named:
        place(name, [n for g, n in named if inside(group, g)], group.mechanism)
    for entity in leaves:
        place(entity, [n for g, n in named if entity in g.extent])
    return placed, rejected


def _constraints(
    group: _Group, measures: dict[str, SpecializationMeasurement]
) -> tuple[bool | None, bool | None, float | None]:
    """Disjointness and completeness (SPEC §4.3.1). Never guess — ``None`` when unmeasured."""
    if group.discriminator is not None and group.parent_entity is None:
        return group.disjoint, group.complete, None

    measure = measures.get(group.parent_entity or "")
    if measure is None:
        return None, None, None

    disjoint = (
        None
        if measure.parent_keys_in_multiple_children is None
        else measure.parent_keys_in_multiple_children == 0
    )
    if measure.parent_keys_in_no_child is None:
        return disjoint, None, None
    complete = measure.parent_keys_in_no_child == 0
    uncovered = None
    if measure.parent_key_count:
        uncovered = round(measure.parent_keys_in_no_child / measure.parent_key_count, 4)
    return disjoint, complete, uncovered


def _score(
    group: _Group,
    members: list[str],
    targets: dict[str, set[str]],
    options: TaxonomyOptions,
) -> tuple[float, dict[str, Any]]:
    confidence = _MECHANISM_CONFIDENCE.get(group.mechanism, 0.5)
    evidence: dict[str, Any] = dict(group.evidence or {})

    head = head_noun(members, min_len=options.min_head_noun_len)
    if head:
        evidence["headNoun"] = head
        confidence += 0.15

    member_targets = [targets.get(m, set()) for m in members]
    if member_targets and all(member_targets):
        shared_targets = set.intersection(*member_targets)
        if shared_targets:
            evidence["sharedRelationshipTargets"] = sorted(shared_targets)
            confidence += 0.15

    return round(min(confidence, 0.95), 3), evidence
