"""A declared parent is never lost to a guessed one, and what loses is reported (SPEC §6)."""

from __future__ import annotations

import random

from conceptual_taxonomy import Discriminator, KeyContainment, discover_abstractions

ADDRESS = "street city zip"
PARTIES = {
    "Customer": f"{ADDRESS} segment",
    "Supplier": f"{ADDRESS} terms",
    "Employee": "hired",
    "Partner": "tier",
}


def _discover(entities: dict[str, str], keyed: dict[str, list[str]], **kwargs):
    return discover_abstractions(
        {
            "conceptualSchema": {
                "entities": [{"name": n, "properties": p.split()} for n, p in entities.items()]
            }
        },
        key_containment=[
            KeyContainment(child, parent, 1.0) for parent in keyed for child in keyed[parent]
        ],
        **kwargs,
    )


def _path(result, name: str) -> list[str]:
    above = {e.sub_class: e.super_class for e in result.subclass_edges}
    assert len(above) == len(result.subclass_edges)  # one parent each
    path = []
    while name in above:
        name = above[name]
        assert name not in path
        path.append(name)
    return path


def _rejected(result) -> dict[str, list[dict[str, str]]]:
    return {
        ac.conceptual_class: ac.evidence["rejectedParents"]
        for ac in result.abstract_classes
        if "rejectedParents" in ac.evidence
    }


def test_a_guess_that_crosses_a_declared_parent_does_not_take_its_children():
    """Three address columns make a class of two parties and a warehouse. It used to win."""
    entities = {"Party": "name", **PARTIES, "Warehouse": f"{ADDRESS} code", "Color": "hex"}
    result = _discover(entities, {"Party": list(PARTIES)})
    classes = {tuple(ac.members): ac.conceptual_class for ac in result.abstract_classes}
    crossing = classes["Customer", "Supplier", "Warehouse"]
    within = classes["Customer", "Supplier"]

    assert _path(result, "Employee") == _path(result, "Partner") == ["Party"]
    # A guess below the declared parent is still the closer one.
    assert _path(result, "Customer") == _path(result, "Supplier") == [within, "Party"]
    assert _path(result, "Warehouse") == [crossing]
    assert _rejected(result) == {"Party": [{"subClass": within, "superClass": crossing}]}


def test_a_leaf_can_be_placed_directly_under_the_declared_parent():
    entities = {
        "Party": "name",
        **{n: "x" + n for n in ("B", "C", "D")},
        "A": ADDRESS,
        "Depot": f"{ADDRESS} code",
        "Color": "hex",
    }
    result = _discover(entities, {"Party": ["A", "B", "C", "D"]})
    [guess] = [ac for ac in result.abstract_classes if ac.members == ["A", "Depot"]]
    assert _path(result, "A") == ["Party"]
    assert guess.sub_classes == ["Depot"]
    assert _rejected(result) == {"Party": [{"subClass": "A", "superClass": guess.conceptual_class}]}


def test_the_closest_declared_parent_wins_over_a_farther_one():
    entities = {n: "own" + n for n in ("Root", "Mid", "A", "B", "C")}
    result = _discover(entities, {"Root": ["Mid", "A", "B", "C"], "Mid": ["A", "B"]})
    assert _path(result, "A") == ["Mid", "Root"]
    assert _path(result, "C") == ["Root"]
    assert _rejected(result) == {}


def test_of_two_declared_parents_the_loser_is_reported():
    entities = {n: "own" + n for n in ("Person", "Payee", "A", "B", "C", "D")}
    result = _discover(entities, {"Person": ["A", "B", "C"], "Payee": ["C", "D"]})
    assert _path(result, "C") == ["Payee"]  # fewest members
    assert _rejected(result) == {"Payee": [{"subClass": "C", "superClass": "Person"}]}


def test_what_is_above_the_loser_is_not_reported_as_well():
    entities = {n: "own" + n for n in ("Root", "Mid", "Payee", "A", "B", "C", "D", "E")}
    keyed = {"Root": ["Mid", "A", "B", "C", "E"], "Mid": ["A", "B", "C"], "Payee": ["C", "D"]}
    result = _discover(entities, keyed)
    assert _path(result, "C") == ["Payee"]
    assert _rejected(result) == {"Payee": [{"subClass": "C", "superClass": "Mid"}]}


def test_shared_keys_go_before_a_discriminator_even_with_more_members():
    entities = {n: "own" + n for n in ("Person", "A", "B", "C", "D")}
    disc = Discriminator("t", "kind", ["c", "d"], entities={"c": "C", "d": "D"})
    result = _discover(entities, {"Person": ["A", "B", "C"]}, discriminators=[disc])
    [by_kind] = [ac for ac in result.abstract_classes if ac.mechanism == "discriminator"]
    assert _path(result, "C") == ["Person"]
    assert _path(result, "D") == [by_kind.conceptual_class]
    assert _rejected(result) == {
        "Person": [{"subClass": "C", "superClass": by_kind.conceptual_class}]
    }


def test_overlapping_guesses_alone_are_not_a_conflict():
    entities = {"A": "p q r", "B": "p q r x y z", "C": "x y z", "Color": "hex"}
    result = _discover(entities, {})
    assert len(result.abstract_classes) == 2
    assert _rejected(result) == {}


def test_no_declared_link_is_lost_unreported_in_random_schemas():
    for seed in range(200):
        r = random.Random(seed)
        names = [f"E{i}" for i in range(r.randint(6, 12))]
        columns = [f"c{i}" for i in range(16)]
        entities = {n: " ".join(r.sample(columns, r.randint(3, 8))) for n in names}
        keyed = {p: r.sample(names[2:], r.randint(2, 4)) for p in names[: r.randint(1, 2)]}
        result = _discover(entities, keyed)
        lost = {
            (item["subClass"], item["superClass"])
            for items in _rejected(result).values()
            for item in items
        }
        for parent, children in keyed.items():
            for child in children:
                path = _path(result, child)
                if len(keyed) == 1:
                    assert parent in path, seed
                assert parent in path or any((n, parent) in lost for n in [child, *path]), seed
