"""Columns that say how a row is stored are no evidence of a shared class (SPEC §4.2)."""

from __future__ import annotations

import copy
import itertools

import pytest
from test_layout_invariance import ALL_FOUR, DATA, ENCODINGS, FINANCIAL_THREE, _build_inputs

from conceptual_taxonomy import (
    AUDIT_COLUMNS,
    KeyContainment,
    TaxonomyOptions,
    discover_abstractions,
)

AUDIT = "id createdAt updatedAt"
CORE = "accountNo name description balance"


def _members(entities: dict[str, str], **kwargs) -> list[list[str]]:
    bundle = {
        "conceptualSchema": {
            "entities": [{"name": n, "properties": p.split()} for n, p in entities.items()]
        }
    }
    return [ac.members for ac in discover_abstractions(bundle, **kwargs).abstract_classes]


def _unrelated(audit: str) -> dict[str, str]:
    return {
        "Invoice": f"total {audit}",
        "Warehouse": f"squareFeet {audit}",
        "Employee": f"hireDate {audit}",
    }


@pytest.mark.parametrize(
    "audit",
    [AUDIT, "ID created_at updated_at", "Id CreatedAt UpdatedAt", "rowguid ModifiedDate version"],
)
def test_audit_columns_alone_make_no_class(audit):
    assert _members(_unrelated(audit)) == []


def test_audit_columns_do_not_make_up_for_too_few_real_ones():
    """Any two tables with one column in common used to become a class."""
    entities = {n: AUDIT for n in "ABCDEF"}
    for pair in itertools.combinations(entities, 2):
        for name in pair:
            entities[name] += f" shared{''.join(pair)}"
    assert _members(entities) == []


def test_real_columns_on_every_entity_still_count():
    """The 0.1.0 bug, with nothing in the names to help: a schema that is only the taxonomy."""
    entities = {
        "Mortgage": f"{CORE} routingNumber principal {AUDIT}",
        "Checking": f"{CORE} routingNumber overdraft {AUDIT}",
        "Savings": f"{CORE} routingNumber apy {AUDIT}",
        "Insurance": f"{CORE} premium {AUDIT}",
    }
    assert _members(entities) == [
        ["Checking", "Insurance", "Mortgage", "Savings"],
        ["Checking", "Mortgage", "Savings"],
    ]


@pytest.mark.parametrize("key", ENCODINGS)
def test_a_third_audit_column_adds_no_root_in_any_layout(key):
    bundle, discs, containment, _ = _build_inputs(copy.deepcopy(DATA["encodings"][key]))
    for entity in bundle["conceptualSchema"]["entities"]:
        if "createdAt" in entity["properties"]:
            entity["properties"] = [*entity["properties"], "createdBy"]
    result = discover_abstractions(bundle, discriminators=discs, key_containment=containment)
    assert [set(ac.members) for ac in result.abstract_classes] == [ALL_FOUR, FINANCIAL_THREE]


def test_the_name_counts_where_only_some_entities_have_the_column():
    entities = {"Book": "id version title pages", "Film": "id version title minutes"}
    entities |= {f"Other{i}": f"key{i} a{i} b{i}" for i in range(8)}
    assert _members(entities) == [["Book", "Film"]]


def test_an_existing_parent_needs_no_shared_columns():
    entities = {"Party": AUDIT, "Person": "id born", "Company": "id founded"}
    keyed = [KeyContainment(child=c, parent="Party", ratio=1.0) for c in ("Person", "Company")]
    assert _members(entities, key_containment=keyed) == [["Company", "Person"]]


def test_a_caller_can_add_names_of_its_own():
    entities = _unrelated("etl_batch rowHash SOURCE_SYSTEM")
    assert _members(entities) == [["Employee", "Invoice", "Warehouse"]]
    names = AUDIT_COLUMNS | {"etlBatch", "row_hash", "source_system"}
    assert _members(entities, options=TaxonomyOptions(audit_columns=names)) == []


def test_a_caller_can_turn_the_rule_off():
    options = TaxonomyOptions(audit_columns=())
    assert _members(_unrelated(AUDIT), options=options) == [["Employee", "Invoice", "Warehouse"]]


def test_audit_columns_do_not_crowd_real_groups_out_at_the_cap():
    groups = {f"G{g}": f"{AUDIT} a{g} b{g} c{g}" for g in range(3)}
    entities = {f"{g}T{i}": f"{p} own{g}{i}" for g, p in groups.items() for i in range(2)}
    for pair in itertools.combinations(list(entities), 2):
        for name in pair:
            entities[name] += f" shared{''.join(pair)}"
    result = _members(entities, options=TaxonomyOptions(max_concepts=3))
    assert result == [[f"{g}T0", f"{g}T1"] for g in groups]
