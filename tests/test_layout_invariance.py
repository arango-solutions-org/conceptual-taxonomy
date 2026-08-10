"""The headline test: eight physical encodings, one conceptual answer.

Structure is compared, not names. A synthesized intermediate class cannot be named
deterministically — `MortgageAccount`, `CheckingAccount`, `SavingsAccount` all share the
head noun `Account`, so the middle layer gets a structural placeholder until mechanism 4.4
renames it. What must be identical across encodings is the *shape*: which entities group
together, how the groups nest, and which properties are shared vs. partial.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conceptual_taxonomy import Discriminator, KeyContainment, discover_abstractions
from conceptual_taxonomy.types import SpecializationMeasurement

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "account-taxonomy.json"
DATA = json.loads(FIXTURES.read_text(encoding="utf-8"))

SHARED_ENTITIES = {
    "Customer": ["customerId", "fullName", "email", "createdAt", "updatedAt"],
    "Transaction": ["transactionId", "amount", "postedAt", "createdAt", "updatedAt"],
}
ACCOUNT_ENTITIES = {
    "MortgageAccount",
    "CheckingAccount",
    "SavingsAccount",
    "InsuranceAccount",
}


def _build_inputs(encoding: dict) -> tuple[dict, list, list, list]:
    """Splice the shared entities and relationships into an encoding's bundle."""
    raw = encoding["input"]
    bundle = json.loads(json.dumps(raw["bundle"]))
    entities = bundle["conceptualSchema"]["entities"]
    for name, props in SHARED_ENTITIES.items():
        entities.append({"name": name, "properties": props})

    rels = bundle["conceptualSchema"].setdefault("relationships", [])
    for entity in list(entities):
        if entity["name"] in ACCOUNT_ENTITIES:
            rels.append(
                {"type": "HAS_CUSTOMER", "fromEntity": entity["name"], "toEntity": "Customer"}
            )
            rels.append(
                {
                    "type": "HAS_TRANSACTION",
                    "fromEntity": entity["name"],
                    "toEntity": "Transaction",
                }
            )

    discs = [
        Discriminator(
            container=d["container"],
            field=d["field"],
            values=d["values"],
            parent_entity=d.get("parentEntity"),
        )
        for d in raw.get("discriminators", [])
    ]

    containment, measurements = [], []
    for item in raw.get("keyContainment", []):
        if "child" in item:
            containment.append(
                KeyContainment(child=item["child"], parent=item["parent"], ratio=item["ratio"])
            )
        elif "parentKeysInMultipleChildren" in item:
            measurements.append(
                SpecializationMeasurement(
                    parent="Account",
                    parent_keys_in_multiple_children=item["parentKeysInMultipleChildren"],
                    parent_keys_in_no_child=item["parentKeysInNoChild"],
                )
            )
    return bundle, discs, containment, measurements


def _run(encoding: dict):
    bundle, discs, containment, measurements = _build_inputs(encoding)
    return discover_abstractions(
        bundle,
        discriminators=discs,
        key_containment=containment,
        measurements=measurements,
    )


def _shape(result) -> dict:
    """Name-independent structure: groups keyed by their member sets."""
    return {
        frozenset(ac.members): {
            "shared": tuple(p["name"] for p in ac.shared_properties),
            "partial": tuple((p["name"], tuple(p["presentOn"])) for p in ac.partial_properties),
            "subGroups": frozenset(
                frozenset(other.members)
                for other in result.abstract_classes
                if other.members != ac.members and set(other.members) < set(ac.members)
            ),
        }
        for ac in result.abstract_classes
    }


ENCODINGS = sorted(DATA["encodings"])
ALL_FOUR = frozenset(ACCOUNT_ENTITIES)
FINANCIAL_THREE = frozenset({"MortgageAccount", "CheckingAccount", "SavingsAccount"})


@pytest.mark.parametrize("key", ENCODINGS)
def test_finds_both_levels(key):
    """Every encoding yields the two-level hierarchy, including the middle layer."""
    result = _run(DATA["encodings"][key])
    extents = {frozenset(ac.members) for ac in result.abstract_classes}
    assert ALL_FOUR in extents, f"{key}: no class over all four account types"
    assert FINANCIAL_THREE in extents, (
        f"{key}: middle layer missing — this is the failure the over-aggressive "
        f"suppression rule caused (see fixtures/README.md)"
    )


@pytest.mark.parametrize("key", ENCODINGS)
def test_shape_matches_first_encoding(key):
    """All eight encodings agree on structure, shared properties, and partial properties."""
    baseline = _shape(_run(DATA["encodings"][ENCODINGS[0]]))
    assert _shape(_run(DATA["encodings"][key])) == baseline, f"{key} diverges from {ENCODINGS[0]}"


@pytest.mark.parametrize("key", ENCODINGS)
def test_aggregate_soundness(key):
    """`balance` is safe to sum across all accounts; `monthlyPayment` is not."""
    result = _run(DATA["encodings"][key])
    top = next(ac for ac in result.abstract_classes if frozenset(ac.members) == ALL_FOUR)

    assert "balance" in {p["name"] for p in top.shared_properties}
    partial = {p["name"]: p for p in top.partial_properties}
    assert partial["monthlyPayment"]["presentOn"] == ["MortgageAccount"]
    assert partial["monthlyPayment"]["coverage"] == 0.25
    assert "monthlyPayment" not in {p["name"] for p in top.shared_properties}


@pytest.mark.parametrize("key", ENCODINGS)
def test_boilerplate_suppressed(key):
    result = _run(DATA["encodings"][key])
    for ac in result.abstract_classes:
        names = {p["name"] for p in ac.shared_properties}
        assert not names & {"createdAt", "updatedAt"}, (
            f"{key}: boilerplate leaked into {ac.conceptual_class}"
        )


@pytest.mark.parametrize("key", ENCODINGS)
def test_discriminator_is_not_a_property(key):
    """A type tag is structure, not an attribute."""
    result = _run(DATA["encodings"][key])
    for ac in result.abstract_classes:
        names = {p["name"] for p in ac.shared_properties}
        assert not names & {"accountType", "type", "account_type"}


def test_no_competing_parent_in_specialization():
    """Encoding #7: exactly one class over all four types, and it is the real table."""
    result = _run(DATA["encodings"]["7-sql-specialization"])
    tops = [ac for ac in result.abstract_classes if frozenset(ac.members) == ALL_FOUR]
    assert len(tops) == 1
    assert tops[0].conceptual_class == "Account"
    assert tops[0].synthesized is False
    assert tops[0].mechanism == "specialization"


def test_synthesized_flag():
    """True only where no physical container backs the class as a whole."""
    expectations = {
        "1-sql-single-table": False,
        "2-sql-class-table": False,
        "3-sql-concrete-table": True,
        "4-arango-discriminated-collection": False,
        "5-arango-sibling-collections": True,
        "6-arango-key-subset": False,
        "7-sql-specialization": False,
        "8-arango-specialization": False,
    }
    for key, expected in expectations.items():
        result = _run(DATA["encodings"][key])
        top = next(ac for ac in result.abstract_classes if frozenset(ac.members) == ALL_FOUR)
        assert top.synthesized is expected, key


def test_constraints_never_guessed():
    """Measured where determinable, null where not — never False by default."""
    concrete = _run(DATA["encodings"]["3-sql-concrete-table"])
    top = next(ac for ac in concrete.abstract_classes if frozenset(ac.members) == ALL_FOUR)
    assert top.disjoint is None and top.complete is None

    spec = _run(DATA["encodings"]["7-sql-specialization"])
    top = next(ac for ac in spec.abstract_classes if frozenset(ac.members) == ALL_FOUR)
    assert top.disjoint is True and top.complete is True


def test_no_contrast_schema_still_finds_the_taxonomy():
    """Regression for the 0.1.0 bug: a schema that is *only* the taxonomy.

    Every shared property sits on 100% of entities, so frequency cannot tell the shared
    property core apart from audit boilerplate. 0.1.0 stripped it before concept analysis
    and returned nothing at all.
    """
    fixture = DATA["noContrastFixture"]
    expected = fixture["expected"]
    result = discover_abstractions(fixture["bundle"])

    assert len(result.abstract_classes) == expected["classes"]

    top = next(ac for ac in result.abstract_classes if ac.members == expected["topMembers"])
    assert [p["name"] for p in top.shared_properties] == expected["topShared"]
    assert top.evidence.get("lowContrast") is expected["lowContrast"]

    assert any(ac.members == expected["middleMembers"] for ac in result.abstract_classes)


def test_no_contrast_still_separates_shared_from_partial():
    """The aggregate-safety guarantee must survive the degenerate case."""
    result = discover_abstractions(DATA["noContrastFixture"]["bundle"])
    top = next(ac for ac in result.abstract_classes if len(ac.members) == 4)

    assert "balance" in {p["name"] for p in top.shared_properties}
    partial = {p["name"]: p for p in top.partial_properties}
    assert partial["monthlyPayment"]["presentOn"] == ["MortgageAccount"]


def test_low_contrast_lowers_confidence():
    """A proposal made without contrast to judge against is worth less."""
    with_contrast = _run(DATA["encodings"]["3-sql-concrete-table"])
    without = discover_abstractions(DATA["noContrastFixture"]["bundle"])

    top_with = next(ac for ac in with_contrast.abstract_classes if len(ac.members) == 4)
    top_without = next(ac for ac in without.abstract_classes if len(ac.members) == 4)
    assert top_without.confidence < top_with.confidence


def test_negative_fixture_produces_nothing():
    """Entities sharing only schema-wide boilerplate must not grow a parent class."""
    result = discover_abstractions(DATA["negativeFixture"]["bundle"])
    assert result.abstract_classes == []
    assert result.subclass_edges == []


def test_namer_can_rename_the_middle_layer():
    """Mechanism 4.4: the LLM hook supplies `FinancialAccount`, which morphology cannot."""

    def namer(members, intent, context):
        return "FinancialAccount" if set(members) == set(FINANCIAL_THREE) else None

    encoding = DATA["encodings"]["3-sql-concrete-table"]
    bundle, discs, containment, _ = _build_inputs(encoding)

    without = _run(encoding)
    with_namer = discover_abstractions(
        bundle, discriminators=discs, key_containment=containment, namer=namer
    )

    assert "FinancialAccount" not in {ac.conceptual_class for ac in without.abstract_classes}
    assert "FinancialAccount" in {ac.conceptual_class for ac in with_namer.abstract_classes}


@pytest.mark.parametrize("key", ENCODINGS)
def test_placeholder_names_do_not_leak_the_layout(key):
    """The deterministic placeholder must be the same regardless of physical encoding."""
    baseline = {
        ac.conceptual_class for ac in _run(DATA["encodings"][ENCODINGS[0]]).abstract_classes
    }
    assert {ac.conceptual_class for ac in _run(DATA["encodings"][key]).abstract_classes} == baseline


def test_deterministic_under_entity_reordering():
    encoding = DATA["encodings"]["3-sql-concrete-table"]
    first = _run(encoding).to_json()
    shuffled = json.loads(json.dumps(encoding))
    shuffled["input"]["bundle"]["conceptualSchema"]["entities"].reverse()
    assert _run(shuffled).to_json() == first


def test_merge_is_additive():
    bundle, discs, containment, _ = _build_inputs(DATA["encodings"]["3-sql-concrete-table"])
    bundle["conceptualSchema"]["subClassOfProposals"] = [
        {"subClass": "Pre", "superClass": "Existing"}
    ]
    before = len(bundle["conceptualSchema"]["entities"])
    merged = discover_abstractions(
        bundle, discriminators=discs, key_containment=containment
    ).merge_into(bundle)

    assert len(bundle["conceptualSchema"]["entities"]) == before  # input untouched
    assert {"subClass": "Pre", "superClass": "Existing"} in merged["conceptualSchema"][
        "subClassOfProposals"
    ]
    assert len(merged["conceptualSchema"]["entities"]) > before
