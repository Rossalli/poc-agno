# Technical Specification Checklist

## Required sections (in order)

1. **Architecture Overview** — diagram description + component list + data flow summary
2. **Data Models** — one table per entity: Field | Type | Constraints | Description
3. **API Contracts** — per endpoint: Method | Path | Auth | Request body | Response | Error codes
4. **Tech Stack** — table: Layer | Technology | Version | Justification
5. **Non-Functional Requirements** — per NFR: Category | Requirement | Metric | Measurement method
   - Categories: Performance, Scalability, Availability, Security, Observability
6. **Security Considerations** — AuthN/AuthZ model, data encryption at rest/in transit, secrets management
7. **Open Questions** — numbered list of unresolved decisions with owner and deadline

## NFR metric examples (use as reference)

| Category    | Example metric                              |
|-------------|---------------------------------------------|
| Performance | p95 latency < 200ms under 1000 req/s        |
| Scalability | horizontal scaling to 10x load with no code change |
| Availability| 99.9% uptime (< 8.7h downtime/year)        |
| Security    | OWASP Top 10 compliance verified by SAST    |

## Quality gates (verify before submitting)

- [ ] Every business requirement from spec-b.md maps to at least one component
- [ ] Every API endpoint has error cases documented
- [ ] NFRs have measurable metrics (no "should be fast")
- [ ] Security section covers AuthN, AuthZ, and data encryption
- [ ] Open Questions section is present (even if empty)
- [ ] Tech stack versions are pinned
