# Design Patterns

Use this reference when the user needs help choosing the actual database topology, not just naming properties.

## Contents

- Core split rules
- Pattern 1: Master + transactional spine
- Pattern 2: CRM pipeline stack
- Pattern 3: Project delivery stack
- Pattern 4: Content pipeline mesh
- Pattern 5: Finance operations stack
- Pattern 6: Education or program operations
- Pattern 7: Asset + log separation
- When not to create a new database
- Escalation tests
- Reporting guidance

## Core split rules

- Make an entity its own database when it has its own lifecycle, owner, or reporting need.
- Keep it as a property when it is low-cardinality classification, not an object with history.
- Keep it derived only when it can be computed or rolled up from source records.
- Prefer one clear master database per reusable entity instead of repeated text fields across operational databases.

## Pattern 1: Master + transactional spine

Use when the system revolves around repeatable work tied to reusable entities.

- Master databases: `Projects`, `Clients`, `Team`, `Vendors`
- Transactional databases: `Tasks`, `Meetings`, `Expenses`, `Deliverables`
- Reporting layer: views and rollups, not duplicate summary databases

Use this for:

- operations systems
- agency work
- internal project tracking
- service delivery

Why it works:

- masters stay stable
- transactional records can grow quickly without polluting core entities
- reporting rolls up to projects or clients cleanly

## Pattern 2: CRM pipeline stack

Use when people, organizations, and deals move through distinct lifecycles.

- `Organizations`
- `Contacts`
- `Deals`
- `Activities`
- optional `Accounts` if post-sale ownership differs from pre-sale sales tracking

Default rules:

- separate people from companies unless the use case is tiny
- keep `Activities` separate from `Deals` when calls, emails, meetings, and follow-ups need their own history
- use `Deal Stage` as status, not multi-select tags

## Pattern 3: Project delivery stack

Use when planning and execution need different record units.

- `Projects`
- `Tasks`
- `Milestones` only if milestones need owners, dates, and reporting independent of tasks
- `Meetings` or `Decision Log` only if recurring review history matters

Keep `Milestones` out unless they truly operate as first-class records.
If milestones are just checkpoints, use date properties or grouped views on `Tasks`.

## Pattern 4: Content pipeline mesh

Use when one idea becomes many outputs across channels.

- `Content Ideas`
- `Content Items`
- `Channels`
- `Assets`
- `Performance Logs`

Default split:

- idea = concept backlog
- content item = produced deliverable
- channel = reusable destination like blog, newsletter, LinkedIn, YouTube
- asset = source file or visual package
- performance log = time-series metrics, never a text note on the content item

## Pattern 5: Finance operations stack

Use when spending, vendors, budgets, and payments should not live in one table.

- `Expenses`
- `Vendors`
- `Payments`
- `Budget Buckets`
- optional `Projects` or `Departments`

Default split:

- expense = obligation or line item
- payment = settlement event
- vendor = reusable counterparty
- budget bucket = reporting category with planned amounts

If one expense can be paid in multiple parts, `Payments` must be its own database.

## Pattern 6: Education or program operations

Use when attendance, delivery, and progress are all relevant.

- `Students`
- `Classes` or `Cohorts`
- `Sessions`
- `Materials`
- `Assessments`

Default split:

- class or cohort = enrollment container
- session = actual scheduled occurrence
- material = reusable learning asset
- assessment = evaluated checkpoint

Do not store attendance as free-text notes on classes if per-session reporting matters.

## Pattern 7: Asset + log separation

Use whenever a long-lived object generates repeated events.

- asset-like master: `Facility`, `Animal`, `Machine`, `Property`, `Client`
- log-like transaction: `Maintenance`, `Training Session`, `Inspection`, `Visit`, `Interaction`

This pattern keeps the master record readable while preserving full event history.

## When not to create a new database

Keep it as a property when the value is:

- a fixed classification like priority or source
- a small bounded enum with no independent lifecycle
- only meaningful within one parent record
- not reused across reporting contexts

Examples:

- `Priority` should be a select
- `Species` is often a select unless species itself has managed metadata
- `Invoice Status` should be a status, not a related database

## Escalation tests

Promote a field into its own database if two or more are true:

- it needs its own owner
- it needs its own archive rules
- it appears in multiple databases
- users ask to filter or report on it across contexts
- it will eventually need notes, dates, or attachments

## Reporting guidance

- Prefer rollups onto master entities instead of summary databases that duplicate source records.
- Use dashboards as linked views over source databases.
- Create a reporting database only when reports themselves are first-class records with approvals, snapshots, or publishing workflow.
