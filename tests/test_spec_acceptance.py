"""Output against the expected answer, and the rules of ``docs/SPEC.md`` one at a time.

``test_layout_invariance.py`` checks that the eight encodings agree with each other. They could
agree and all be wrong, so this file compares each with the answer written in the fixture, then
covers the rules that no encoding exercises: overlapping and partial specializations, values and
entities with no counterpart, and the thresholds.
"""

from __future__ import annotations

import pytest
from test_layout_invariance import DATA, ENCODINGS, FINANCIAL_THREE, _build_inputs

from conceptual_taxonomy import (
    Discriminator,
    KeyContainment,
    SpecializationMeasurement,
    TaxonomyOptions,
    concepts,
    discover_abstractions,
)

EXPECTED = DATA["expected"]
SUBTYPES = ["CheckingAccount", "MortgageAccount", "SavingsAccount"]


def _financial_namer(members, intent, context):
    """The expected answer uses the name only mechanism 4.4 can supply."""
    return "FinancialAccount" if set(members) == FINANCIAL_THREE else None


def _named_run(key: str):
    bundle, discs, containment, measurements = _build_inputs(DATA["encodings"][key])
    return discover_abstractions(
        bundle,
        discriminators=discs,
        key_containment=containment,
        measurements=measurements,
        namer=_financial_namer,
    )


def _bundle(entities: dict[str, str], physical: dict | None = None) -> dict:
    return {
        "conceptualSchema": {
            "entities": [{"name": n, "properties": p.split()} for n, p in entities.items()]
        },
        "physicalMapping": {"entities": physical or {}},
    }


def _specialization(**measured: int):
    """A parent table with three subtype tables, and the overlap counts given."""
    return discover_abstractions(
        _bundle(
            {
                "Account": "accountId name balance",
                "CheckingAccount": "accountId overdraftLimit",
                "MortgageAccount": "accountId principal",
                "SavingsAccount": "accountId apy",
            }
        ),
        key_containment=[KeyContainment(child=c, parent="Account", ratio=1.0) for c in SUBTYPES],
        measurements=[SpecializationMeasurement(parent="Account", **measured)],
    ).abstract_classes[0]


# --- the expected answer -----------------------------------------------------------------


@pytest.mark.parametrize("key", ENCODINGS)
def test_subclass_edges_are_the_expected_ones(key):
    got = {(e.sub_class, e.super_class) for e in _named_run(key).subclass_edges}
    assert got == {(e["subClass"], e["superClass"]) for e in EXPECTED["subClassOf"]}


@pytest.mark.parametrize("key", ENCODINGS)
def test_classes_are_the_expected_ones(key):
    got = {ac.conceptual_class: ac.to_json() for ac in _named_run(key).abstract_classes}
    assert set(got) == {e["conceptualClass"] for e in EXPECTED["abstractClasses"]}

    def coverage(properties):
        return {p["name"]: (set(p.get("presentOn", [])), p["coverage"]) for p in properties}

    for expected in EXPECTED["abstractClasses"]:
        actual = got[expected["conceptualClass"]]
        assert set(actual["subClasses"]) == set(expected["subClasses"])
        for field in ("sharedProperties", "partialProperties"):
            assert coverage(actual[field]) == coverage(expected[field])
        for name, value in expected["evidence"].items():
            assert actual["evidence"][name] == value


@pytest.mark.parametrize("key", ENCODINGS)
def test_layout_specific_fields_are_the_expected_ones(key):
    """The fields each encoding is allowed to answer differently (``expectedOverrides``)."""
    got = {ac.conceptual_class: ac.to_json() for ac in _named_run(key).abstract_classes}
    for name, overrides in DATA["encodings"][key]["expectedOverrides"].items():
        if name.startswith("$") or not isinstance(overrides, dict):
            continue
        for field, value in overrides.items():
            if field.startswith("$"):
                continue
            if field == "evidenceExtra":
                assert value.items() <= got[name]["evidence"].items()
            elif field == "realizations":
                assert {r["entity"]: r for r in got[name][field]} == {r["entity"]: r for r in value}
            else:
                assert got[name].get(field) == value, field


# --- §4.3.1 disjointness and completeness ------------------------------------------------


def test_a_parent_row_in_no_subtype_makes_it_incomplete():
    top = _specialization(
        parent_keys_in_multiple_children=0, parent_keys_in_no_child=3, parent_key_count=100
    )
    assert top.disjoint is True
    assert top.complete is False
    assert top.uncovered_fraction == 0.03


def test_a_parent_row_in_two_subtypes_makes_it_overlapping():
    top = _specialization(parent_keys_in_multiple_children=1, parent_keys_in_no_child=0)
    assert top.disjoint is False
    assert top.complete is True


def test_each_constraint_is_none_when_only_the_other_was_measured():
    assert _specialization(parent_keys_in_no_child=0).disjoint is None
    assert _specialization(parent_keys_in_multiple_children=0).complete is None


# --- §4.3 reconciliation and thresholds --------------------------------------------------


def test_a_value_and_an_entity_without_a_counterpart_are_both_reported():
    names = ["CheckingAccount", "MortgageAccount", "OddAccount"]
    result = discover_abstractions(
        _bundle(
            {n: f"accountId name balance p{i}" for i, n in enumerate(names)},
            {n: {"style": "LABEL", "table": "accounts"} for n in names},
        ),
        discriminators=[
            Discriminator("accounts", "account_type", ["checking", "mortgage", "savings"])
        ],
    )
    top = next(ac for ac in result.abstract_classes if ac.discriminator)
    assert top.evidence["unmatchedDiscriminatorValues"] == ["savings"]
    assert top.evidence["unmatchedSubtypeEntities"] == ["OddAccount"]


@pytest.mark.parametrize(("ratio", "found"), [(0.89, False), (0.9, True)])
def test_key_containment_needs_nearly_every_key(ratio, found):
    result = discover_abstractions(
        _bundle({"P": "id a", "X": "id x", "Y": "id y"}),
        key_containment=[KeyContainment(child=c, parent="P", ratio=ratio) for c in ("X", "Y")],
    )
    assert bool(result.abstract_classes) is found


# --- §4.2 boilerplate and concept analysis -----------------------------------------------


@pytest.mark.parametrize(("carriers", "suppressed"), [(9, False), (10, True)])
def test_boilerplate_is_on_more_than_nine_tenths_of_entities(carriers, suppressed):
    """At exactly the default fraction a property is still a real one."""
    entities = {f"T{i}": f"own{i}" + (" common" if i < carriers else "") for i in range(10)}
    assert discover_abstractions(_bundle(entities)).suppressed_boilerplate == (
        ["common"] if suppressed else []
    )


def _overlapping_entities() -> dict[str, frozenset[str]]:
    """Six entities, each missing one of six properties, so every group of them is a concept."""
    names = "abcdef"
    return {f"No{x.upper()}": frozenset(names) - {x} for x in names}


def test_the_default_cap_does_not_lose_concepts_from_a_small_schema():
    entities = _overlapping_entities()
    bundle = _bundle({n: " ".join(sorted(p)) for n, p in entities.items()})
    options = TaxonomyOptions(min_abstraction_intent=1)
    # Every choice of two to five entities shares exactly what none of them is missing.
    assert len(discover_abstractions(bundle, options=options).abstract_classes) == 15 + 20 + 15 + 6


def test_concepts_are_ordered_most_general_first():
    found = concepts(_overlapping_entities(), min_intent=1)
    keys = [(-len(c.extent), sorted(c.extent)) for c in found]
    assert keys == sorted(keys)
    assert len(keys) > 1


# --- §5.1 proposals ----------------------------------------------------------------------


@pytest.mark.parametrize("key", ENCODINGS)
def test_every_proposal_can_be_arbitrated(key):
    result = _named_run(key)
    assert result.subclass_edges
    for proposal in [*result.abstract_classes, *result.subclass_edges]:
        assert 0 < proposal.confidence <= 1
        assert proposal.mechanism
        assert proposal.source


def test_merge_repeats_neither_an_entity_nor_an_edge_already_there():
    bundle, discs, containment, _ = _build_inputs(DATA["encodings"]["2-sql-class-table"])
    present = {"subClass": "InsuranceAccount", "superClass": "Account", "source": "curated"}
    bundle["conceptualSchema"]["subClassOfProposals"] = [present]

    merged = discover_abstractions(
        bundle, discriminators=discs, key_containment=containment
    ).merge_into(bundle)["conceptualSchema"]

    assert [e["name"] for e in merged["entities"]].count("Account") == 1
    assert [
        p
        for p in merged["subClassOfProposals"]
        if (p["subClass"], p["superClass"]) == ("InsuranceAccount", "Account")
    ] == [present]


@pytest.mark.xfail(strict=True, reason="SPEC §6, 'Not met yet': no precedence between parents")
def test_a_declared_child_keeps_its_path_to_the_declared_parent():
    """Three address columns make a class of two parties and a warehouse, and it wins."""
    address = ["street", "city", "zip"]
    parties = {
        "Customer": address,
        "Supplier": address,
        "Employee": ["hired"],
        "Partner": ["tier"],
    }
    entities = {"Party": ["name"], **parties, "Warehouse": address, "Color": ["hex"]}
    result = discover_abstractions(
        {
            "conceptualSchema": {
                "entities": [{"name": n, "properties": [*p]} for n, p in entities.items()]
            }
        },
        key_containment=[KeyContainment(child, "Party", 1.0) for child in parties],
    )
    above = {e.sub_class: e.super_class for e in result.subclass_edges}
    for child in parties:
        name = child
        while name in above:
            name = above[name]
            if name == "Party":
                break
        assert name == "Party", child
