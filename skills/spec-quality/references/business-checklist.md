# Business Specification Checklist

## Required sections (in order)

1. **Summary** — 1 paragraph max. What problem does this solve and for whom?
2. **Objectives** — bullet list; each item starts with a measurable verb (increase, reduce, enable…)
3. **User Roles** — table with columns: Role | Description | Key Permissions
4. **Functional Requirements** — numbered (FR-001, FR-002…); each with Priority (Must/Should/Could)
5. **Acceptance Criteria** — one or more per requirement, written as "Given / When / Then"
6. **Edge Cases** — numbered (EC-001…); must cover: empty states, concurrency, permission boundaries, data limits
7. **Out of Scope** — explicit list of what will NOT be built in this iteration

## Quality gates (verify before submitting)

- [ ] Every FR has at least one AC
- [ ] Every user role appears in at least one FR
- [ ] No two FRs contradict each other
- [ ] All edge cases link to a specific FR
- [ ] Out of scope list has at least 3 items
- [ ] No vague words (fast, easy, scalable) without a metric
