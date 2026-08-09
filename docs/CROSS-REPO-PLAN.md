# Cross-repo plan — sequencing the schema/taxonomy work

One page. Everything else (`SPEC.md`, the ASA PRD patch, the RSA addendum) is detail behind
these steps.

---

## The picture

| Repo | Role | Changes needed |
|---|---|---|
| `conceptual-taxonomy` | **new** — finds class abstractions in a bundle | build it |
| `arango-schema-analyzer` (ASA) | ArangoDB physical → conceptual | FK + join-collection detection; consume taxonomy |
| `relational-schema-analyzer` (RSA) | SQL physical → conceptual | discriminator detection; consume taxonomy |
| `arango-ontoextract` (AOE) | ontology refinement, alignment, curation | **nothing now** |
| `auto-tool-research` | conceptual → retriever tools + agent | delete its own schema inference, consume ASA |

**The three tracks below are largely independent.** They join at only two points (marked ⊕).
You do not need to hold all of this in your head at once — pick a track.

---

## Step 0 — The worked example ✅ **done**

A made-up bank schema written out the eight ways a database can store the same subclass
structure, plus the one answer all eight must produce. It is the target every other step is
measured against.

- `fixtures/README.md` — what it is, in plain language
- `fixtures/account-taxonomy.json` — the eight inputs, the expected answer, and a negative
  case that must produce nothing

**It already paid for itself.** The spec said to mark a real parent's children "claimed" and
exclude them from further search. Run that against encoding #7 and the middle layer
(`FinancialAccount`) disappears — #7 comes out two levels deep, #3 comes out three, and the
whole premise fails. `SPEC.md` §6 now suppresses by extent equality instead. Found for the
cost of one JSON file.

**Your only job here:** read `fixtures/README.md` and disagree with anything in the expected
answer. Every disagreement is a design decision that would otherwise have surfaced halfway
through Track A.

---

## Track A — `conceptual-taxonomy` ✅ **done (v0.1.0.dev0)**

| | Step | Status |
|---|---|---|
| A1 | `git init`; package name | ✅ `conceptual-taxonomy` (renameable before first publish) |
| A2 | Mechanisms 4.1 (discriminator) + 4.3 (shared-key) | ✅ |
| A3 | Mechanism 4.2 (formal concept analysis + boilerplate suppression) | ✅ |
| A4 | Constraint derivation 4.3.1 (disjoint / complete) | ✅ |
| A5 | LLM naming hook 4.4 — interface only, no provider | ✅ |

55 tests green, ruff and mypy clean. All eight encodings produce an identical conceptual
answer — same classes, edges, `sharedProperties`, and `partialProperties` — differing only in
`realizations`, `synthesized`, and the constraints only #7/#8 can measure.

Two more layout leaks surfaced during implementation and are fixed (boilerplate measured on
the raw bundle rather than the normalized view; placeholder names derived from whatever the
parent stored locally). Both are written up in `fixtures/README.md`.

**Known limit:** `FinancialAccount` is not deterministically nameable — all four subtypes end
in `Account`, so the middle layer gets the placeholder `AccountByRoutingNumber` until a namer
is supplied. Structure is right; the name needs mechanism 4.4.

**Next decision here:** whether to publish to PyPI now so B4 and C3 can pin a version, or let
them depend on a path/git ref until the API settles. Recommend the latter — the API is one
function and will move.

---

## Track B — ASA (needs RSA only for *reading*, not changes)

| | Step | Size |
|---|---|---|
| B0 | `/prd-sync` the patch → acceptance. Fold in the two trivial doc edits (§6.3 wording, §6.4.1 cross-ref) | S |
| B1 | Patch 1 — `FOREIGN_KEY` + `JOIN_TABLE` styles, `aql_relationship_traversal` branches | M |
| B2 | Patch 2 — port RSA's `fk_inference` engine + write `ArangoValueSampler` | L |
| B3 | **Validate against Chinook** — the importer keeps FK columns *and* materializes edges, and `PRAGMA foreign_key_list` is exact ground truth. Confirm or replace RSA's thresholds | M |
| B4 | ⊕ Patch 3b — consume `conceptual-taxonomy`, add `aql_class_extent`, supply discriminators + key-containment | M |

B4 needs Track A shipped. B1–B3 do not.

---

## Track C — RSA (independent of Track B)

| | Step | Size |
|---|---|---|
| C1 | Discriminator-column detection — **one detector closes two gaps** (single-table inheritance *and* the discriminator half of specialization) | M |
| C2 | Specialization constraint measurement (disjoint / complete) | M |
| C3 | ⊕ Consume `conceptual-taxonomy`; move the `_is_shared_pk_fk` *decision* out (keep the detection) | M |
| C4 | Surface abstractions in the OWL and R2RML exports | M |

C3 needs Track A shipped. C1–C2 do not. RSA has no drift gate — plain review, no `/prd-sync`.

---

## Track D — `auto-tool-research` (needs B1 + B2)

| | Step | Size |
|---|---|---|
| D1 | Delete `ontology/structured.py`, `ontology/unstructured.py`, and the introspection half of `tools/schema_context.py` | S |
| D2 | Rewrite `tools/builder.py` as a compiler over `PhysicalMapping`, using `aql_entity_match` / `aql_relationship_traversal` instead of f-strings | L |
| D3 | Drive rebuilds off `assess_change_state` instead of manual `--replace` | S |

Decide first whether to commit or park the uncommitted work in those three files — D1 deletes
them.

---

## Explicitly deferred — do not start these

Recorded so they stop competing for attention:

- **SHACL export in RSA** (addendum §4.1) — real, adjacent, not on this path
- **Extracting the FK engine into the shared package** — would mean refactoring RSA's largest
  module and re-releasing a package `r2g` depends on in production
- **Union / category types** (`Owner ⊑ Person ⊔ Company`) — a different detector
- **Anything in AOE** — its fork rationale becomes testable only *after* B4 and C4 land.
  Nothing to do before then. Worth asking AOE's owner *why* the conceptual layer was
  bypassed, since "it lacked something" and "it predates the integration" have opposite
  implications — but that is a conversation, not a work item.

---

## Decisions you owe

| When | Decision | Recommendation |
|---|---|---|
| Before A1 | Package name — `conceptual-taxonomy` is a placeholder | pick one and move on |
| Before A2 | Abstract classes in `conceptualSchema.entities` with `abstract: true`, or a separate block? | entities + `abstract: true`, no physical mapping entry |
| After B3 | Keep RSA's `InferenceOptions` thresholds or replace with measured ones? | let Chinook decide |
| Before D1 | Commit or park the in-flight `auto-tool-research` changes | your call |

---

## If you only do one thing

Step 0, then Track A. The shared library is the piece nothing else can be built on top of, it
has no dependencies, and it is the only genuinely new code in the whole plan — Tracks B and C
are ports and integrations, and Track D is deletion plus a rewrite against an API that will
already exist.
