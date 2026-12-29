# conceptual-taxonomy

Find class abstractions — `rdfs:subClassOf` hierarchies — in a conceptual schema, whatever
kind of database it came from.

```bash
pip install conceptual-taxonomy
```

```python
from conceptual_taxonomy import discover_abstractions

result = discover_abstractions(bundle)  # a {conceptualSchema, physicalMapping} bundle
result.abstract_classes  # proposed classes, with evidence
result.subclass_edges  # proposed subClassOf edges
merged = result.merge_into(bundle)  # additive; never rewrites what is already there
```

Pure function. No database access, no connectors, no credentials, no I/O. Same input, same
output, every time.

## The problem it solves

A database stores `Account → {Checking, Savings, Mortgage, Insurance}` in any of several ways:
one table with a type column; a parent table plus subtype tables joined on a shared key; four
independent tables with the common columns copied into each; and the ArangoDB equivalents of
all three. Same concepts, completely different physical shapes.

**All of them must produce the same conceptual answer.** That is the whole requirement, and it
is what the [fixture set](fixtures/) tests: one bank-account taxonomy in eight encodings, one
expected result.

Designed as a companion to
[`arango-schema-analyzer`](https://pypi.org/project/arangodb-schema-analyzer/) and
[`relational-schema-analyzer`](https://pypi.org/project/relational-schema-analyzer/), which
emit the same `{conceptualSchema, physicalMapping, metadata}` bundle shape. Both use this library
through their `taxonomy` extra. The logic is identical for both, so it lives here rather than
being written twice.

## Why one implementation and not two

An abstraction must separate properties present on **every** subclass from those present on
only some:

```python
top.shared_properties  # [{"name": "balance", ...}]  → SUM(balance) across all accounts is sound
top.partial_properties  # [{"name": "monthlyPayment", "presentOn": ["MortgageAccount"],
#   "coverage": 0.25}]        → SUM(monthlyPayment) reads 1 of 4 subclasses
```

Aggregating over the second kind silently under-reports, with no error. Two implementations
would drift on that boundary, and the drift shows up as one of them answering confidently and
wrong. That is a correctness argument for sharing, not a tidiness one.

## How it finds them

Four mechanisms; the first three are deterministic and need no LLM.

| | Mechanism | Finds |
|---|---|---|
| 4.1 | Discriminator values | one container + a type column |
| 4.2 | Formal concept analysis | sibling tables with a shared property core and no parent |
| 4.3 | Shared-key subsumption | a child keyed on its parent's key, and the ER specialization pattern |
| 4.4 | Naming hook (optional LLM) | a domain name where morphology gives none |

Concept analysis yields a genuine lattice, so multi-level taxonomies come out multi-level:
`Account → FinancialAccount → Checking` alongside `Account → InsuranceAccount`.

Mechanism 4.4 may only **rename** what the deterministic mechanisms produced — it
can never introduce a class none of them proposed.

## Output is proposals, not facts

Every class and edge carries `mechanism` and `confidence`, every class also `evidence`, and
`merge_into` is
additive and reversible. Consumers are expected to arbitrate: schema-derived taxonomy will
compete with taxonomy extracted from documents and from cross-ontology alignment, and
resolving those conflicts — cycle detection, disjointness checking, human curation — belongs
downstream, not here.

Correspondingly, this library does no consistency checking of its own.

## Disjointness and completeness, measured rather than assumed

Where the caller supplies key-overlap counts, the ER specialization constraints are derived:
`disjoint` when no parent key appears in two subtypes, `complete` when every parent key appears
in one. Unmeasured yields `None` — never `False`. Absence of evidence is not evidence of
absence, and blanket disjointness assertions are how schema-to-OWL pipelines produce
unsatisfiable ontologies.

## Not in scope

- **Database access** — input is a bundle, output is a bundle fragment
- **Foreign-key inference** — paradigm-specific; lives in the two analyzers
- **Query generation** — consumers compile abstractions into AQL / SQL / SPARQL themselves

## Documentation

- [`docs/SPEC.md`](docs/SPEC.md) — the contract, mechanism by mechanism
- [`fixtures/README.md`](fixtures/README.md) — the worked example, and the bugs it caught
- [`docs/CROSS-REPO-PLAN.md`](docs/CROSS-REPO-PLAN.md) — how this fits the surrounding work

## Known limits

- **A guessed class can displace a declared one.** When a synthesized class overlaps an existing
  supertype without lying inside it, some of the supertype's children can lose their edge path to it.
  They are still in its `members`, so read those for a declared hierarchy.
- **A class needs at least 3 shared properties** (`min_abstraction_intent`). Four entities
  sharing only `{id, balance}` will not produce a parent — the evidence is too thin to
  separate a real abstraction from "these happen to be tables."
- **Audit columns are recognised by name.** `id`, `created_at`, `updated_by` and similar do not
  count towards those three when nearly every entity has them. Your own names can be added, or
  unrelated tables may be grouped by them:
  `TaxonomyOptions(audit_columns=AUDIT_COLUMNS | {"etl_batch", "row_hash"})`.
- **Synthesized intermediate classes cannot be named deterministically.** When every subtype
  ends in `Account`, morphology yields `Account` for the middle layer too, so it gets the
  placeholder `AccountByRoutingNumber`. Structure is right; supply a `namer` (mechanism 4.4)
  to get `FinancialAccount`.
- **A schema with no contrast entities is judged with lower confidence.** If every entity
  belongs to the taxonomy, no property can be told apart from audit boilerplate by frequency,
  so the shared set is reported as-is and `evidence.lowContrast` is set.
- **At most 512 sibling abstractions are kept** (`max_concepts`), the most general first.
  `result.truncated` is `True` when more were found, so some may be missing. Raise the
  option to be sure.

## Status

Pre-1.0 and moving. The API is one function and will change as real analyzers feed it —
**pin a version**. See [`CHANGELOG.md`](CHANGELOG.md).

## License

Apache-2.0, matching the surrounding Arango ecosystem libraries.
