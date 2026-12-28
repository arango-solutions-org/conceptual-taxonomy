"""What happens when a schema has more concepts than ``max_concepts`` (SPEC §4.2, §6)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tracemalloc

import pytest

from conceptual_taxonomy import TaxonomyOptions, concepts, discover_abstractions


def _bundle(entities: dict[str, frozenset[str]]) -> dict:
    return {
        "conceptualSchema": {
            "entities": [{"name": n, "properties": sorted(p)} for n, p in entities.items()]
        }
    }


def _crowded(size: int = 12) -> dict[str, frozenset[str]]:
    """Entities that each miss a different one of ``size`` properties. Any two or more that
    still share three are a concept: with twelve, far more than the default cap."""
    names = [f"p{i:02}" for i in range(size)]
    return {f"No{n.title()}": frozenset(names) - {n} for n in names}


def _discover(entities: dict[str, frozenset[str]], **options: int):
    return discover_abstractions(_bundle(entities), options=TaxonomyOptions(**options))


def test_reaching_the_cap_is_reported():
    result = _discover(_crowded())
    assert len(result.abstract_classes) == TaxonomyOptions().max_concepts
    assert result.truncated is True
    assert result.to_json()["truncated"] is True


def test_an_answer_that_fits_is_not_marked():
    # Every choice of two, three, four or five of the eight.
    everything = 28 + 56 + 70 + 56
    result = _discover(_crowded(8), max_concepts=everything)
    assert len(result.abstract_classes) == everything
    assert result.truncated is False
    assert "truncated" not in result.to_json()


def test_the_most_general_concepts_are_kept():
    # 220 groups of nine and 66 of ten, but ten share only two properties.
    sizes = {len(c.extent) for c in concepts(_crowded(), max_concepts=220)}
    assert sizes == {9}


def test_the_order_of_entities_does_not_decide_what_is_dropped():
    crowded = _crowded()
    backwards = dict(reversed(crowded.items()))
    assert _discover(backwards).to_json() == _discover(crowded).to_json()


def test_separate_processes_drop_the_same_concepts():
    """Python orders a set of strings differently in each process, so one process repeating
    itself proves nothing."""
    script = (
        "import json, sys; from conceptual_taxonomy import discover_abstractions as d; "
        "print(json.dumps(d(json.load(sys.stdin)).to_json()))"
    )
    outputs = {
        subprocess.run(
            [sys.executable, "-c", script],
            input=json.dumps(_bundle(_crowded())),
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    assert len(outputs) == 1


@pytest.mark.parametrize("unrelated", [0, 600])
def test_entities_that_share_nothing_do_not_use_up_the_cap(unrelated):
    """Each used to count, so a schema with 512 different tables lost nearly every class."""
    entities = {
        f"{kind}{i}": frozenset({f"{kind}A", f"{kind}B", f"{kind}C", f"own{kind}{i}"})
        for kind in ("Car", "Boat", "Plane")
        for i in range(3)
    }
    entities |= {f"T{i}": frozenset({f"x{i}", f"y{i}", f"z{i}"}) for i in range(unrelated)}
    result = _discover(entities)
    assert [ac.members for ac in result.abstract_classes] == [
        [f"{kind}{i}" for i in range(3)] for kind in ("Boat", "Car", "Plane")
    ]
    assert result.truncated is False


def test_a_cap_below_zero_is_zero():
    assert concepts(_crowded(), max_concepts=-1) == []


def test_properties_of_one_entity_cost_next_to_nothing():
    """Most columns of a real schema are in one table only. They cannot be shared, and
    carrying them through the search took 58 MB here."""
    entities = {
        f"T{i}": frozenset({"a", "b", "c", *(f"own{i}_{j}" for j in range(100))})
        for i in range(200)
    }
    tracemalloc.start()
    try:
        found = concepts(entities)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert [(len(c.extent), c.intent) for c in found] == [(200, frozenset("abc"))]
    assert peak < 15_000_000


def test_an_entity_alone_is_a_concept_when_the_floor_allows_it():
    """Then its own properties do matter, and none may be left out."""
    entities = {"A": frozenset("abcx"), "B": frozenset("abcy")}
    found = {c.extent: c.intent for c in concepts(entities, min_extent=1)}
    assert found == {
        frozenset("AB"): frozenset("abc"),
        frozenset("A"): entities["A"],
        frozenset("B"): entities["B"],
    }
