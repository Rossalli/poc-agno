---
name: spec-quality
description: Padrões de qualidade e checklists para escrever especificações de software completas e consistentes
---

# Spec Quality Standards

Use this skill whenever you are writing a business or technical specification.
Load the appropriate checklist from references before generating your output.

## When to use

- `get_skill_reference("spec-quality", "references/business-checklist.md")` before writing a business spec
- `get_skill_reference("spec-quality", "references/tech-checklist.md")` before writing a technical spec

## Core rules

### Language
- Use active voice: "The system shall…" not "It will be…"
- Define every domain term on first use
- Avoid vague adjectives: fast, easy, flexible, scalable, robust — always quantify

### Completeness
- Every functional requirement must have at least one acceptance criterion
- Every user role must list its permissions explicitly
- Every edge case must be explicitly stated, never implied

### Consistency
- Pick one term per concept and use it everywhere (user vs customer, order vs request)
- All requirements must trace back to at least one objective
- Section numbering must be sequential with no gaps

### Structure
Specifications must follow the section order defined in the relevant checklist.
Do not add sections not in the checklist without justification.
