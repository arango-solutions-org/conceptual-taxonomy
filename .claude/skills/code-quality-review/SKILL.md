---
name: code-quality-review
description: Run the periodic repo-wide quality audit of conceptual-taxonomy — duplicate code, hardwired values, security and robustness to hostile or malformed bundles, documentation drift from code, duplicated content across documents, and whether every promise in docs/SPEC.md is implemented and tested — across the whole tree rather than one diff. Produces a ranked report plus a remediation plan grouped into PR-sized units. Use when asked for a code quality review, a codebase audit, a security review of the whole repo, a documentation or spec audit, or a check for drift, duplication, hardcoded values or doc redundancy; and before a release. NOT for reviewing a single PR or diff — that is the built-in `/code-review`.
---

# Code Quality Review

The periodic whole-repo audit. `/code-review` looks at one change; this looks at the
codebase, in six dimensions, and is meant to be run every few weeks or before a release.

## Invocation

`/code-quality-review` — all six dimensions.
`/code-quality-review security` (or `duplication`, `hardwired`, `docs`,
`docs-duplication`, `spec`) — one.

The audit is read-only. Report first; change code only when asked to.

## The rule that makes it worth running

**Verify every finding against the source before reporting it, and say which ones you
executed.** A review that reports plausible findings is worse than no review: it costs a
maintainer the time it takes to discover the claim was inferred. Quote `file:line` you
have actually opened. Where a claim is reproducible, reproduce it and paste the output.
Where it is not, say what you read and what remains assumption.

This library is one pure function with no I/O, so almost every claim about it can be run:
build a small bundle, call `discover_abstractions`, show the result.

Lines marked **lead** are places to look, not findings. Some may have been fixed since
they were written. Check them like anything else.

## Method

0. Audit what is on GitHub, not a stale checkout: `git fetch origin`, then
   `git log HEAD..origin/master`. If that lists anything, audit `origin/master` instead.
1. Read `README.md`, `docs/SPEC.md` and `fixtures/README.md`. They say what is deliberate,
   and which bugs have already been found and why the fix has the shape it has.
2. Check what is already known, and report it as known rather than new:

   ```sh
   gh issue list
   gh pr list --state all --limit 20
   ```

3. Run the checks, so the audit starts from a known state. In an environment with
   `pip install -e ".[dev]"`:

   ```sh
   ruff check .
   ruff format --check .
   mypy conceptual_taxonomy
   pytest -q
   D=$(mktemp -d) && python -m build -o "$D" && python -m twine check --strict "$D"/*
   ```

   `.github/workflows/` says which of these run on a pull request and which only on a
   release tag. Report a check that nothing runs before a merge.
   Do not run `scripts/publish.sh` without `--check`: it uploads to PyPI. Even `--check`
   deletes `dist/`. Do not open `.env`; it holds publishing tokens.
4. Read all of `conceptual_taxonomy/`. It is small enough to read in full, so do that
   rather than sampling. If you split the work between subagents, give each one the repo
   context below and verify its headline claims yourself.
5. Rank by consequence, distinguish deliberate design from drift, skip trivia, and state
   what came up clean.

Put scratch scripts outside the repository.

### 1. Duplicate code

Above all, **copies that have already drifted**: a rule applied in one and missing in its
twin. **Leads:**

- name normalization: `norm` inside `_match_entities_to_values` (`discover.py`) and
  `normalize_field` (`normalize.py`);
- a group's intent, computed in `discover_abstractions` and again in `_assemble`;
- `head_noun`, called with `min_head_noun_len` in `_assemble` and without it in `_score`;
- `evidence["suppressedBoilerplate"]`, set in `_score` and overwritten in `_assemble`;
- finding the smallest containing group: `smallest_container` in `_assemble`, and
  `immediate_parent` in `fca.py`, which nothing called when this was written;
- dead weight: `Schema.property_order` and `Schema.props`.

### 2. Hardwired values

Thresholds, confidences, versions. A named constant or option with its reason beside it
is fine. The sharpest findings are **a value and a copy of it that can disagree**, and
**an option that does nothing**. **Leads:**

- the key-containment threshold, written as a literal in `discover_abstractions` rather
  than being a `TaxonomyOptions` field;
- the confidence increments, penalty, floor and ceiling in `_score` and `_assemble`,
  beside the named table `_MECHANISM_CONFIDENCE`;
- defaults repeated in `fca.concepts`, `head_noun` and `TaxonomyOptions`;
- `TaxonomyOptions.max_depth`: whether anything reads it;
- the version in `pyproject.toml`, `conceptual_taxonomy/__init__.py`, the top entry of
  `CHANGELOG.md` and the status lines in `docs/`.

### 3. Security and robustness

A pure function with no I/O has a small attack surface. Do not inflate it. The bundle
comes from another library that read someone's database, so entity and property names,
sizes and shapes are not under this library's control. In order:

1. **Release credentials.** `scripts/publish.sh` handles a PyPI token: check it cannot be
   printed, passed on a command line, committed, or packed into the sdist. Then
   `.github/workflows/release.yml`: job permissions, how actions are pinned, what the `pypi`
   environment requires, and whether a tag must be on `master`.
2. **Input that hangs the caller.** Concept closure is exponential in the worst case.
   Check that `max_concepts` bounds *time*, not only the size of the result, and time a
   wide, dense bundle. Do not guess.
3. **Malformed input**: wrong types, missing keys, duplicate entity names, an explicit
   discriminator mapping to an entity that does not exist, a parent listed as its own
   child. Say for each whether it raises, is ignored, or yields a wrong answer. Silently
   wrong is the worst of the three; `_coerce` dropping an input it cannot build is a
   **lead**.
4. **Mutation**: neither `discover_abstractions` nor `merge_into` may alter the caller's
   bundle, and the result should not share mutable state with it.
5. **Packaging**: what the sdist and wheel contain.

Demand a concrete path: who controls the input, and what they get. Label anything without
one as hardening rather than a vulnerability.

**This repository is public. Never put an unfixed vulnerability in an issue, PR, commit
or file here.** Report it to the user only.

### 4. Documentation consistency

Docs against code: a documented name, default, field, count, path or guarantee the source
no longer matches. `README.md` matters most, because it is also the PyPI page. Then the
docstrings, `docs/SPEC.md`, `fixtures/README.md`, and the latest part of `CHANGELOG.md`.
Released changelog entries are history: do not rewrite them. **Leads:**

- the boilerplate threshold in SPEC §4.2 against its own preamble and `TaxonomyOptions`;
- how many encodings SPEC §3 says there are, in its heading, its text and its table;
- how many tests each document claims;
- result types and options in the SPEC §8 sketch;
- `docs/RELEASING.md` against `release.yml` and `scripts/publish.sh`, and the range of
  lines the script's `--help` prints;
- the version and "next decision" text in `docs/CROSS-REPO-PLAN.md`.

Check the guarantees as claims, not prose, by running them:

- **Same input, same output.** Run in separate processes with different `PYTHONHASHSEED`
  values, on shuffled entities, and on a bundle large enough to reach `max_concepts`. A
  repeat inside one process proves nothing about set ordering. **Lead:** when this was
  written, output varied by hash seed once the cap was reached.
- **`merge_into` is additive.** Include merging twice, and a bundle that already carries
  subclass edges.
- **Unmeasured constraints are `None`, never `False`.**
- The README's examples, against real output.

### 5. Duplicate content across documents

Docs repeating *each other*, which produces dimension-4 drift later. The unit is a
**fact**: a threshold, a count, a rule, a version. Every place it is written is a place it
can rot. Here the facts that recur are the table of encodings, the story of the "claimed
children" bug, the boilerplate rule, the argument for one shared implementation, and the
`FinancialAccount` naming limit.

Some overlap is deliberate: the README is for users, SPEC is the contract, and
`fixtures/README.md` is the plain-language version. For each real finding, name which copy
should be canonical and what the others become: a link, a pointer, or a test that they
agree.

### 6. The spec and its tests

`docs/SPEC.md` is the contract, and two other libraries build against it. Judge it as one:

- **Spec to code.** Every rule is implemented, or marked as not implemented. **Leads:**
  shard-family skipping and `evidence.rejectedParents` (§6), mechanism precedence between
  conflicting parents (§6), the shared-vocabulary signal (§4.2), and `source: "llm"` on
  renamed classes (§4.4).
- **Code to spec.** Behaviour a consumer relies on is stated there: `evidence.lowContrast`,
  `max_concepts`, the `subClassOfProposals` key.
- **Spec to test.** Walk the ten acceptance criteria in §9 and name the test for each, or
  say there is none. For each test, ask whether it would fail if the rule were broken.
- **Consistency is not correctness.** Encodings that agree can all be wrong. Note where a
  test compares encodings with each other but not with the expected answer.
- **Readability and bloat.** Superseded text left beside its replacement, and history that
  belongs in the changelog.

## Prefer a test over a finding

A finding that can be checked mechanically should become an assertion that fails, rather
than a paragraph someone has to rediscover. **Verify it fails without its fix**: a guard
nobody has watched fail is not yet a guard.

Already guarded in `tests/test_layout_invariance.py`, so do not propose again: identical
shape across the eight encodings, the shared/partial split, boilerplate suppression, no
competing parent, unmeasured constraints, the no-contrast schema, and placeholder names
not leaking the layout. Read the test before relying on it; each covers only the fixture
it runs on. `tests/test_publish_script.py` guards what `scripts/publish.sh` refuses to upload.

## Repo context

- A small typed Python library with no runtime dependencies. `normalize.py` reads the
  bundle, `fca.py` finds concepts, `naming.py` names them, `discover.py` orchestrates,
  `types.py` holds inputs, options and results.
- Layout invariance is the headline requirement: the same concepts must come out whatever
  the storage layout. A change that breaks it is a defect, however tidy.
- Deliberate, and each the fix for a real bug. Do not propose undoing them:
  - boilerplate is measured on the normalized view, not the raw bundle;
  - boilerplate is suppressed when reporting, not before concept analysis;
  - a candidate is dropped only when its extent equals an explicit parent's child set;
  - `fca.concepts` has no upper bound on extent.
- "Not in scope" in the README is the scope. Database access, foreign-key inference, query
  generation and consistency checking are not missing features.
- `arangodb-schema-analyzer` and `relational-schema-analyzer` depend on this package. Say
  when a fix changes the API, the output shape, a generated class name or a confidence;
  each needs a changelog entry.
- Keep names of customers, hosts and private documents out of anything the review writes
  into the tree, a commit, an issue or a PR. If the tree already holds one, report it to
  the user privately.

## Known clean

- **2026-12-28, `e20245b`.** For all eight encodings, output matches the fixture's `expected`
  classes, edges and properties, with the middle class renamed. `scripts/publish.sh` does not
  print the token or pass it as an argument. Synthetic bundles of up to 3,000 entities finish
  in under a second, with the default `max_concepts`.

After a run, propose an
entry here with the date, the commit, and what was verified, so the next run can skip
what has not moved since (`git log <commit>.. -- <path>`). Record only what was checked,
and nothing about an unfixed vulnerability. Do not copy an entry from another
repository's version of this skill: it describes other code.

## Output

Two parts, and the second is the one that gets acted on.

### The report

Ranked by consequence, most severe first, leading with the single thing to fix today. Say
what is healthy before what is broken: it is context for how much the findings mean.

For each finding: `file:line`, the defect in one sentence, the scenario in which it
bites, the fix, and **whether you verified it by execution or it remains inference**.
Never blur those two.

### The plan

Group the findings into PR-sized units of one concern each: small enough to review in
five minutes, reversible, and passing the suite alone. Then:

- **Order them**, and say why: which must land first, and which are independent.
- **For each unit, say whether it becomes a test or stays a prose finding.**
- **Separate the mechanical from the judgment calls**, because the second kind needs a
  decision from someone.
- **Say what you are deliberately not proposing**, and why.

Give both in your reply. Do not commit the report. Then offer to open the units as
separate PRs, holding back anything the security section says to keep private.
