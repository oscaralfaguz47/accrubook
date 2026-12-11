# Domain docs

How the engineering skills consume this repository's domain documentation. The layout is
single-context: one glossary and one set of ADRs for the whole product.

## Before exploring, read these

- **`CONTEXT.md`** at the repository root: the glossary of domain terms (tenant, time entry,
  approval, payment run, ledger entry, ...) and how they relate.
- **`docs/adr/`**: read the ADRs that touch the area you are about to work in. ADRs are numbered
  (`NNNN-kebab-title.md`, format in ADR 0001) and never rewritten: a new decision supersedes an
  old one with a new ADR, and the old one is marked as superseded.

If `CONTEXT.md` does not exist yet, proceed without it and do not suggest creating it up front.
`/domain-modeling` creates it when the first terms are settled, at the start of Slice 1.

## File structure

```
/
├── CONTEXT.md          <- domain glossary (created by /domain-modeling)
├── docs/
│   ├── adr/            <- architecture decisions, 0001 onwards
│   └── agents/         <- how the engineering skills use this repository
├── backend/            <- Django apps, one per bounded area (core/, currencies/, ...)
└── frontend/src/features/<feature>/
```

## Use the glossary's vocabulary

When your output names a domain concept (an issue title, a model, an endpoint, a test name), use
the term as defined in `CONTEXT.md`. Do not drift to synonyms the glossary explicitly avoids. If
the concept is missing from the glossary, either the project does not use that language
(reconsider) or there is a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, say so explicitly rather than silently overriding it:

> _Contradicts ADR 0003 (synchronous Django on WSGI), but worth reopening because..._
