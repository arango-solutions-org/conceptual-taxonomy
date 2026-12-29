# Spec — `conceptual-taxonomy`

**Status:** IMPLEMENTED (v0.1.0.dev0) — mechanisms 4.1, 4.2, 4.3, 4.3.1 and the 4.4 hook are
in `conceptual_taxonomy/`, validated by the eight-encoding fixture set in `fixtures/`.
**Purpose:** Discover class abstractions (`rdfs:subClassOf` hierarchies) in a conceptual
schema bundle, independently of whether that bundle came from a relational database or from
ArangoDB.

**Two corrections the implementation forced**, both now reflected below:

- **§6 precedence** — suppressing a candidate by *claiming* an explicit parent's children
  loses every intermediate layer. Suppress by extent equality instead.
- **§4.2 boilerplate** — frequency must be measured on the *normalized* view (after an
  explicit parent's properties are pushed down into its children), never on the raw bundle.
  A class-table layout stores `createdAt` only on the parent while a concrete-table layout
  stores it on all four children, so raw frequency differs per encoding and breaks layout
  invariance. The threshold is also 0.9, not 0.6 — a property on two thirds of entities is a
  genuine shared property.

---

## 1. Why this is a separate library

`arango-schema-analyzer` (ASA) and `relational-schema-analyzer` (RSA) already emit the same
`{conceptualSchema, physicalMapping, metadata}` bundle. RSA's `conceptual.py` states this
outright: it *"mirrors `arango-schema-mapper`'s `schema_analyzer/conceptual.py` so the
`conceptualSchema` portion of the tool-contract bundle is identical in shape."*

Abstraction discovery operates **entirely within that shared shape**. It reads entity names,
their property sets, and their relationships. It never touches AQL, SQL, a connection, or a
physical schema. There is no paradigm-specific logic in it at all.

Implementing it twice would therefore duplicate pure logic across two repos — and the
duplication has a **correctness** failure mode, not merely a maintenance one. §4.3 below
requires splitting an abstraction's properties into those present on *every* subclass and
those present on only some. Aggregates over the first kind are sound; aggregates over the
second silently under-report. Two implementations will drift on that boundary, and the drift
manifests as one library answering confidently and wrong.

**Precedent.** RSA `docs/DESIGN.md` §9.2 recorded "shared contract package — copy the v1
schema now, converge later" for the tool-contract JSON schema. This is the converge step,
applied to logic rather than schema.

### Explicit non-goals

- **No database access.** Input is a bundle; output is a bundle fragment. No connectors,
  no sampling, no credentials.
- **No FK / relationship inference.** That is paradigm-specific (it needs a value sampler and
  a physical addressing scheme) and lives in ASA and RSA. See §7.
- **No query generation.** Consumers compile the abstractions into AQL / SQL / SPARQL
  themselves, exactly as they already do for entities.

---

## 2. Input contract

A bundle, or the `conceptualSchema` + `physicalMapping` portions of one.

```
conceptualSchema.entities[]      { name, labels[], properties[], source }
conceptualSchema.relationships[] { type, fromEntity, toEntity, properties[], source }
physicalMapping.entities{}       { style, ... }        # read-only, for realization refs
physicalMapping.relationships{}  { style, ... }
```

Only `entities[].name`, `entities[].properties[].name`, and `relationships[].{type,
fromEntity, toEntity}` are required. Everything else is optional and used for corroboration.

The library must tolerate either analyzer's dialect of the mapping styles
(`COLLECTION` / `LABEL` / `DEDICATED_COLLECTION` / `GENERIC_WITH_TYPE` / `FOREIGN_KEY` /
`JOIN_TABLE`) without interpreting them beyond copying them into `realizations`.

**Input that cannot be used is an error, never an omission.** A discriminator dropped for a
misspelled key gives a smaller taxonomy that looks finished. `discover_abstractions` raises
`TypeError`, naming the item, when:

- a discriminator, key containment or measurement has an unknown or missing field, or one of the
  wrong type;
- the bundle, or one of the containers above, is not the dict or list it should be.

What is absent or `None` is empty, not wrong. Entries of `entities[]` without a name are skipped.

Three cases are legitimate and do not raise:

- **An input names an entity that the bundle does not have.** ASA sets shard families aside but
  still maps their discriminator values. The entity is not a member, and its value is listed in
  `evidence.unmatchedDiscriminatorValues`.
- **An entity name occurs twice.** ASA emits this when a type value and a collection have the same
  name. The entity then has only the properties both have, because a shared property is a promise
  about every record. The order does not matter.
- **An entity is `abstract: true`, has no physical mapping, and no other input names it.** It is a
  conclusion, usually of an earlier run whose proposals were merged, and is not used as evidence.
  Discovery on a merged bundle therefore gives the same answer as on the original.

---

## 3. The requirement: one taxonomy, four physical encodings

The same conceptual taxonomy — `Account` over `{Checking, Savings, Mortgage, Insurance}`,
sharing `{accountId, name, description, balance}` — is encoded at least four ways across the
two paradigms:

| # | Paradigm | Encoding |
|---|---|---|
| 1 | Relational | **Single-table inheritance** — one `accounts` table, `account_type` discriminator column |
| 2 | Relational | **Class-table inheritance** — child table's PK *is* an FK to the parent table's PK |
| 3 | Relational | **Concrete-table inheritance** — sibling tables, common columns duplicated, no parent table |
| 4 | ArangoDB | **Discriminated collection** — one `accounts` collection, `type` field (`LABEL` style) |
| 5 | ArangoDB | **Sibling collections** — one collection per subtype, shared property core |
| 6 | ArangoDB | **Key-subset** — a collection whose `_key` set is a subset of another's (the Arango analogue of #2) |
| 7 | Relational | **Specialization / generalization** — supertype table carrying the common attributes **and a discriminator**, plus subtype tables joined on shared PK |
| 8 | ArangoDB | Supertype collection with discriminator, plus subtype collections keyed on a subset of its `_key`s |

Hybrids are common: three sibling tables plus one discriminated table.

**Encoding #7 is the richest and deserves separate treatment.** It is the classic ER
specialization/generalization construct (Fowler's *class table inheritance*, Hibernate's
*table-per-subclass*, SQLAlchemy's *joined table inheritance*) — and because ORMs generate it
by default, it is common in the wild. It is **not** #2: encoding #2 is the shared-PK FK alone,
with no discriminator. Adding the discriminator on the supertype changes what is derivable,
in three ways:

1. **No parent needs synthesizing.** The supertype table *is* the parent class. Mechanism 4.2
   must not invent a competing one — see the precedence rule in §6.
2. **The subtype set is enumerable and closed.** The discriminator's value set states which
   subtypes exist, so a subtype table that is empty, or missing entirely, is still
   discoverable — and a subtype table with no matching discriminator value is a flagged
   anomaly rather than a silent omission.
3. **Disjointness and completeness become measurable** (§4.3.1). These are the ER
   specialization constraints — *disjoint vs. overlapping*, *total vs. partial* — and they are
   the only warranted route to `owl:disjointWith` and covering axioms in this pipeline.

**Layout invariance is the headline requirement.** All six encodings of the same taxonomy
must produce an **identical** `conceptualSchema` — same classes, same subclass edges, same
`sharedProperties` / `partialProperties` — differing only in `realizations`. If two
encodings diverge conceptually, the conceptual layer is leaking physical structure and the
library has failed its purpose.

Taxonomy **depth** is required, not optional: `Account` → `FinancialAccount` →
`{Checking, Savings, Mortgage}` alongside `Account` → `InsuranceAccount`. A flat parent
loses the distinction that makes "all my banking accounts" answerable.

---

## 4. Mechanisms

Mechanisms 1–3 are deterministic and run without an LLM. Mechanism 4 may only **rename or
subdivide** what 1–3 produced; it may never introduce a class no deterministic mechanism
proposed. This preserves both analyzers' documented graceful degradation to baseline
inference with no provider configured.

### 4.1 Discriminator-value taxonomy (deterministic)

Covers encodings **#1** and **#4**. An entity group sharing one collection/table,
distinguished by a discriminator value, is an explicit taxonomy: mint a parent for the
container, make each discriminator value a subclass.

**A value names an entity only if the entity belongs to the discriminator.** It must be stored in
the same container, or be keyed on the parent at any depth (§4.3). `comment.target_type` with the
values `customer` and `product` says what a comment is about; `Customer` and `Product` are not
kinds of comment. The container is read from `collectionName`, `tableName` or `table`. An entity
whose mapping gives none cannot be ruled out, so its name decides. A mapping the caller supplies
in `Discriminator.entities` is taken as given.

**The discriminator's field is left out of the comparison, but only where it discriminates**: in
entities stored in the container or keyed on the parent, in the parent, and in the members. A
`status` that tags the rows of one table is an ordinary property of another.

Both analyzers already enumerate discriminator values — ASA in
`type_detection.py::_type_values_for_field`, RSA when classifying single-table inheritance.
Callers pass the enumeration in; the library does not rediscover it.

It is arguably a present defect in ASA that `LABEL` entities are emitted as siblings with no
common parent.

### 4.2 Sibling abstraction discovery (deterministic)

Covers encodings **#3** and **#5** — the case neither analyzer handles today, and the one
that motivated this library.

Use **formal concept analysis** over the (entity × property) incidence relation. Each closed
concept is an (extent, intent) pair — a set of entities and the properties they all share.
This yields the multi-level lattice §3 requires, rather than a flat parent. Entity counts are
tens to low hundreds, so the lattice is cheap; bound it with `MIN_ABSTRACTION_EXTENT`
(default 2) and `MIN_ABSTRACTION_INTENT` (default 3).

The number of concepts can still be exponential, so at most `max_concepts` (default 512) are kept.
Those are the most general the search found: most entities first, then most shared properties. An
entity's own property set does not count unless another entity shares all of it. When the cap is
exceeded, the result has `truncated: true`; the key is absent otherwise. It means that abstractions
may be missing, not that they are: the search cannot tell what a concept it dropped would have led
to. A caller that needs certainty can raise the cap until the key is gone.

**Do not confuse this with ASA's shard families.** Shard-family detection buckets on the hash
of the *sorted property-name set*, grouping only structurally **identical** collections
(`IBEX_Documents`, `MAROCCHINO_Documents` — one entity duplicated per source). Four account
collections with distinct differentia land in four buckets and never group. That is correct:
shard-family members are interchangeable and the shipped UNION guidance depends on it;
taxonomy members are **not** interchangeable. The two must remain separate detectors, and
§6 requires abstraction discovery to skip entities already claimed by a shard family.

**Boilerplate suppression is load-bearing.** Properties on most entities in the schema
(`_key`, `id`, `name`, `created_at`, `updated_at`, `tenant_id`) carry almost no evidence.
Without down-weighting, every entity joins one enormous spurious concept. Weight each
property by inverse entity frequency and drop those above
`ABSTRACTION_BOILERPLATE_FRACTION` (default 0.6) from the intent.

**Audit columns do not count towards `MIN_ABSTRACTION_INTENT`.** With `id`, `created_at` and
`updated_at` on every entity, the floor of three was met before two entities shared anything real:
unrelated tables got a common parent, and one coincidental column made any pair a class. A
property is left out of the count when it is boilerplate by frequency **and** its name is in
`audit_columns`. Both tests are needed. Frequency alone would discard `balance` in a schema that is
only accounts, and a `version` that only books and films have is something they share. Names are
compared without case or separators. The rule applies to concepts, not to existing parents.

Audit columns whose names are not in the list still count. A caller can extend the list.

**Corroborating signals** raise concept confidence and are reported as `evidence`:

- **Name morphology** — a shared head noun (`MortgageAccount`, `CheckingAccount` →
  `Account`). Strongest and cheapest signal, and it supplies the parent's name
  deterministically with no LLM involvement.
- **Shared relationship participation** — all members relate to the same target entity
  (every account → `Customer`, → `Transaction`).
- **Shared discriminator vocabulary** — a hybrid layout where sibling entities and a
  discriminated entity draw type values from one vocabulary.

### 4.3 Shared-key subsumption and explicit specialization (deterministic)

Covers encodings **#2**, **#6**, **#7**, and **#8**.

RSA already implements the base relational case: `_is_shared_pk_fk` in `baseline.py` detects a
single-column PK that is itself an FK and emits `entity["subClassOf"]`. That logic moves here
so both analyzers share it, and so its output participates in the same lattice as 4.1 and 4.2
rather than being a parallel channel that produces a second, inconsistent hierarchy.

The Arango analogue: a collection whose `_key` set is a subset of another collection's. The
caller supplies the containment measurement (it needs DB access); the library consumes the
ratio.

**Explicit specialization (#7 / #8) is the shared-PK signal plus a discriminator on the
parent, and the two corroborate each other strongly.** When a supertype's discriminator yields
`{mortgage, checking, savings, insurance}` *and* exactly four entities have a shared-key edge
to it *and* their names map onto those values, each signal confirms the others. Confidence
should exceed what either mechanism produces alone, and the combination is reported as
`mechanism: "specialization"` rather than as two independent edges.

Name-to-value mapping compares whole words, split as in head-noun detection
(`MortgageAccount` ↔ `mortgage`), so a code such as `M` names nothing. Each entity answers to one
value, the closest. A mismatch is not a rejection — it is recorded in
`evidence.unmatchedDiscriminatorValues` / `evidence.unmatchedSubtypeEntities`, because a
partial mapping is common and still informative.

#### 4.3.1 Disjointness and completeness (the ER specialization constraints)

Encoding #7 is the one layout that makes these measurable rather than assumed. Both require a
caller-supplied measurement (they need row/document counts):

- **Disjoint vs. overlapping.** If no parent key appears in more than one subtype table, the
  specialization is disjoint → emit `owl:disjointWith` between siblings. If keys overlap, it
  is an overlapping specialization → emit nothing.
- **Total vs. partial.** If every parent key appears in some subtype table, the specialization
  is total → the parent is covered by the union of its children (`owl:unionOf`, or a covering
  axiom). If some parent rows belong to no subtype, it is partial → emit nothing, and record
  the uncovered fraction.

**This is the only warranted source of `owl:disjointWith` in the pipeline.** Asserting
disjointness between classes by default — as some schema-to-OWL transliterations do — is
unsound: it forecloses subsumption, and combined with multi-domain properties it can render a
property unsatisfiable or the ontology inconsistent. Here the axiom is earned from measured
key overlap, and absent evidence nothing is asserted.

Both constraints degrade safely: when the caller supplies no measurement, emit
`disjoint: null` / `complete: null` rather than guessing.

**One case needs no measurement.** With a discriminator and no parent entity (#1, #4), each row
carries one value, so the subclasses are disjoint, and complete if every value has an entity. This
holds only for entities known to be that container's rows: stored in it, or named by the caller.
A value without an entity leaves `complete: null`, since rows with it may or may not exist.

### 4.4 Naming and intermediate-layer validation (LLM, optional)

Two jobs the deterministic layer genuinely cannot do:

1. **Naming** a concept when morphology gives nothing — a `{balance, accountNumber}` intent
   over entities with unrelated names.
2. **Validating intermediate groupings** — that `{Checking, Savings, Brokerage}` vs
   `{Insurance}` is a meaningful `FinancialAccount` split and not an artifact of which
   differentia happen to co-occur.

Without a namer, a concept whose head noun is missing or taken gets a placeholder that names one
property, `AccountByRoutingNumber`. It is the alphabetically first one that a class above does not
have. Boilerplate is used only if there is nothing better, and names in `audit_columns` last of all.

The library defines the prompt contract and the result shape; it does **not** ship a provider.
Callers inject a `Namer` callable, so ASA and RSA each reuse their own provider stack,
redaction, and confidence gating. Results are tagged `source: "llm"` per the element-level
provenance contract both analyzers already implement.

---

## 5. Output contract

```json
{
  "abstractClasses": [
    {
      "conceptualClass": "Account",
      "subClasses": ["FinancialAccount", "InsuranceAccount"],
      "realizations": [
        {"entity": "MortgageAccount", "style": "COLLECTION",
         "collectionName": "MortgageAccount"},
        {"entity": "CheckingAccount", "style": "LABEL",
         "collectionName": "accounts", "typeField": "type", "typeValue": "checking"}
      ],
      "sharedProperties": [
        {"name": "balance", "coverage": 1.0}
      ],
      "partialProperties": [
        {"name": "monthlyPayment", "presentOn": ["MortgageAccount"], "coverage": 0.25}
      ],
      "abstract": true,
      "synthesized": false,
      "discriminator": {"entity": "Account", "field": "account_type",
                        "values": ["mortgage", "checking", "savings", "insurance"]},
      "disjoint": true,
      "complete": false,
      "uncoveredFraction": 0.03,
      "confidence": 0.82,
      "source": "baseline",
      "mechanism": "specialization",
      "evidence": {"headNoun": "Account", "sharedRelationshipTargets": ["Customer"],
                   "unmatchedDiscriminatorValues": [], "unmatchedSubtypeEntities": []}
    }
  ],
  "subClassOf": [
    {"subClass": "MortgageAccount", "superClass": "FinancialAccount",
     "source": "baseline", "mechanism": "specialization", "confidence": 0.82}
  ]
}
```

`realizations` mixes styles deliberately — that is what makes the eight encodings in §3
indistinguishable to a consumer.

`synthesized` distinguishes a parent the library invented (encodings #3, #5) from one that
already existed in the source (#7, #8). Consumers that surface abstractions for human review
need that distinction: a synthesized class is a *claim*, an existing supertype is an
*observation*.

`disjoint` / `complete` are `null` when unmeasured (§4.3.1) — never `false` by default.
Absence of evidence must not read as evidence of absence.

### 5.1 Output is proposals, not facts

Every abstraction and every subclass edge carries `source`, `confidence`, `mechanism`, and
`evidence`, and consumers **must** be able to treat them as revisable proposals rather than
committed axioms. This is a hard requirement, not a convenience.

The reason is `arango-ontoextract`, which is the eventual downstream for these ontologies. It
merges schema-derived taxonomy with two other sources of `subClassOf` — LLM extraction from
documents (its tier-1 prompts emit `parent_uri` and the technical variant explicitly
prioritizes deep taxonomic chains) and cross-ontology alignment. Those three sources *will*
propose conflicting parents for the same class. Arbitration belongs there: its
`ontology_rule_engine` already implements subClassOf transitivity, cycle detection, and
disjoint-parent violation, and its revision agent already carries an accept / reject / modify
curation flow with feedback learning.

Consequences for this library:

- Never emit an abstraction without `confidence` and `mechanism` — an unattributed edge cannot
  be arbitrated or overridden.
- `merge_into(bundle)` must be **additive and reversible**: it may not rewrite or delete
  existing subclass edges, only add proposals alongside them. Merging the same result twice
  changes nothing. The merged bundle shares no data with its input or with the result. If the
  result is truncated (§4.2), it has `conceptualSchema.abstractClassesTruncated: true`.
- Rejected proposals are the caller's to remember. This library is stateless and must produce
  identical output for identical input regardless of prior curation; suppression of
  previously-rejected proposals is the consumer's responsibility, applied on the way in via
  `options` or on the way out.

The corollary is that this library never performs consistency checking. A proposal that
creates a cycle or contradicts a disjointness axiom is the arbitration layer's problem — the
one exception being §6's internal precedence rule, which resolves conflicts *between this
library's own mechanisms* before anything is emitted.

### `sharedProperties` vs `partialProperties` is a correctness requirement

An aggregate over a shared property (`SUM(balance)` across all accounts) is sound. An
aggregate over a partial property (`SUM(monthlyPayment)` across all accounts) reads only the
subclasses that carry the field and under-reports with **no error signal**. The split lets a
consumer either scope the query to the covering subclasses or state the coverage caveat.

Without it, a taxonomy makes wrong answers *more* confident than no taxonomy at all. This is
the single property that most justifies one shared implementation.

---

## 6. Determinism and interaction rules

- Same input bundle → byte-equal output (excluding any caller-supplied timestamp). Both
  analyzers carry an explicit determinism guarantee; this library must not weaken it.
- Stable ordering everywhere: sort concepts by (extent size desc, name asc), members by name.
- **Skip entities already grouped into a shard family** (ASA `physicalMapping.shardFamilies`).
  A family satisfies the FCA criteria and would otherwise produce a duplicate abstraction
  competing with the family class.
- Mechanisms 4.1–4.3 contribute edges to **one** lattice; conflicting parents for the same
  entity are resolved by mechanism precedence (4.3 > 4.1 > 4.2) with the loser retained in
  `evidence.rejectedParents` rather than dropped silently.
- **An existing supertype always beats a synthesized one — but suppress by extent, not by
  claiming entities.** Where encoding #7 or #8 supplies a real parent, mechanism 4.2 must not
  emit a competing synthesized parent over the same extent. Drop a candidate concept **only
  when its extent is exactly equal to an existing parent's child set.**

  The obvious implementation — mark the parent's children "claimed" and exclude them from the
  FCA extent — is **wrong**, and the fixtures catch it. In encoding #7 the `account` table
  claims all four subtypes, so the search never looks inside that group and
  `FinancialAccount` is never discovered: #7 comes out two levels deep while #3 comes out
  three, and layout invariance fails on the first fixture.

  Extent equality gets both cases right. `{Mortgage, Checking, Savings, Insurance}` equals
  `Account`'s child set, so that duplicate is dropped; `{Mortgage, Checking, Savings}` does
  not, so the intermediate layer survives. See `fixtures/README.md`.
- **An existing supertype is one class, whatever found its children.** A discriminator and shared
  keys often disagree about one subtype. The class then has the members either one found, and the
  difference is in `evidence.unmatchedDiscriminatorValues` and `evidence.unmatchedSubtypeEntities`.
  If several discriminators apply to one supertype, `discriminator` holds the one naming the most
  members and `evidence.otherDiscriminators` the rest. Only shared keys and a discriminator
  together make a `specialization`; two discriminators do not.
- **An existing supertype may sit under another one.** `members` lists the entities at the
  bottom, never an intermediate supertype: that one is a class of its own, placed by its
  subclass edge. Every entity inherits from all the supertypes above it. The answer is the same
  whether the caller reports only direct parents or every ancestor.
- **Entities whose keys contain each other are not subtypes of each other.** Their key sets are
  equal, which says nothing about which is the parent, so no edge is proposed between them.

---

## 7. Scope boundary with FK inference

FK inference stays in ASA and RSA. It needs a value sampler, physical addressing, and
per-connector SQL/AQL — all paradigm-specific.

That said, RSA's `infer_foreign_keys` is *already* structured for reuse: it operates on
tables/columns/PKs and delegates the only DB-touching step to an injected
`Sampler = Callable[[str, str, str, str], Optional[float]]`. Extracting that engine here
later is plausible — but it would mean refactoring RSA's largest, most battle-tested module
(1,539 lines) and re-releasing a package that `r2g` depends on in production.

**Decision: not now.** Ship this library with taxonomy only — new code, no risk to anything
currently shipping. Revisit FK-engine extraction once the shared package has proven itself,
following the same "copy now, converge later" pattern RSA recorded in DESIGN §9.2.

---

## 8. Public API (sketch)

```python
from conceptual_taxonomy import discover_abstractions, TaxonomyOptions

result = discover_abstractions(
    bundle,  # or conceptual_schema=..., physical_mapping=...
    discriminators=...,  # caller-supplied, mechanism 4.1
    key_containment=...,  # caller-supplied ratios, mechanism 4.3
    options=TaxonomyOptions(),
    namer=None,  # optional LLM callable, mechanism 4.4
)
result.abstract_classes  # list[dict]
result.subclass_edges  # list[dict]
result.merge_into(bundle)  # additive; never mutates existing entities' semantics
```

`TaxonomyOptions`: `min_abstraction_extent`, `min_abstraction_intent`,
`boilerplate_fraction`, `min_head_noun_len`, `max_depth`, `max_concepts`,
`audit_columns`.

---

## 9. Test fixtures — the acceptance bar

One canonical account taxonomy expressed in all eight encodings of §3, as eight input bundles.

1. **Layout invariance.** All eight produce identical `abstractClasses` and `subClassOf`,
   modulo `realizations`, `synthesized`, and the constraint fields that only encoding #7/#8
   can measure. This is the headline test.
2. **Aggregate soundness.** `balance` lands in `sharedProperties`; `monthlyPayment` lands in
   `partialProperties` with `presentOn: ["MortgageAccount"]`.
3. **Boilerplate rejection.** A bundle whose entities share only `{_key, name, created_at}`
   and nothing else produces **no** abstraction.
4. **Depth.** The banking/insurance split produces `FinancialAccount` as an intermediate
   layer, not a flat `Account` parent.
5. **Shard-family non-interference.** A bundle containing both a shard family and a genuine
   taxonomy yields exactly one abstraction, not two competing ones.
6. **Determinism.** Repeated runs and shuffled input entity order produce byte-equal output.
7. **No competing parent.** Encoding #7 yields exactly one `Account` class — the supertype
   table, `synthesized: false` — and **no** synthesized parent over the same extent (§6).
8. **Constraint derivation.** For encoding #7 with disjoint, non-total subtype membership:
   `disjoint: true`, `complete: false`, and a populated `uncoveredFraction`. With no
   measurement supplied, both fields are `null` — never `false`.
9. **Discriminator/subtype reconciliation.** A discriminator value with no corresponding
   subtype table, and a subtype table with no corresponding discriminator value, both appear
   in `evidence` rather than being dropped or causing rejection.
10. **Proposal integrity (§5.1).** `merge_into` on a bundle that already carries subclass
    edges adds proposals without rewriting or removing any existing edge.

Fixtures live here and are consumed by both analyzers' test suites, so a divergence in either
consumer fails against the same expectations.

---

## 10. Open decisions

- **Package name.** `conceptual-taxonomy` is a placeholder. Alternatives:
  `schema-abstractions`, `conceptual-abstractions`.
- **Are abstract classes emitted into `conceptualSchema.entities`, or a separate block?**
  Emitting as entities makes existing consumers pick them up free, but risks a naive consumer
  treating `Account` as a queryable table/collection and finding none.
  *Recommendation: `conceptualSchema.entities` with `abstract: true` and no
  `physicalMapping.entities` entry — the absent mapping is the natural signal. Both analyzers'
  mapping-grounding validators must be taught to expect it rather than flag it ungrounded.*
- **Does the library own the `aql_class_extent` / SQL-view equivalent?** No — extent
  compilation is paradigm-specific and belongs in each analyzer's mapping class. The library
  supplies `realizations`; the analyzer compiles it.
- **Versioning.** Both analyzers are pre-1.0 and pin their dependencies. This adds a third
  version to coordinate; the mitigation is that its input is a frozen bundle shape, so it
  changes far less often than either analyzer.
- **Union types / categories — deferred, but named.** In ER terms the dual of specialization
  is a *category* (union subtype): a class that is a subset of the **union** of several
  unrelated supertypes — `Owner ⊑ Person ⊔ Company`. Relationally this surfaces as a
  polymorphic association (an `owner_type` + `owner_id` column pair with no declared FK,
  because the target table varies by row); in ArangoDB it surfaces as an edge collection whose
  `_from` spans several unrelated vertex collections. `owl:unionOf` is the natural target.
  This is a genuinely different detector — it generalizes over *relationship endpoints* rather
  than property sets — and neither analyzer models it today. Out of scope for v0.1; recorded
  so it is not mistaken for something the specialization work already covers.
