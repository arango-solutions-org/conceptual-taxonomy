"""Bundle → internal model, plus boilerplate suppression.

Accepts either dialect of the shared bundle shape (ASA's or RSA's) and the fixture
shorthand where ``properties`` is a list of names rather than PropertyDef dicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .types import SYSTEM_FIELDS, TaxonomyOptions

#: Where a physical mapping names its container: ASA's key, RSA's, and the fixtures'.
CONTAINER_KEYS = ("collectionName", "tableName", "table")


@dataclass
class Schema:
    """Entities with their property-name sets, plus the physical mapping verbatim."""

    entity_properties: dict[str, frozenset[str]] = field(default_factory=dict)
    #: Property order as first observed, so output ordering is stable and readable.
    property_order: dict[str, int] = field(default_factory=dict)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    physical_entities: dict[str, dict[str, Any]] = field(default_factory=dict)

    def names(self) -> list[str]:
        return sorted(self.entity_properties)

    def props(self, entity: str) -> frozenset[str]:
        return self.entity_properties.get(entity, frozenset())

    def container(self, entity: str) -> str | None:
        """The table or collection that stores ``entity``, if the bundle says."""
        mapping = self.physical_entities.get(entity, {})
        for key in CONTAINER_KEYS:
            if isinstance(mapping.get(key), str):
                return str(mapping[key])
        return None

    def sort_properties(self, props: set[str] | frozenset[str]) -> list[str]:
        # Alphabetical, not first-observed: observation order depends on how the caller
        # ordered entities in the bundle, which would make output non-deterministic.
        return sorted(props)


def _property_names(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    for item in raw:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            names.append(item["name"])
    return names


def load_schema(bundle: dict[str, Any]) -> Schema:
    cs = bundle.get("conceptualSchema") or {}
    pm = bundle.get("physicalMapping") or {}

    schema = Schema()
    order = 0
    raw_entities = cs.get("entities")
    for entity in raw_entities if isinstance(raw_entities, list) else []:
        if not isinstance(entity, dict) or not isinstance(entity.get("name"), str):
            continue
        name = entity["name"]
        props = [p for p in _property_names(entity.get("properties")) if p not in SYSTEM_FIELDS]
        for prop in props:
            if prop not in schema.property_order:
                schema.property_order[prop] = order
                order += 1
        schema.entity_properties[name] = frozenset(props)

    raw_rels = cs.get("relationships")
    schema.relationships = [r for r in (raw_rels or []) if isinstance(r, dict)]

    pm_entities = pm.get("entities")
    if isinstance(pm_entities, dict):
        schema.physical_entities = {k: v for k, v in pm_entities.items() if isinstance(v, dict)}

    return schema


def boilerplate_properties(
    view: dict[str, frozenset[str]], options: TaxonomyOptions
) -> frozenset[str]:
    """Properties carried by more than ``boilerplate_fraction`` of all entities.

    These contribute no evidence for an abstraction — without suppression every entity
    joins one enormous spurious concept over the audit columns. The threshold is high on
    purpose: a property on two thirds of entities is a genuine shared property.

    **Must be computed on the normalized view**, after an explicit parent's properties have
    been pushed down into its children. A class-table layout stores ``createdAt`` only on the
    parent, a concrete-table layout stores it on all four children — so measuring frequency
    on the raw bundle gives a different answer per encoding and breaks layout invariance.
    """
    total = len(view)
    if total == 0:
        return frozenset()
    counts: dict[str, int] = {}
    for props in view.values():
        for prop in props:
            counts[prop] = counts.get(prop, 0) + 1
    return frozenset(p for p, c in counts.items() if (c / total) > options.boilerplate_fraction)


def audit_properties(boilerplate: frozenset[str], options: TaxonomyOptions) -> frozenset[str]:
    """The boilerplate that is known by name to say nothing about what an entity is.

    Neither test is enough alone. In a schema that is one taxonomy, ``balance`` is on every
    entity just as ``created_at`` is, so frequency would discard the evidence for it. And a
    ``version`` that only books and films have is something they share.
    """
    names = {normalize_field(name) for name in options.audit_columns}
    return frozenset(prop for prop in boilerplate if normalize_field(prop) in names)


def normalize_field(name: str) -> str:
    """``account_type`` and ``accountType`` are the same field wearing different clothes."""
    return "".join(ch for ch in name.lower() if ch.isalnum())


def relationship_targets(schema: Schema) -> dict[str, set[str]]:
    """entity → set of entities it relates to, for the corroboration signal (§4.2)."""
    targets: dict[str, set[str]] = {}
    for rel in schema.relationships:
        src, dst = rel.get("fromEntity"), rel.get("toEntity")
        if isinstance(src, str) and isinstance(dst, str):
            targets.setdefault(src, set()).add(dst)
    return targets
