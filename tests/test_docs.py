"""What the documents say about the code, where it can be checked."""

from __future__ import annotations

import dataclasses
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conceptual_taxonomy import TaxonomyOptions

ROOT = Path(__file__).resolve().parents[1]
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")


def test_the_spec_lists_exactly_the_options_there_are():
    [listed] = re.findall(r"^`TaxonomyOptions`: (.+?)\.$", SPEC, re.MULTILINE | re.DOTALL)
    assert set(re.findall(r"`(\w+)`", listed)) == {
        f.name for f in dataclasses.fields(TaxonomyOptions)
    }


def test_the_defaults_in_the_spec_are_the_real_ones():
    stated = re.findall(r"`(\w+)`\s+\(default ([\d.]+)\)", SPEC)
    assert {name for name, _ in stated} >= {"boilerplate_fraction", "max_concepts"}
    for name, value in stated:
        assert float(value) == getattr(TaxonomyOptions(), name), name


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_help_of_the_publish_script_is_its_whole_header():
    """It was cut off by line number, before the rules on what may be uploaded."""
    script = ROOT / "scripts" / "publish.sh"
    header = script.read_text(encoding="utf-8").split("\nset -", 1)[0].splitlines()[1:]
    done = subprocess.run(
        ["bash", str(script), "--help"], check=True, capture_output=True, text=True, timeout=60
    )
    assert done.stdout.splitlines() == header
