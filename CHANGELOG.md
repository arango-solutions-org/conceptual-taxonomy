# Changelog

## 0.2.0

**Correctness release. Results change for many schemas, so compare them before you upgrade.** An
audit found that hierarchies with more than one level, type columns, and audit columns could give
wrong classes with high confidence.

Check these when you upgrade from 0.1.x:

- **Some classes disappear**: those built on audit columns, or on a type column that names unrelated
  tables.
- **`members` lists only the entities at the bottom** of a hierarchy, not the parents in between.
- **`subClassOf` edges change** where a declared hierarchy overlaps another class.
- **Generated names change**, for example from `ClassByCreatedAt` to `ClassByDueDate`.
- **`complete` and `disjoint` can be `None`** where they used to be guessed.
- **Input that was silently ignored now raises a `TypeError`**, and so does the removed option
  `max_depth`.

The functions and result types are otherwise compatible. New: `AUDIT_COLUMNS`,
`TaxonomyOptions.audit_columns`, `TaxonomyResult.truncated`, and the evidence keys `rejectedParents`
and `otherDiscriminators`.

### Wrong answers fixed

- **Fixes a guessed class taking children away from a declared parent.** The parent used to be the
  class with the fewest members, so `Customer`, keyed on `Party`, had no path to `Party` once it
  shared three address columns with `Warehouse`. A declared parent now always wins, and shared keys go
  before a discriminator. What loses is listed in the new `evidence.rejectedParents`. **Output
  changes:** `subClassOf` edges and `subClasses`, where a declared hierarchy overlaps other classes.
  A class whose members all have declared parents elsewhere can be left with no `subClasses`.
- **Fixes wrong answers when an existing parent is itself a child**, such as `Account` over
  `FinancialAccount` over `CheckingAccount`, each with its own table. The edge between the two
  parents was missing, and properties of one subclass were reported as shared by all of them,
  which makes an aggregate over them silently wrong. If the caller also reported indirect
  parents, a spurious `Account_2` appeared.
  **Output changes for such schemas:** `members` now lists the entities at the bottom, not the
  intermediate parent.
- **Fixes one parent being reported as two classes.** When a subtype keyed on the parent had no
  discriminator value, or the reverse, the result had two classes with the parent's name and an
  edge from the parent to itself. There is now one, with the members either signal found.
- **Fixes unrelated entities being grouped by a discriminator.** Values were matched to any
  entity whose name began alike, so `comment.target_type` with `customer` and `product` made
  `Customer` and `Product` subclasses of one class, and the code `C` named `Customer`. An entity
  must now be stored in the discriminator's container or keyed on its parent, and names are
  compared by whole words. `Discriminator.entities` is still taken as given.
- **Fixes unrelated tables being grouped by their audit columns.** `id`, `created_at` and
  `updated_at` on every table were enough shared properties for a class, so a schema grew a false
  root, and any two tables with one more column in common became a class. In larger schemas these
  used up `max_concepts`. Such columns no longer count when nearly every entity has them.
  **Output changes:** entities that share fewer than `min_abstraction_intent` other properties are
  no longer grouped. The names are in `AUDIT_COLUMNS`; `TaxonomyOptions.audit_columns` replaces
  them.
- **`disjoint` and `complete` are no longer guessed for a discriminator.** `complete` was `True`
  even when some values had no entity; it is now `None`. Both are `None` when the entities are not
  known to be the container's rows, as when the bundle has no `physicalMapping`.
- **Two discriminators on one parent are no longer called a `specialization`**, which needs shared
  keys as well, so their confidence is no longer raised. The second one is reported in
  `evidence.otherDiscriminators`; it used to be dropped.
- **`evidence.unmatchedSubtypeEntities` is filled in for relational bundles**, whose mappings use
  `tableName`, and now includes entities keyed on the parent that no value names.
- **Fixes a discriminator's field name being ignored in every table.** With a discriminator on
  `ticket.status`, the `status` that `Invoice` and `Task` share did not count. **Output changes.**
- **Entities missing from the bundle are no longer members** when a discriminator mapping or key
  containment names them. Their values are reported as unmatched. **Output changes.**
- **An entity name that occurs twice has the properties both have.** The last one used to win, so
  the answer depended on the order. **Output changes.**
- **Placeholder names no longer come from audit columns or boilerplate** if there is a better
  property: `ClassByDueDate`, not `ClassByCreatedAt`. **Generated class names change.**
- `min_head_noun_len` now also applies to `evidence.headNoun` and the confidence it adds.

### Large schemas, repeatability and crashes

- **Fixes different answers from one run to the next.** Once a schema reached `max_concepts`, which
  abstractions were dropped depended on Python's hash seed. They are now chosen in a fixed order,
  the most general first.
- **Fixes most abstractions being lost in schemas with hundreds of tables.** Every table counted
  towards `max_concepts`, so with 511 different ones a single class was left. Only abstractions
  count now. **Output changes** for schemas that reach the cap; others are unaffected.
- **A truncated result says so**: `TaxonomyResult.truncated`, and `"truncated": true` in `to_json()`.
- **Fixes a `TypeError`** when entities hold the same keys, or when no child of a parent is in the
  bundle. Entities with the same keys are no longer proposed as each other's subclasses.

### Input and merging

- **Input that cannot be used is now a `TypeError` that names the item.** A discriminator, key
  containment or measurement with a misspelled or missing field used to be dropped without a word,
  and a bundle section of the wrong type was read as empty. **Callers that passed such input now
  get an exception.** So does a plain string for `audit_columns`.
- **Removes `TaxonomyOptions.max_depth`**, which nothing ever read. Passing it is now a `TypeError`.
- **Fixes a merged bundle giving a different answer when analysed again.** The class from the first
  run became a member of a second one, `…_2`. Abstract entities without a physical mapping are no
  longer used as evidence, unless another input names them.
- **Fixes `merge_into` repeating `abstractClasses`** when the same result was merged twice. A
  truncated result now also sets `conceptualSchema.abstractClassesTruncated`.
- **The result no longer shares data with the caller's bundle**, nor a merged bundle with the
  result. Editing one used to change the other.

### Documentation, packaging and releases

- The spec no longer promises what was never built: a shared-vocabulary signal, `source: "llm"`,
  evidence on edges, and skipping shard families, which is the caller's job.
- **The source distribution can run its own tests.** It now includes `fixtures/` and
  `scripts/publish.sh`, which they read.
- **Releases are published from GitHub.** A pushed `vX.Y.Z` tag tests, builds and publishes to
  PyPI (`docs/RELEASING.md`). 0.1.0 and 0.1.1 were uploaded with the local script, before the project had
  a repository.
- **`scripts/publish.sh` refuses to upload to PyPI** unless the commit is on the default branch
  of the public repository `pyproject.toml` names, with nothing uncommitted.

## 0.1.2

**Metadata only; no code change.** The project links (Homepage, Repository, Issues) now point
at `github.com/arango-solutions-org/conceptual-taxonomy`. They previously named a repository
that never existed, so every link on the PyPI page led to a 404.

**First PyPI release with the 0.1.1 fix.** 0.1.1 was removed from PyPI, which left 0.1.0 as
the only release there. 0.1.0 does not have the fix below, and it does not satisfy the
`conceptual-taxonomy>=0.1.1` that `relational-schema-analyzer[taxonomy]` and
`arangodb-schema-analyzer[taxonomy]` require. The code in 0.1.2 is the same as in 0.1.1.

## 0.1.1

**Fixes a bug that made the library return nothing on narrowly-scoped schemas.**

Boilerplate suppression was applied *before* concept analysis. In a schema that is mostly one
taxonomy — four account tables and nothing else — the shared property core sits on 100% of
entities and is indistinguishable from audit columns by frequency alone. Suppression therefore
deleted the very evidence defining the abstraction, and `discover_abstractions` returned an
empty result with no error.

This matters beyond the toy case: purpose-scoped extraction (narrowing a warehouse to the
tables relevant to one integration) produces exactly this shape.

- Concept analysis now runs on the **full** property sets. Suppression is applied when
  *reporting* a concept's shared properties, not when forming it.
- Suppression is **best-effort**: it is skipped when it would leave fewer than
  `min_abstraction_intent` properties. The shared set is then reported honestly and
  `evidence.lowContrast` is set, with a confidence penalty, rather than reporting nothing.
- Removed the `extent >= total` guard in `fca.concepts`. A concept spanning every entity is
  legitimate when the schema *is* a single taxonomy; the `min_intent` floor already rejects
  the degenerate top concept whose intent is nothing but audit columns.
- Partial properties now subtract the full intent, so a suppressed boilerplate property cannot
  reappear as a "partial" property carried by every member.
- New `noContrastFixture` covering the case, plus three regression tests. 58 tests total.

No API change. `0.1.0` is superseded but not yanked — it is correct for whole-database bundles,
which is what both analyzers emit today.

## 0.1.0

Initial release. Mechanisms 4.1 (discriminator-value taxonomy), 4.2 (sibling abstraction via
formal concept analysis), 4.3 (shared-key subsumption and ER specialization), 4.3.1
(disjointness / completeness, measured not assumed), and the 4.4 naming hook.

Validated by `fixtures/account-taxonomy.json`: one bank-account taxonomy in eight physical
encodings, which must produce one conceptual answer. Three layout leaks were caught this way
and fixed before release — suppression by claiming an explicit parent's children losing every
intermediate layer, boilerplate measured on the raw bundle rather than the normalized view,
and placeholder names derived from parent-local properties.
