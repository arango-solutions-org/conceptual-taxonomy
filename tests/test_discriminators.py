"""Which entities a discriminator's values name, and what that settles (SPEC §4.1, §4.3)."""

from __future__ import annotations

import pytest

from conceptual_taxonomy import Discriminator, KeyContainment, discover_abstractions


def _discover(
    containers: dict[str, str | None],
    values: list[str],
    *,
    container: str = "accounts",
    parent: str | None = None,
    explicit: dict[str, str] | None = None,
    keyed: list[tuple[str, str]] = (),
    key: str = "tableName",
):
    """Entities with nothing in common but an id, so only the discriminator can group them."""
    return discover_abstractions(
        {
            "conceptualSchema": {
                "entities": [
                    {"name": n, "properties": ["id", f"own{i}"]} for i, n in enumerate(containers)
                ]
            },
            "physicalMapping": {"entities": {n: {key: c} for n, c in containers.items() if c}},
        },
        discriminators=[
            Discriminator(container, "kind", values, parent_entity=parent, entities=explicit or {})
        ],
        key_containment=[KeyContainment(child=c, parent=p, ratio=1.0) for c, p in keyed],
    )


def _members(result) -> list[list[str]]:
    return [ac.members for ac in result.abstract_classes if ac.discriminator]


def _in_accounts(*names: str) -> dict[str, str | None]:
    return dict.fromkeys(names, "accounts")


# --- which entities can be named ---------------------------------------------------------


def test_values_do_not_reach_entities_stored_elsewhere():
    """`comment.target_type` says what a comment is about, not what kinds of comment exist."""
    result = _discover(
        {"Comment": "comment", "Customer": "customer", "Product": "product"},
        ["customer", "product"],
        container="comment",
    )
    assert result.abstract_classes == []


def test_an_entity_keyed_on_the_parent_can_be_named_at_any_depth():
    tables = ["Account", "Financial", "Checking", "Savings", "Insurance", "Customer"]
    result = _discover(
        {n: n.lower() for n in tables},
        ["checking", "savings", "insurance", "customer"],
        container="account",
        parent="Account",
        keyed=[
            ("Financial", "Account"),
            ("Insurance", "Account"),
            ("Checking", "Financial"),
            ("Savings", "Financial"),
        ],
    )
    (top,) = [ac for ac in result.abstract_classes if ac.discriminator]
    assert top.members == ["Checking", "Insurance", "Savings"]
    assert top.mechanism == "specialization"
    assert top.evidence["unmatchedDiscriminatorValues"] == ["customer"]
    # `Financial` is a class between the two, so no value is missing for it.
    assert top.evidence["unmatchedSubtypeEntities"] == []


def test_no_value_is_missing_below_an_entity_that_has_one():
    """The parent tells `financial` from `insurance`, and leaves the rest to `Financial`."""
    tables = ["Account", "Financial", "Checking", "Savings", "Insurance", "Odd"]
    result = _discover(
        {n: n.lower() for n in tables},
        ["financial", "insurance"],
        container="account",
        parent="Account",
        keyed=[
            ("Financial", "Account"),
            ("Insurance", "Account"),
            ("Odd", "Account"),
            ("Checking", "Financial"),
            ("Savings", "Financial"),
        ],
    )
    (top,) = [ac for ac in result.abstract_classes if ac.discriminator]
    assert top.members == ["Checking", "Insurance", "Odd", "Savings"]
    assert top.evidence["unmatchedSubtypeEntities"] == ["Odd"]


def test_an_entity_the_caller_names_is_not_second_guessed():
    explicit = {"C": "Customer", "P": "Product"}
    result = _discover({"Customer": "elsewhere", "Product": None}, ["C", "P"], explicit=explicit)
    assert _members(result) == [["Customer", "Product"]]


# --- how names are compared --------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "entity"),
    [
        ("checking", "CheckingAccount"),
        ("CHECKING", "CheckingAccount"),
        ("checking_account", "Checking"),
        ("money_market", "MoneyMarketAccount"),
        ("moneymarket", "MoneyMarketAccount"),
        ("MoneyMarket", "money_market_account"),
    ],
)
def test_a_value_names_an_entity_by_whole_words(value, entity):
    result = _discover(_in_accounts(entity, "Other"), [value, "other"])
    assert _members(result) == [sorted([entity, "Other"])]


@pytest.mark.parametrize("value", ["C", "check", "", " ", "--", "account"])
def test_part_of_a_word_names_nothing(value):
    result = _discover(_in_accounts("CheckingAccount", "Other"), [value, "other"])
    assert _members(result) == []


@pytest.mark.parametrize("values", [["savings", "savings_plus"], ["savings_plus", "savings"]])
def test_an_entity_answers_to_the_closest_value_only(values):
    result = _discover(_in_accounts("Savings", "Checking"), [*values, "checking"])
    (top,) = result.abstract_classes
    assert top.members == ["Checking", "Savings"]
    assert top.evidence["unmatchedDiscriminatorValues"] == ["savings_plus"]


# --- disjoint and complete ---------------------------------------------------------------


def _constraints(result) -> tuple[bool | None, bool | None]:
    (top,) = [ac for ac in result.abstract_classes if ac.discriminator]
    return top.disjoint, top.complete


def test_one_value_per_row_settles_both_constraints():
    assert _constraints(_discover(_in_accounts("A", "B"), ["a", "b"])) == (True, True)


def test_a_value_without_an_entity_leaves_completeness_open():
    """Rows with that value belong to no known subclass. Whether there are any is not known."""
    assert _constraints(_discover(_in_accounts("A", "B"), ["a", "b", "c"])) == (True, None)


def test_nothing_is_settled_for_entities_that_may_not_be_the_containers_rows():
    assert _constraints(_discover({"A": None, "B": None}, ["a", "b"])) == (None, None)


def test_an_explicit_mapping_says_they_are_the_containers_rows():
    result = _discover({"A": None, "B": None}, ["1", "2"], explicit={"1": "A", "2": "B"})
    assert _constraints(result) == (True, True)


# --- where the container is named --------------------------------------------------------


@pytest.mark.parametrize("key", ["collectionName", "tableName", "table"])
def test_every_dialects_container_key_is_read(key):
    result = _discover(_in_accounts("A", "B", "Odd"), ["a", "b"], key=key)
    (top,) = result.abstract_classes
    assert top.evidence["unmatchedSubtypeEntities"] == ["Odd"]
