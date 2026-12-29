"""Input the library cannot use is an error, and what it is given stays untouched (SPEC §2)."""

from __future__ import annotations

import copy
import itertools
from decimal import Decimal

import pytest

from conceptual_taxonomy import (
    Discriminator,
    KeyContainment,
    SpecializationMeasurement,
    TaxonomyOptions,
    discover_abstractions,
)

CORE = ["accountNo", "balance", "openedOn"]


def _entity(name: str, *properties: str, **more) -> dict:
    return {"name": name, "properties": [*properties], **more}


def _bundle(*entities: dict, **mapping: str) -> dict:
    return {
        "conceptualSchema": {"entities": [*entities]},
        "physicalMapping": {"entities": {n: {"tableName": t} for n, t in mapping.items()}},
    }


def _accounts() -> dict:
    """Three account tables and one unrelated one."""
    kinds = ("Checking", "Savings", "Mortgage")
    return _bundle(
        *(_entity(kind, *CORE, f"own{kind}") for kind in kinds),
        _entity("Branch", "city"),
        **{kind: kind.lower() for kind in kinds},
    )


# --- input that cannot be used -----------------------------------------------------------

GOOD = {"container": "account", "field": "kind", "values": ["checking", "savings"]}


@pytest.mark.parametrize(
    ("argument", "value", "message"),
    [
        ("discriminators", [GOOD, {**GOOD, "parentEntity": "A"}], r"discriminators\[1\].*parentEn"),
        ("discriminators", [{"field": "kind"}], r"discriminators\[0\].*container"),
        ("discriminators", GOOD, r"discriminators must be a list of Discriminator, not dict"),
        ("discriminators", Discriminator(**GOOD), r"discriminators must be a list"),
        ("discriminators", ["kind"], r"discriminators\[0\] must be a Discriminator .*not str"),
        ("discriminators", [{**GOOD, "values": "abc"}], r"\[0\]\.values must be a list"),
        ("discriminators", [{**GOOD, "values": [1, 2]}], r"\[0\].*string, not int"),
        ("discriminators", [{**GOOD, "container": None}], r"\[0\]\.container must be a string"),
        ("discriminators", [{**GOOD, "entities": ["A"]}], r"\[0\]\.entities must be a mapping"),
        ("discriminators", [{**GOOD, "entities": {"a": None}}], r"\[0\].*string, not None"),
        ("key_containment", [{"child": "A", "parent": "B"}], r"key_containment\[0\].*ratio"),
        ("key_containment", [KeyContainment("A", "B", "1.0")], r"\[0\]\.ratio must be a number"),
        ("measurements", [{"parent": "A", "total": 3}], r"measurements\[0\].*total"),
        (
            "measurements",
            [SpecializationMeasurement("A", parent_keys_in_no_child="0")],
            r"parent_keys_in_no_child must be a number",
        ),
    ],
)
def test_an_input_that_cannot_be_used_is_an_error_naming_the_item(argument, value, message):
    """It used to be dropped, which gave a smaller taxonomy and no reason."""
    with pytest.raises(TypeError, match=message):
        discover_abstractions(_accounts(), **{argument: value})


@pytest.mark.parametrize(
    ("bundle", "message"),
    [
        ([], "bundle must be a dict"),
        ({"conceptualSchema": []}, "conceptualSchema must be a dict, not list"),
        ({"conceptualSchema": {"entities": {"A": {}}}}, r"entities must be a list, not dict"),
        ({"conceptualSchema": {"relationships": {}}}, r"relationships must be a list, not dict"),
        (
            {"conceptualSchema": {"entities": [{"name": "A", "properties": {"id": {}}}]}},
            "properties of entity 'A' must be a list, not dict",
        ),
        ({"physicalMapping": []}, "physicalMapping must be a dict"),
        ({"physicalMapping": {"entities": []}}, r"physicalMapping\.entities must be a dict"),
    ],
)
def test_a_bundle_of_the_wrong_shape_is_an_error(bundle, message):
    with pytest.raises(TypeError, match=message):
        discover_abstractions(bundle)


@pytest.mark.parametrize(
    "bundle",
    [
        {},
        {"conceptualSchema": None, "physicalMapping": None},
        {"conceptualSchema": {"entities": None, "relationships": None}},
        {"conceptualSchema": {"entities": [None, {}, {"name": "A"}, _entity("B")]}},
    ],
)
def test_what_is_missing_is_empty_not_wrong(bundle):
    result = discover_abstractions(
        bundle, discriminators=None, key_containment=[], measurements=None
    )
    assert result.abstract_classes == []
    assert result.merge_into(bundle)["conceptualSchema"]["abstractClasses"] == []


def test_dicts_generators_and_decimal_counts_are_accepted():
    """A database driver returns ``Decimal`` for ``SUM``."""
    result = discover_abstractions(
        _bundle(_entity("Account", "id"), *(_entity(n, n) for n in "AB")),
        key_containment=({"child": c, "parent": "Account", "ratio": Decimal(1)} for c in "AB"),
        measurements=[{"parent": "Account", "parent_keys_in_no_child": Decimal(0)}],
    )
    assert [(ac.conceptual_class, ac.complete) for ac in result.abstract_classes] == [
        ("Account", True)
    ]


def test_audit_columns_must_not_be_a_string():
    with pytest.raises(TypeError, match="audit_columns"):
        TaxonomyOptions(audit_columns="created_at")


# --- entities the inputs name but the bundle does not have -------------------------------


def test_a_mapped_entity_missing_from_the_bundle_is_no_member():
    """The ArangoDB analyzer sets shard families aside but maps their values all the same."""
    bundle = _bundle(*(_entity(n, "id") for n in "ABX"), A="t", B="t", X="t")
    disc = Discriminator("t", "kind", ["a", "b", "x"], entities={"a": "A", "b": "B", "x": "Gone"})
    [ac] = discover_abstractions(bundle, discriminators=[disc]).abstract_classes

    assert ac.members == ["A", "B"]  # and "x" is not given to X, which only looks like it
    assert ac.evidence["unmatchedDiscriminatorValues"] == ["x"]
    assert ac.complete is None


def test_a_keyed_child_missing_from_the_bundle_is_no_member():
    bundle = _bundle(*(_entity(n, "id") for n in ("Account", "A", "B")))
    keyed = [KeyContainment(child, "Account", 1.0) for child in ("A", "B", "Gone")]
    [ac] = discover_abstractions(bundle, key_containment=keyed).abstract_classes
    assert ac.members == ["A", "B"]


# --- one name given twice ----------------------------------------------------------------


def test_an_entity_given_twice_has_what_both_have_in_any_order():
    """The last one used to win, so the answer depended on the order of the bundle."""
    entities = [
        _entity("Checking", *CORE, "branch", "overdraft"),
        _entity("Checking", *CORE, "overdraft"),
        _entity("Savings", *CORE, "branch"),
        _entity("Other", "city"),
    ]
    answers = [
        discover_abstractions(_bundle(*order)).to_json()
        for order in itertools.permutations(entities)
    ]
    assert all(answer == answers[0] for answer in answers)
    [ac] = answers[0]["abstractClasses"]
    # `branch` is not on every Checking, so a sum over it would be short without saying so.
    assert [p["name"] for p in ac["sharedProperties"]] == sorted(CORE)


# --- a discriminator's field is a type tag only where it discriminates --------------------


def test_the_field_name_is_an_ordinary_property_in_an_unrelated_table():
    status = ["status", "dueDate", "owner"]
    bundle = _bundle(
        _entity("Ticket", "status", "id"),
        _entity("Invoice", *status, "total"),
        _entity("Task", *status, "effort"),
        Ticket="ticket",
        Invoice="invoice",
        Task="task",
    )
    disc = Discriminator("ticket", "status", ["open", "closed"])
    [ac] = discover_abstractions(bundle, discriminators=[disc]).abstract_classes
    assert ac.members == ["Invoice", "Task"]
    assert [p["name"] for p in ac.shared_properties] == sorted(status)


@pytest.mark.parametrize("parent", [None, "Account"])
def test_the_field_is_still_left_out_where_it_discriminates(parent):
    """On the parent, in the container, and in tables keyed on the parent, value or not."""
    table = dict.fromkeys(("Checking", "Savings"), "account") if parent is None else {}
    bundle = _bundle(
        *([_entity("Account", "id", "account_type")] if parent else []),
        _entity("Checking", *CORE, "accountType"),
        _entity("Savings", *CORE, "accountType"),
        *([_entity("Unlisted", *CORE, "accountType")] if parent else []),
        **{"Checking": "checking", "Savings": "savings", "Account": "account", **table},
    )
    keyed = [KeyContainment(c, "Account", 1.0) for c in ("Checking", "Savings", "Unlisted")]
    disc = Discriminator("account", "account_type", ["checking", "savings"], parent_entity=parent)
    result = discover_abstractions(
        bundle, discriminators=[disc], key_containment=keyed if parent else []
    )
    assert "Type" not in str([ac.shared_properties for ac in result.abstract_classes])
    assert "Type" not in str([ac.partial_properties for ac in result.abstract_classes])


@pytest.mark.parametrize("parent", [None, "Account"])
def test_the_field_is_left_out_when_the_bundle_gives_no_containers(parent):
    """Then the parent and the entities the values name are all that is known to carry it."""
    bundle = _bundle(
        _entity("Account", "account_type", "id", "note"),
        _entity("Checking", *CORE, "account_type"),
        _entity("Savings", *CORE, "account_type"),
    )
    disc = Discriminator("t", "account_type", ["checking", "savings"], parent_entity=parent)
    [ac] = discover_abstractions(bundle, discriminators=[disc]).abstract_classes
    inherited = ["id", "note"] if parent else []
    assert [p["name"] for p in ac.shared_properties] == sorted(CORE + inherited)


# --- names and scores --------------------------------------------------------------------


def _placeholder(shared: list[str], *others: dict) -> str:
    bundle = _bundle(_entity("Invoice", *shared), _entity("Task", *shared), *others)
    [ac] = discover_abstractions(bundle).abstract_classes
    return ac.conceptual_class


def test_a_placeholder_is_named_after_what_sets_the_class_apart():
    others = [_entity(f"Other{i}", "amount") for i in range(3)]
    assert _placeholder(["amount", "createdAt", "dueDate", "zone"], *others) == "ClassByDueDate"


def test_an_audit_column_names_a_class_only_if_nothing_else_can():
    lone = _entity("Lone", "city")
    assert _placeholder(["createdAt", "dueDate", "owner"], lone) == "ClassByDueDate"
    # Not on nearly every entity, so they count as shared, and there is nothing better.
    assert _placeholder(["createdAt", "updatedAt", "version"], lone) == "ClassByCreatedAt"


def test_the_shortest_head_noun_allowed_applies_to_the_evidence_too():
    bundle = _bundle(_entity("BigCar", *CORE), _entity("OldCar", *CORE), _entity("Lone", "x"))
    options = TaxonomyOptions(min_head_noun_len=4)
    [strict] = discover_abstractions(bundle, options=options).abstract_classes
    [default] = discover_abstractions(bundle).abstract_classes

    assert default.conceptual_class == "Car" and default.evidence["headNoun"] == "Car"
    assert "headNoun" not in strict.evidence
    assert strict.confidence < default.confidence


# --- merging, and what is shared with the caller -----------------------------------------


def test_editing_the_result_or_the_merged_bundle_changes_nothing_else():
    bundle = _accounts()
    bundle["physicalMapping"]["entities"]["Checking"]["indexes"] = [{"fields": ["accountNo"]}]
    original = copy.deepcopy(bundle)
    result = discover_abstractions(bundle)
    before = copy.deepcopy(result.to_json())

    [merged] = result.merge_into(bundle)["conceptualSchema"]["abstractClasses"]
    merged["realizations"][0]["indexes"][0]["fields"].append("edited")
    merged["sharedProperties"][0]["name"] = "edited"
    merged["evidence"]["suppressedBoilerplate"].append("edited")
    assert result.to_json() == before

    result.abstract_classes[0].realizations[0]["indexes"][0]["fields"].append("edited")
    assert bundle == original


def test_merging_the_same_result_twice_changes_nothing():
    bundle = _accounts()
    result = discover_abstractions(bundle)
    once = result.merge_into(bundle)
    assert result.merge_into(once) == once


def test_discovery_on_a_merged_bundle_gives_the_same_answer():
    """The class of the first run became a member of a second one, ``…_2``."""
    bundle = _accounts()
    first = discover_abstractions(bundle)
    merged = first.merge_into(bundle)
    again = discover_abstractions(merged)
    assert len(first.abstract_classes) == 1
    assert again.to_json() == first.to_json()
    assert again.merge_into(merged) == merged


def test_an_abstract_entity_that_is_stored_or_named_by_the_caller_counts():
    entities = [_entity(n, *CORE, abstract=True) for n in ("A", "B")]
    lone = _entity("Lone", "x")
    [stored] = discover_abstractions(_bundle(*entities, lone, A="a", B="b")).abstract_classes
    assert stored.members == ["A", "B"]

    parent = _entity("Account", *CORE, abstract=True)
    keyed = [KeyContainment(child, "Account", 1.0) for child in ("C", "D")]
    [named] = discover_abstractions(
        _bundle(parent, _entity("C", "c"), _entity("D", "d"), lone), key_containment=keyed
    ).abstract_classes
    assert [p["name"] for p in named.shared_properties] == sorted(CORE)


def test_a_merged_bundle_says_that_classes_may_be_missing():
    groups = {p: [f"{p}{i}" for i in range(3)] for p in "abc"}
    bundle = _bundle(*(_entity(f"{p}{n}", *groups[p]) for p in groups for n in "XY"))
    for cap, expected in ((1, True), (512, None)):
        result = discover_abstractions(bundle, options=TaxonomyOptions(max_concepts=cap))
        merged = result.merge_into(bundle)["conceptualSchema"]
        assert merged.get("abstractClassesTruncated") is expected
