---
name: data-model-design
description: Data model design methodology. Load when producing the data model section — deriving entities and relationships from requirements, applying normalisation principles, and specifying metadata and ownership fields.
user-invocable: false
---

## Purpose

The data model defines the entities the application stores, the relationships between them, and the constraints that govern their integrity. It is derived from requirements — not invented — and written at a level of abstraction a backend writer can implement directly, regardless of the underlying persistence technology.

---

## Derive from requirements, not implementation

Every entity must trace to a requirement. For each entity, state:
- What real-world concept it represents
- Which requirement justifies its existence
- Which other entities it is related to and why

Do not invent entities that have no corresponding requirement. Do not defer entity definition — if the requirement is in scope, the entity must be in the model.

---

## Normalisation principles

Apply normalisation systematically to every entity. State any deliberate deviations explicitly with a documented rationale.

### First Normal Form (1NF)
- Every column contains **atomic** (indivisible) values — no lists, arrays, or comma-separated values stored in a single column
- Every column contains values of a single, consistent type
- Every row is uniquely identifiable by a primary key
- No repeating groups — if a concept repeats, it belongs in a related table

### Second Normal Form (2NF)
- The table is in 1NF
- Every non-key attribute is **fully functionally dependent** on the entire primary key — no partial dependencies
- Partial dependencies arise only with composite keys: if an attribute depends on part of the key but not all of it, it belongs in a separate table keyed on that part

### Third Normal Form (3NF)
- The table is in 2NF
- No **transitive dependencies** — a non-key attribute must not depend on another non-key attribute; it must depend directly on the primary key
- If attribute C depends on attribute B, which depends on key A, then C belongs in a separate table keyed on B

### Deliberate denormalisation
Any deviation from 3NF must be documented: what is denormalized, the specific query performance or operational reason, the update strategy to keep denormalized values consistent, and the inconsistency risk accepted.

---

## Standard metadata fields

Every entity carries these audit fields — **no exceptions**:

| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `createdAt` | Timestamp | Non-nullable, set on insert | When the record was created |
| `updatedAt` | Timestamp | Non-nullable, auto-updated on every write | When the record was last modified |
| `createdBy` | Foreign key → User | Non-nullable | Which user created this record |
| `updatedBy` | Foreign key → User | Non-nullable | Which user last modified this record |

These fields are structural — they are not optional because an entity "probably doesn't need auditing".

For entities with **soft delete** enabled, two additional fields are required:

| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `deletedAt` | Timestamp | Nullable | When the record was soft-deleted; NULL means the record is active |
| `deletedBy` | Foreign key → User | Nullable | Which user performed the deletion |

`deletedAt` and `deletedBy` are always added together — it is never valid to record the time of deletion without recording who deleted it.

---

## User ownership

Every entity that belongs to a specific user must carry a **non-nullable** ownership reference — a `userId` foreign key to the User entity.

This is the enforcement mechanism for the authentication design constraint: every data query must be scoped to the authenticated user. The ownership field is what makes per-user query scoping possible and auditable.

If an entity has no user ownership (e.g. a reference/lookup table or a globally shared resource), state that explicitly so the omission is clearly intentional.

---

## Soft delete

If any requirement calls for deletions to be reversible or for records to be preserved for historical or auditing purposes:

- Add `deletedAt` (nullable timestamp) and `deletedBy` (nullable foreign key → User) to the affected entity
- State explicitly in the model: **all reads must include a `deletedAt IS NULL` filter** unless specifically querying deleted records
- This constraint propagates to every query that reads from soft-deleted entities — document it here so writer agents do not miss it

If soft delete is not required for an entity, state that explicitly.

---

## Relationships

For each relationship between entities, specify:
- **Cardinality** — one-to-one, one-to-many, many-to-many
- **Foreign key placement** — which side carries the reference
- **Nullability** — whether the relationship is optional or required
- **Cascade behaviour on delete** — cascade, restrict, or set null; state it explicitly; never leave it as "database default"

For many-to-many relationships, define the join table with its own primary key, both foreign keys, any additional fields the join itself carries, plus the standard metadata fields.

---

## Output format

Use tables throughout:
1. **Entity table** — one row per entity; columns: name, fields (name · type · nullable), purpose (one line)
2. **Relationship table** — one row per relationship; columns: entities, cardinality, FK side, nullable, on-delete
3. **Constraints table** — metadata fields applied, ownership references, soft-delete decisions, any normalisation deviations (one line each)

No prose paragraphs. The model must be complete enough for a backend writer to implement it directly without making schema decisions.
