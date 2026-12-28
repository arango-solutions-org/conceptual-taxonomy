"""Several signals about one parent make one class (SPEC §4.3, §6)."""

from __future__ import annotations

from test_layout_invariance import ALL_FOUR, DATA, _build_inputs

from conceptual_taxonomy import Discriminator, KeyContainment, discover_abstractions

SPECIALIZATION = "7-sql-specialization"


def _run(*, without_value: str | None = None, without_key: str | None = None) -> dict:
    """The specialization encoding, with one subtype unknown to one of the two signals."""
    bundle, discs, containment, measurements = _build_inputs(DATA["encodings"][SPECIALIZATION])
    discs[0].values = [v for v in discs[0].values if v != without_value]
    return discover_abstractions(
        bundle,
        discriminators=discs,
        key_containment=[c for c in containment if c.child != without_key],
        measurements=measurements,
    ).to_json()


def _vehicles(*discriminators: tuple[str, list[str]], keyed: tuple[str, ...] = ()):
    names = ["Vehicle", "Car", "Truck", "Van"]
    return discover_abstractions(
        {
            "conceptualSchema": {
                "entities": [{"name": n, "properties": ["id", f"{n}Field"]} for n in names]
            },
            "physicalMapping": {"entities": {n: {"tableName": "vehicle"} for n in names}},
        },
        discriminators=[
            Discriminator("vehicle", field, values, parent_entity="Vehicle")
            for field, values in discriminators
        ],
        key_containment=[KeyContainment(child=c, parent="Vehicle", ratio=1.0) for c in keyed],
    )


def test_a_subtype_without_a_value_changes_only_what_is_said_about_the_value():
    complete, partial = _run(), _run(without_value="savings")
    assert partial["subClassOf"] == complete["subClassOf"]

    top = next(c for c in partial["abstractClasses"] if set(c["members"]) == ALL_FOUR)
    assert top["mechanism"] == "specialization"
    assert top["evidence"].pop("unmatchedSubtypeEntities") == ["SavingsAccount"]
    assert "savings" not in top.pop("discriminator")["values"]

    top = next(c for c in complete["abstractClasses"] if set(c["members"]) == ALL_FOUR)
    assert top["evidence"].pop("unmatchedSubtypeEntities") == []
    top.pop("discriminator")
    assert partial == complete


def test_a_subtype_without_a_key_does_not_split_the_parent():
    """It is stored apart and not keyed, so nothing ties it to the parent: a value is left over."""
    result = _run(without_key="SavingsAccount")
    names = [c["conceptualClass"] for c in result["abstractClasses"]]
    assert names.count("Account") == 1
    top = next(c for c in result["abstractClasses"] if c["conceptualClass"] == "Account")
    assert "SavingsAccount" not in top["members"]
    assert top["evidence"]["unmatchedDiscriminatorValues"] == ["savings"]


def test_members_are_those_either_signal_found():
    result = _vehicles(("kind", ["car", "truck"]), keyed=("Truck", "Van"))
    (vehicle,) = result.abstract_classes
    assert vehicle.members == ["Car", "Truck", "Van"]
    assert vehicle.mechanism == "specialization"
    assert vehicle.evidence["unmatchedSubtypeEntities"] == ["Van"]
    assert {(e.sub_class, e.super_class) for e in result.subclass_edges} == {
        ("Car", "Vehicle"),
        ("Truck", "Vehicle"),
        ("Van", "Vehicle"),
    }


def test_two_discriminators_are_both_reported_and_are_not_a_specialization():
    result = _vehicles(("size", ["truck", "van", "bus"]), ("kind", ["car", "truck", "van"]))
    (vehicle,) = result.abstract_classes
    assert vehicle.members == ["Car", "Truck", "Van"]
    assert vehicle.mechanism == "discriminator"
    assert vehicle.discriminator["field"] == "kind"
    assert [d["field"] for d in vehicle.evidence["otherDiscriminators"]] == ["size"]
    # `Car` has no size, but it has a kind.
    assert vehicle.evidence["unmatchedDiscriminatorValues"] == ["bus"]
    assert vehicle.evidence["unmatchedSubtypeEntities"] == []


def test_two_discriminators_with_the_same_members_keep_the_first():
    values = ["car", "truck", "van"]
    (vehicle,) = _vehicles(("kind", values), ("category", values)).abstract_classes
    assert vehicle.mechanism == "discriminator"
    assert vehicle.discriminator["field"] == "kind"
