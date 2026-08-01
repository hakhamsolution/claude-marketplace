# Formula Examples

Use these patterns when a formula removes repeated manual calculation. Adapt property names to the target schema instead of copying blindly.

## Contents

- Formula rules
- Due and schedule patterns
- Workflow patterns
- Finance patterns
- Pipeline patterns
- Data quality patterns
- When not to use a formula

## Formula rules

- Prefer formulas that interpret existing source fields, not formulas that compensate for weak modeling.
- If the value depends on related records, roll up the numeric or date source first, then apply a formula.
- Keep formulas readable. If one formula becomes hard to explain, the model is probably wrong.

## Due and schedule patterns

### Overdue label

Use when the record has a single due date and completion status.

```notion
if(
  and(not empty(prop("Due")), prop("Status") != "Done", prop("Due") < now()),
  "Overdue",
  ""
)
```

### Days until due

Use for sorting urgency on open work.

```notion
if(
  empty(prop("Due")),
  "",
  dateBetween(prop("Due"), now(), "days")
)
```

### This week flag

Use for operational views that should stay fast to scan.

```notion
if(
  empty(prop("Due")),
  false,
  formatDate(prop("Due"), "GGGG-[W]WW") = formatDate(now(), "GGGG-[W]WW")
)
```

## Workflow patterns

### Ready to start

Use when a task depends on status plus a planned start date.

```notion
and(
  prop("Status") = "Not started",
  not empty(prop("Start")),
  prop("Start") <= now()
)
```

### Needs follow-up

Use in CRM or account management when the next touch date is structured.

```notion
and(
  prop("Status") != "Closed",
  not empty(prop("Next Touch")),
  prop("Next Touch") <= now()
)
```

### Stale record

Use when the user needs attention on records with no recent activity.

```notion
if(
  empty(prop("Last Activity")),
  true,
  dateBetween(now(), prop("Last Activity"), "days") > 14
)
```

## Finance patterns

### Remaining budget

Use after rolling up actual spend to the budget record.

```notion
prop("Budgeted Amount") - prop("Actual Spend")
```

### Variance label

Use for simple budget health signaling.

```notion
if(
  prop("Actual Spend") > prop("Budgeted Amount"),
  "Over budget",
  "Within budget"
)
```

### Outstanding amount

Use on invoices or expense reimbursement records.

```notion
max(prop("Total Amount") - prop("Paid Amount"), 0)
```

## Pipeline patterns

### Weighted value

Use when stage probability is stored as a number.

```notion
prop("Amount") * prop("Probability")
```

### Deal health bucket

Use when the pipeline needs a simple operator-facing signal.

```notion
if(
  prop("Stage") = "Closed Won",
  "Won",
  if(
    prop("Stage") = "Closed Lost",
    "Lost",
    if(prop("Next Touch") < now(), "At risk", "Active")
  )
)
```

## Data quality patterns

### Missing owner flag

Use for workflow hygiene on records that should always have an owner.

```notion
empty(prop("Owner"))
```

### Missing relation flag

Use when a record must be linked to a parent entity such as project, client, or vendor.

```notion
empty(prop("Project"))
```

### Record completeness

Use when the operator needs one lightweight readiness signal.

```notion
if(
  and(
    not empty(prop("Owner")),
    not empty(prop("Due")),
    not empty(prop("Status"))
  ),
  "Complete",
  "Missing fields"
)
```

## When not to use a formula

- Do not use a formula when a status property would be clearer.
- Do not use a formula to mirror text that should come from a relation.
- Do not use a formula to replace a proper transaction table.
- Do not stack long nested formulas where a rollup plus short formula would be clearer.
