# conceptual-taxonomy

**Status: proposed — spec only, no implementation yet.** See [`docs/SPEC.md`](docs/SPEC.md).

Discovers class abstractions (`rdfs:subClassOf` hierarchies) in a conceptual schema bundle,
independently of whether that bundle came from a relational database or from ArangoDB.

## Why

[`arango-schema-analyzer`](https://pypi.org/project/arangodb-schema-analyzer/) and
[`relational-schema-analyzer`](https://pypi.org/project/relational-schema-analyzer/) already
emit the same `{conceptualSchema, physicalMapping, metadata}` bundle. Abstraction discovery
operates entirely within that shared shape — it reads entity names, property sets, and
relationships, and never touches AQL, SQL, or a database connection.

The same taxonomy is encoded at least six ways across the two paradigms (single-table,
class-table, and concrete-table inheritance; discriminated collections, sibling collections,
and key-subset collections). All six must produce an **identical** conceptual schema. That
invariant is the library's reason for existing, and it is not testable if the logic lives in
two repos.

There is also a correctness argument. An abstraction must distinguish properties present on
*every* subclass from those present on only some: `SUM(balance)` across all accounts is sound,
`SUM(monthlyPayment)` is not — it reads only the subclasses carrying the field and
under-reports with no error signal. Two implementations will drift on that boundary, and the
drift shows up as one library answering confidently and wrong.

## Scope

**In:** discriminator-value taxonomies, sibling abstraction discovery via formal concept
analysis, shared-key subsumption, optional LLM naming of synthesized concepts.

**Out:** database access, FK/relationship inference (paradigm-specific — stays in the two
analyzers), query generation.

## Related

- `arango-schema-analyzer/docs/prd-patch-proposal-relational-and-taxonomy.md`
- `relational-schema-analyzer/docs/DESIGN-ADDENDUM-taxonomy.md`
