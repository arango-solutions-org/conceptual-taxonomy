"""Existing parents that are themselves children, and key containment that has no direction."""

from __future__ import annotations

import pytest

from conceptual_taxonomy import KeyContainment, discover_abstractions

CORE = "accountId name balance"
CONTRAST = {"Customer": "customerId email", "Branch": "branchId city"}
#: One table per class, each holding only its own columns and the shared key.
CLASS_TABLES = {
    "Account": CORE,
    "FinancialAccount": "accountId routingNumber",
    "CheckingAccount": "accountId overdraftLimit",
    "SavingsAccount": "accountId apy",
    "InsuranceAccount": "accountId premium policyNumber",
}
#: The same taxonomy with one table per leaf class, common columns copied into each.
CONCRETE_TABLES = {
    "CheckingAccount": f"{CORE} routingNumber overdraftLimit",
    "SavingsAccount": f"{CORE} routingNumber apy",
    "InsuranceAccount": f"{CORE} premium policyNumber",
}
FINANCIAL = ("FinancialAccount", ["CheckingAccount", "SavingsAccount"])
DIRECT = [("Account", ["FinancialAccount", "InsuranceAccount"]), FINANCIAL]
EVERY_ANCESTOR = [("Account", [n for n in CLASS_TABLES if n != "Account"]), FINANCIAL]


def _discover(entities: dict[str, str], parents: list[tuple[str, list[str]]]):
    return discover_abstractions(
        {
            "conceptualSchema": {
                "entities": [{"name": n, "properties": p.split()} for n, p in entities.items()]
            }
        },
        key_containment=[
            KeyContainment(child=child, parent=parent, ratio=1.0)
            for parent, children in parents
            for child in children
        ],
    )


def _edges(result) -> set[tuple[str, str]]:
    return {(e.sub_class, e.super_class) for e in result.subclass_edges}


@pytest.mark.parametrize("parents", [DIRECT, EVERY_ANCESTOR, DIRECT[::-1]])
def test_a_parent_under_a_parent_keeps_its_place(parents):
    result = _discover({**CLASS_TABLES, **CONTRAST}, parents)
    assert [ac.conceptual_class for ac in result.abstract_classes] == [
        "Account",
        "FinancialAccount",
    ]
    assert _edges(result) == {
        ("FinancialAccount", "Account"),
        ("InsuranceAccount", "Account"),
        ("CheckingAccount", "FinancialAccount"),
        ("SavingsAccount", "FinancialAccount"),
    }


@pytest.mark.parametrize("parents", [DIRECT, EVERY_ANCESTOR])
def test_nested_tables_give_the_same_properties_as_one_table_per_leaf(parents):
    """Layout invariance, for a hierarchy with a table at every level."""

    def properties(result):
        return {
            tuple(ac.members): (ac.shared_properties, ac.partial_properties)
            for ac in result.abstract_classes
        }

    nested = properties(_discover({**CLASS_TABLES, **CONTRAST}, parents))
    assert nested == properties(_discover({**CONCRETE_TABLES, **CONTRAST}, []))

    shared, partial = nested["CheckingAccount", "InsuranceAccount", "SavingsAccount"]
    assert [p["name"] for p in shared] == ["accountId", "balance", "name"]
    assert {"name": "premium", "presentOn": ["InsuranceAccount"], "coverage": 0.333} in partial


def test_nested_parents_over_the_same_leaves_stay_in_order():
    """`Account` adds no leaf of its own here, so the member sets alone cannot order the two."""
    leaves = ["CheckingAccount", "SavingsAccount"]
    entities = {n: CLASS_TABLES[n] for n in ["Account", "FinancialAccount", *leaves]}
    result = _discover(entities, [("Account", ["FinancialAccount", *leaves]), FINANCIAL])
    assert _edges(result) == {
        ("FinancialAccount", "Account"),
        *((leaf, "FinancialAccount") for leaf in leaves),
    }


def test_entities_with_the_same_keys_are_not_each_others_subclasses():
    names = ["Preferences", "Profile", "User"]
    result = _discover(
        {n: f"id {n.lower()}Field" for n in names},
        [(n, [m for m in names if m != n]) for n in names],
    )
    assert result.abstract_classes == []
    assert result.subclass_edges == []


def test_a_parent_is_not_its_own_subclass():
    result = _discover(CLASS_TABLES, [("FinancialAccount", ["FinancialAccount", *FINANCIAL[1]])])
    assert ("FinancialAccount", "FinancialAccount") not in _edges(result)
    assert _edges(result) == {(leaf, "FinancialAccount") for leaf in FINANCIAL[1]}


def test_children_missing_from_the_bundle_do_not_raise():
    assert _discover({"Account": CORE}, [("Account", ["Gone", "AlsoGone"])]).subclass_edges == []


def test_a_long_chain_of_nested_keys_is_not_exponential():
    """Collections keyed 1..n contain one another by size, so every pair can be nested."""
    names = [f"T{i:02}" for i in range(60)]
    result = _discover(
        {n: f"id own{n}" for n in names},
        [(n, names[i + 1 :]) for i, n in enumerate(names)],
    )
    assert ("T01", "T00") in _edges(result)
    assert ("T59", "T57") in _edges(result)
