"""Bundle → internal model, plus boilerplate suppression.

Accepts either dialect of the shared bundle shape (ASA's or RSA's) and the fixture
shorthand where ``properties`` is a list of names rather than PropertyDef dicts.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .inputs import section
from .types import SYSTEM_FIELDS, TaxonomyOptions

#: Where a physical mapping names its container: ASA's key, RSA's, and the fixtures'.
CONTAINER_KEYS = ("collectionName", "tableName", "table")


@dataclass
class Schema:
    """Entities with their property-name sets, plus a copy of the physical mapping."""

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


def _property_names(raw: list[Any]) -> list[str]:
    names: list[str] = []
    for item in raw:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            names.append(item["name"])
    return names


def load_schema(bundle: dict[str, Any], named: frozenset[str] = frozenset()) -> Schema:
    """Read a bundle. ``named`` holds the entities the caller's other inputs refer to."""
    if not isinstance(bundle, dict):
        raise TypeError(f"bundle must be a dict, not {type(bundle).__name__}")
    cs = section(bundle, "conceptualSchema", dict, "conceptualSchema")
    pm = section(bundle, "physicalMapping", dict, "physicalMapping")
    pm_entities = section(pm, "entities", dict, "physicalMapping.entities")

    schema = Schema()
    # A copy, because realizations carry it into the result, which the caller may edit.
    schema.physical_entities = copy.deepcopy(
        {k: v for k, v in pm_entities.items() if isinstance(v, dict)}
    )

    backed = named | schema.physical_entities.keys()
    order = 0
    for entity in section(cs, "entities", list, "conceptualSchema.entities"):
        if not isinstance(entity, dict) or not isinstance(entity.get("name"), str):
            continue
        name = entity["name"]
        # An abstract class that nothing stores is a conclusion, usually of an earlier run whose
        # proposals were merged. Counting it as evidence would put it under itself.
        if entity.get("abstract") is True and name not in backed:
            continue
        raw = section(entity, "properties", list, f"properties of entity {name!r}")
        props = [p for p in _property_names(raw) if p not in SYSTEM_FIELDS]
        for prop in props:
            if prop not in schema.property_order:
                schema.property_order[prop] = order
                order += 1
        # One name is one entity. If the bundle gives it twice, only what both have is certain to
        # be on every record, which is what a shared property promises.
        found = frozenset(props)
        schema.entity_properties[name] = schema.entity_properties.get(name, found) & found

    raw_rels = section(cs, "relationships", list, "conceptualSchema.relationships")
    schema.relationships = [r for r in raw_rels if isinstance(r, dict)]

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
    names = audit_names(options)
    return frozenset(prop for prop in boilerplate if normalize_field(prop) in names)


def audit_names(options: TaxonomyOptions) -> frozenset[str]:
    return frozenset(normalize_field(name) for name in options.audit_columns)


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
