"""Input and output types.

Deliberately plain dataclasses over plain dicts: the input is a tool-contract bundle
emitted by another library, and the output is merged back into one. No pydantic, no
schema coupling.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Collection
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

# System fields that are never conceptual properties, regardless of frequency.
SYSTEM_FIELDS = frozenset({"_key", "_id", "_rev", "_from", "_to"})

#: Names of columns that record how a row is stored or tracked, not what it describes. Compared
#: without case or separators, so ``created_at`` covers ``createdAt`` and ``CREATED_AT``.
# fmt: off
AUDIT_COLUMNS = frozenset({
    "id", "uuid", "guid", "rowguid", "row_id", "version", "row_version", "etag", "tenant_id",
    "created", "created_at", "created_on", "created_by", "created_date", "created_time",
    "create_date", "create_time", "creation_date", "inserted_at",
    "updated", "updated_at", "updated_on", "updated_by", "updated_date", "updated_time",
    "update_date", "update_time", "last_update", "last_updated", "last_updated_at",
    "modified", "modified_at", "modified_on", "modified_by", "modified_date", "modified_time",
    "last_modified", "last_modified_at", "last_modified_by", "last_modified_date",
    "deleted", "deleted_at", "deleted_on", "deleted_by", "is_deleted",
})
# fmt: on


@dataclass(frozen=True)
class TaxonomyOptions:
    """Knobs. Defaults are calibrated against ``fixtures/account-taxonomy.json``."""

    min_abstraction_extent: int = 2
    min_abstraction_intent: int = 3
    #: A property carried by more than this fraction of *all* entities is schema-wide
    #: boilerplate (``createdAt``, ``updatedAt``) and contributes no evidence.
    #: Calibrated high on purpose — a property on two thirds of entities is a genuine
    #: shared property, not noise. See ``docs/SPEC.md`` §4.2.
    boilerplate_fraction: float = 0.9
    #: Boilerplate with one of these names does not count towards ``min_abstraction_intent``.
    #: Extend it with ``AUDIT_COLUMNS | {"etl_batch"}``.
    audit_columns: Collection[str] = AUDIT_COLUMNS
    #: Minimum length of a shared head noun (``Account``) for it to name a concept.
    min_head_noun_len: int = 3
    max_depth: int = 6
    #: Most sibling abstractions considered, so a pathological schema cannot explode. The most
    #: general are kept, and ``TaxonomyResult.truncated`` says that some may be missing.
    max_concepts: int = 512

    def __post_init__(self) -> None:
        # A string is a collection too, of its letters, so this would be accepted and do nothing.
        if isinstance(self.audit_columns, str):
            raise TypeError("audit_columns must be a collection of names, not a string")


@dataclass
class Discriminator:
    """A type-tag field enumerating subtypes. Supplied by the caller (§4.1)."""

    container: str
    field: str
    values: list[str]
    parent_entity: str | None = None
    #: Optional explicit value → entity-name mapping. Derived by name matching when absent.
    entities: dict[str, str] = dc_field(default_factory=dict)


@dataclass
class KeyContainment:
    """Measured key-subset relationship between a child and a candidate parent (§4.3)."""

    child: str
    parent: str
    ratio: float


@dataclass
class SpecializationMeasurement:
    """Row/document overlap counts for one parent (§4.3.1). Caller-supplied."""

    parent: str
    parent_keys_in_multiple_children: int | None = None
    parent_keys_in_no_child: int | None = None
    parent_key_count: int | None = None


@dataclass
class AbstractClass:
    conceptual_class: str
    sub_classes: list[str]
    members: list[str]
    shared_properties: list[dict[str, Any]]
    partial_properties: list[dict[str, Any]]
    realizations: list[dict[str, Any]]
    abstract: bool = True
    synthesized: bool = True
    mechanism: str = "sibling_abstraction"
    source: str = "baseline"
    confidence: float = 0.0
    discriminator: dict[str, Any] | None = None
    disjoint: bool | None = None
    complete: bool | None = None
    uncovered_fraction: float | None = None
    evidence: dict[str, Any] = dc_field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "conceptualClass": self.conceptual_class,
            "subClasses": list(self.sub_classes),
            "members": list(self.members),
            "abstract": self.abstract,
            "synthesized": self.synthesized,
            "sharedProperties": list(self.shared_properties),
            "partialProperties": list(self.partial_properties),
            "realizations": list(self.realizations),
            "mechanism": self.mechanism,
            "source": self.source,
            "confidence": self.confidence,
            "disjoint": self.disjoint,
            "complete": self.complete,
            "evidence": dict(self.evidence),
        }
        if self.discriminator is not None:
            out["discriminator"] = self.discriminator
        if self.uncovered_fraction is not None:
            out["uncoveredFraction"] = self.uncovered_fraction
        return out


@dataclass
class SubClassEdge:
    sub_class: str
    super_class: str
    mechanism: str = "sibling_abstraction"
    source: str = "baseline"
    confidence: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "subClass": self.sub_class,
            "superClass": self.super_class,
            "mechanism": self.mechanism,
            "source": self.source,
            "confidence": self.confidence,
        }


@dataclass
class TaxonomyResult:
    abstract_classes: list[AbstractClass] = dc_field(default_factory=list)
    subclass_edges: list[SubClassEdge] = dc_field(default_factory=list)
    suppressed_boilerplate: list[str] = dc_field(default_factory=list)
    #: ``max_concepts`` was exceeded, so some abstractions may be missing.
    truncated: bool = False

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "abstractClasses": [a.to_json() for a in self.abstract_classes],
            "subClassOf": [e.to_json() for e in self.subclass_edges],
        }
        if self.truncated:
            out["truncated"] = True
        return out

    def merge_into(self, bundle: dict[str, Any]) -> dict[str, Any]:
        """Additively merge proposals into a bundle (SPEC §5.1).

        Never rewrites or removes an existing entity or subclass edge. Returns a new
        bundle that shares nothing with the input or with this result. Merging the same
        result again changes nothing.
        """

        def ensure(holder: dict[str, Any], key: str, empty: Any) -> Any:
            if holder.get(key) is None:
                holder[key] = empty
            return holder[key]

        merged = copy.deepcopy(bundle)
        cs = ensure(merged, "conceptualSchema", {})
        entities = ensure(cs, "entities", [])
        existing = {e.get("name") for e in entities if isinstance(e, dict)}

        for ac in self.abstract_classes:
            if ac.conceptual_class in existing:
                continue
            entities.append(
                {
                    "name": ac.conceptual_class,
                    "labels": [ac.conceptual_class],
                    "abstract": True,
                    "properties": [dict(p) for p in ac.shared_properties],
                    "source": ac.source,
                }
            )

        proposals = ensure(cs, "subClassOfProposals", [])
        seen = {(p.get("subClass"), p.get("superClass")) for p in proposals if isinstance(p, dict)}
        for edge in self.subclass_edges:
            if (edge.sub_class, edge.super_class) in seen:
                continue
            proposals.append(edge.to_json())

        classes = ensure(cs, "abstractClasses", [])
        new = [a.to_json() for a in self.abstract_classes]
        # Copied in one go, so what several classes have in common is copied once.
        classes.extend(copy.deepcopy([ac for ac in new if ac not in classes]))
        if self.truncated:
            cs["abstractClassesTruncated"] = True
        return merged


#: ``namer(members, intent, context) -> str | None`` — mechanism 4.4 (§4.4).
Namer = Callable[[list[str], list[str], dict[str, Any]], "str | None"]
