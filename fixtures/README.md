# The worked example

One made-up bank schema, written out the eight ways a database can store the same
subclass structure — plus the one answer all eight should produce.

That's all this is. Example data in, expected answer out.

## The example

Four kinds of account. Every account has an id, name, description, and balance. The three
banking ones also have a routing number. Each kind then has its own extras:

| Class | Own properties |
|---|---|
| `Account` (parent) | accountId, name, description, balance |
| ├ `FinancialAccount` | + routingNumber |
| │ ├ `MortgageAccount` | + principal, termMonths, monthlyPayment |
| │ ├ `CheckingAccount` | + overdraftLimit |
| │ └ `SavingsAccount` | + apy |
| └ `InsuranceAccount` | + premium, policyNumber |

Two other entities are in the schema — `Customer` and `Transaction` — for two reasons.
Every account links to a customer, which is a corroborating signal. And they carry
`createdAt` / `updatedAt` too, so those count as boilerplate across the whole schema and must
get suppressed rather than mistaken for a shared property core.

`monthlyPayment` is deliberately on only one subclass. It is the property that must land in
`partialProperties`, because "total monthly payment across all accounts" reads only mortgages
and would silently under-report.

## The eight ways to store it

| # | Where | How |
|---|---|---|
| 1 | SQL | one `accounts` table, `account_type` column says which kind |
| 2 | SQL | an `account` table plus four subtype tables, joined on shared primary key |
| 3 | SQL | four separate tables, common columns copied into each, no parent table |
| 4 | Arango | one `accounts` collection, `type` field says which kind |
| 5 | Arango | four separate collections, no parent |
| 6 | Arango | an `accounts` collection plus four subtype collections sharing its `_key`s |
| 7 | SQL | #2 **plus** an `account_type` discriminator on the parent (the ER pattern) |
| 8 | Arango | #6 **plus** a `type` discriminator on the parent collection |

## What "the same answer" means

All eight must produce the same classes, the same parent-child edges, the same
`sharedProperties`, and the same `partialProperties`.

Some fields are *allowed* to differ, because they describe the storage or the strength of the
evidence rather than the concept:

- `realizations` — which tables or collections back each class
- `synthesized` — whether the parent already existed or had to be invented (#3, #5). The
  shared table or collection of #1 and #4 counts as existing
- `disjoint` / `complete` — not known without a type column or a key comparison (#3, #5)
- `mechanism`, `confidence`, `discriminator`, and the unmatched lists in `evidence` — what the
  answer rests on

Anything else differing means the design is wrong.

## What this already caught

The spec said: when a real parent table exists, mark its children "claimed" and exclude them
from further concept discovery.

Run that against encoding #7. The `account` table claims all four subtypes, so the search
never looks inside that group — and `FinancialAccount` is never found. #7 comes out two levels
deep, #3 comes out three levels deep, and the whole premise fails on the first example.

The fix is narrower suppression: only drop a candidate class whose members are *exactly* an
existing parent's children. In #7, `{Mortgage, Checking, Savings}` is not the same set as
`{Mortgage, Checking, Savings, Insurance}`, so `FinancialAccount` survives while the duplicate
`Account` is correctly dropped. Verified against both encodings below.

Found for the price of writing a JSON file. That is the entire argument for doing this first.

## What implementing it then caught

**Two more bugs, same shape — the physical layout leaking into the conceptual answer.**

*Boilerplate was measured on the wrong thing.* A property counts as boilerplate if most
entities carry it. But in encodings #2 and #7 the parent table holds `createdAt` and the four
children don't, while in #3 all four children hold it — so the same schema gave different
answers depending on how it was stored. Frequency has to be measured *after* the parent's
properties are pushed down into the children. (The threshold also moved from 0.6 to 0.9;
`name` sits on two thirds of entities here and is a real shared property, not noise.)

*Placeholder names leaked too.* The middle class came out `AccountByRoutingNumber` in one
encoding and `AccountByAccountId` in another, because its name was derived from whatever the
parent happened to store locally. Now every group's property set is computed the same way
before naming, so all eight agree.

## One thing the example cannot give you

`FinancialAccount` is **not** derivable without an LLM. All four subtypes end in `Account`, so
name morphology yields `Account` for the middle layer too — a collision. The deterministic
answer is the structural placeholder `AccountByRoutingNumber`: correct shape, awkward name.

That is mechanism 4.4's entire job, and it is why the tests compare *structure* — which
entities group together, how the groups nest, which properties are shared vs. partial — and
check naming separately with a stub namer. Read the expected `FinancialAccount` /
`InsuranceAccount` names below as the intended end state with an LLM configured, not as what
the deterministic layer produces on its own.

## Files

- `account-taxonomy.json` — the eight inputs and the expected answer, in one file
- `../tests/test_layout_invariance.py` — compares the eight answers with each other
- `../tests/test_spec_acceptance.py` — compares each of them with the expected answer
