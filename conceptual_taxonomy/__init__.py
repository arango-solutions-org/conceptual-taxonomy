"""Discover class abstractions in a conceptual schema bundle.

Paradigm-neutral by construction: the input is a ``{conceptualSchema, physicalMapping}``
bundle from either ``arango-schema-analyzer`` or ``relational-schema-analyzer``, and the
output is a set of *proposals*: abstract classes and subclass edges with their mechanism and
confidence, and for a class the evidence.

See ``docs/SPEC.md`` for the contract and ``fixtures/`` for the worked example.
"""

from .discover import discover_abstractions
from .fca import Concept, concepts
from .types import (
    AUDIT_COLUMNS,
    AbstractClass,
    Discriminator,
    KeyContainment,
    SpecializationMeasurement,
    SubClassEdge,
    TaxonomyOptions,
    TaxonomyResult,
)

__all__ = [
    "AUDIT_COLUMNS",
    "AbstractClass",
    "Concept",
    "Discriminator",
    "KeyContainment",
    "SpecializationMeasurement",
    "SubClassEdge",
    "TaxonomyOptions",
    "TaxonomyResult",
    "concepts",
    "discover_abstractions",
]

__version__ = "0.2.0"
