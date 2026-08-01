# Relation Anti-Patterns

Use this reference as a schema smell check before finalizing or refactoring a Notion system.

## Contents

- Mega-database disguised as flexibility
- Text field plus relation for the same entity
- Multi-select used as a fake relation
- One relation trying to mean multiple roles
- Relation explosion
- Symmetric but meaningless relations
- Optional relation that is actually mandatory
- Duplicate relations with overlapping meanings
- Circular dependency in core data entry
- Dashboard database that copies source data
- Child records linked to too many parents
- Relation used where select is enough
- Review checklist

## 1. Mega-database disguised as flexibility

Smell:

- one database mixes projects, tasks, meetings, expenses, notes, and invoices

Why it fails:

- statuses stop meaning one thing
- required properties vary wildly by row type
- views become complex and brittle

Better pattern:

- split by record lifecycle and relate the databases

## 2. Text field plus relation for the same entity

Smell:

- both `Client Name` text and `Client` relation exist on the same record

Why it fails:

- names drift
- filters and rollups break trust

Better pattern:

- keep one authoritative relation and derive names from it

## 3. Multi-select used as a fake relation

Smell:

- `Vendors`, `Campaigns`, or `Products` stored in multi-select

Why it fails:

- impossible to attach metadata, owners, or history
- reporting becomes string matching

Better pattern:

- create a real master database and relate to it

## 4. One relation trying to mean multiple roles

Smell:

- one `Person` relation is used for requester, assignee, approver, and reviewer

Why it fails:

- semantics are ambiguous
- automations and filters become unreliable

Better pattern:

- use separate relations such as `Requester`, `Assignee`, and `Approver`

## 5. Relation explosion

Smell:

- every operational database links to nearly every other database

Why it fails:

- data entry burden rises
- users stop knowing which link is authoritative
- rollups become noisy and slow to reason about

Better pattern:

- keep a narrow spine such as `Project -> Task -> Expense`
- add links only when they answer a real workflow or reporting need

## 6. Symmetric but meaningless relations

Smell:

- generic properties like `Related Item` or `Connected To`

Why it fails:

- nobody knows what the relationship means
- the same record may be linked for conflicting reasons

Better pattern:

- name the business meaning explicitly, such as `Parent Project`, `Source Campaign`, or `Paid By`

## 7. Optional relation that is actually mandatory

Smell:

- tasks can exist without a project even though all reporting assumes projects

Why it fails:

- orphan records accumulate
- dashboard totals become misleading

Better pattern:

- make the relation operationally required and add a quality-check view for blanks

## 8. Duplicate relations with overlapping meanings

Smell:

- both `Client` and `Account` point to the same database without a clear semantic difference

Why it fails:

- users choose inconsistently
- downstream rollups disagree

Better pattern:

- keep one property unless the roles are materially different and explicitly defined

## 9. Circular dependency in core data entry

Smell:

- record A cannot be created without B, and B cannot be created without A

Why it fails:

- operators invent placeholder records
- setup order becomes fragile

Better pattern:

- define a clean build order and allow one side to be created first

## 10. Dashboard database that copies source data

Smell:

- a separate `Dashboard` database manually mirrors totals, counts, or status summaries

Why it fails:

- summary data drifts immediately
- maintenance cost grows with every schema change

Better pattern:

- use linked views, rollups, and formulas on source records
- create a reporting database only when reports themselves need lifecycle management

## 11. Child records linked to too many parents

Smell:

- one expense links to multiple projects because allocation is unclear

Why it fails:

- totals double count
- ownership becomes disputed

Better pattern:

- keep one primary parent and use a separate allocation model only when splits are real business requirements

## 12. Relation used where select is enough

Smell:

- `Priority`, `Region`, or `Stage` modeled as related databases without metadata needs

Why it fails:

- unnecessary clicks and schema clutter

Better pattern:

- use `status` or `select` unless the category itself needs notes, ownership, or reporting across systems

## Review checklist

Before approving the schema, check:

- Does each relation have one clear business meaning?
- Would removing this relation break a real workflow or report?
- Is any text field duplicating a related entity?
- Can operators understand which relation is required at record creation time?
- Are any relations present only because the design is trying to avoid making a clean split?
