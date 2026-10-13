# Project goal

Build a pipeline that, given:

1. A set of **DRDs / DMN decision tables** encoding real business rules (a decision's inputs, its hit policy — e.g. FIRST/UNIQUE/COLLECT — and its rule rows), and
2. A **database schema** the same business rules are meant to be checked against (tables, columns, primary keys, foreign keys),

produces a **concrete database instance** (real rows, real values, satisfying real schema constraints — primary keys, foreign keys, not-null columns, etc.) that exercises as many of the decision tables' individual rule branches as possible. "Exercising a branch" means: at least one real, valid case exists in the database for which that specific rule (and no higher-priority rule, respecting the decision's own hit policy) is the one that fires.

This is a **test-data generation** problem: rather than hand-writing test databases for every business rule by hand, the database itself is *searched for*.

## The search

Use a **multi-objective / many-objective search** (one objective per compiled rule branch, activated dynamically) to evolve a population of candidate databases (or database fragments) toward maximum branch coverage. The search should track, across generations, the best individual(s) found so far for each objective (an archive), since a single final population member is unlikely to cover every branch alone.

## Two open design questions on how the final database gets assembled

These are **not resolved by this prompt** — they are decisions for whoever builds this to make and justify:

1. **Archive-merge vs. archive-as-is.** Once the search finishes, do you *merge* every objective's own best-found individual (from the archive) into one combined final population/database — reconciling any overlaps or conflicts between them — or do you keep the archive's entries **separate**, each its own thing, without merging them together?
2. **One database vs. many.** Do you materialize **a single combined database** that (ideally) covers every objective at once, or do you materialize **one database per individual** (i.e., per archived best-solution), each checked independently for which objectives it covers?

Both axes are real trade-offs (coverage density vs. correctness risk of merging conflicting data; a single artifact vs. many smaller ones) and should be considered/compared, not assumed.

## Repair

Because a database is a highly constrained structure (primary keys must be unique, foreign keys must point at rows that exist, not-null columns must have a value, etc.), a candidate produced or mutated during search will often violate some of these constraints incidentally. Some mechanism to **repair** a candidate back into a schema-valid state (before it's scored or materialized) will likely be necessary. This prompt deliberately does not say how — that is left to the builder's own design.

## Independent validation

Because the search's own claim that it has "covered" a rule branch is a heuristic produced by its own fitness/objective machinery, that claim needs to be **independently checked**: given the final generated database (or databases) and the original decision tables, a second, separate component should re-derive — from the real data alone, using the decision tables' own real semantics (hit policy, condition evaluation, decision chaining if one decision feeds another) — whether each claimed rule branch is actually the one that fires for some real case in that database. This validator should be built independently of the search's own internal bookkeeping, so it can catch cases where the search's claimed coverage doesn't actually hold up against the real, materialized data.

## What's attached

Two real case studies to use as the DRDs/decision tables + schema input for this pipeline:

- **OpenMRS** — an open-source medical records system. DMN decision tables covering patient identifiers, concepts/observations, encounters, program enrollment, and more, plus its full relational schema.
- **FLEX2** — a university/academic-records system. DMN decision tables covering academic standing, course registration/replacement, grading and attendance, graduation eligibility, and more, plus its full relational schema.

(Files listed separately below this prompt.)
