---
name: neo4j-schema-modeling
description: Neo4j Labeled Property Graph modeling reference for the MovieLens domain. Load before defining node labels, properties, or relationship types — naming conventions, node-vs-property decisions, relationship direction, and the canonical MovieLens graph model.
user-invocable: false
---

## Purpose

This skill defines the Labeled Property Graph (LPG) model for the MovieLens dataset, optimised for path-based recommendation traversals. It specifies the canonical node labels, property placement, relationship types and directions that every ingestion and query script must conform to. It complements `load-csv-ingestion` (how the model is populated) and `graph-performance-optimization` (how it is indexed).

---

## Naming Conventions

| Element | Convention | Example |
|---|---|---|
| Node label | PascalCase, singular | `:User`, `:Movie`, `:Genre`, `:Tag` |
| Property | camelCase | `movieId`, `releaseYear`, `imdbRating` |
| Relationship type | UPPER_SNAKE_CASE, verb | `[:RATED]`, `[:IN_GENRE]`, `[:TAGGED_WITH]` |

Never use generic types like `[:LINKED]` or `[:HAS]` — every relationship is semantic.

---

## Node vs Property Decision

- **Node**: a core entity that is anchored on, traversed from, or shared across many other nodes. `User`, `Movie`, `Genre`, `Tag` are nodes.
- **Property**: an attribute owned by exactly one node and not used as a traversal target. `title`, `releaseYear` are movie properties.
- **Promote to node** when an attribute is shared and used for filtering/grouping. `Genre` is a node (not a `movie.genres` array) because recommendations traverse by genre.
- **No blob nodes**: do not store large free text where it can be atomised into structure.

---

## Canonical MovieLens Graph Model

```
(:User {userId})
   -[:RATED {rating, timestamp}]-> (:Movie {movieId, title, releaseYear})
   -[:TAGGED_WITH {timestamp}]->  (:Tag  {tagId, name})

(:Movie) -[:IN_GENRE]-> (:Genre {name})
(:Movie) -[:HAS_TAG_RELEVANCE {relevance}]-> (:Tag)   // from genome_scores
```

| Label | Key property | Other properties |
|---|---|---|
| `:User` | `userId` (int) | — |
| `:Movie` | `movieId` (int) | `title`, `releaseYear` |
| `:Genre` | `name` (string) | — |
| `:Tag` | `tagId` (int) | `name` |

| Relationship | From → To | Properties |
|---|---|---|
| `:RATED` | `User` → `Movie` | `rating` (float), `timestamp` (int) |
| `:IN_GENRE` | `Movie` → `Genre` | — |
| `:TAGGED_WITH` | `User` → `Tag` (on a Movie context) | `timestamp` |
| `:HAS_TAG_RELEVANCE` | `Movie` → `Tag` | `relevance` (float, 0–1) |

Store interaction metadata (`rating`, `timestamp`, `relevance`) **on the relationship**, never as a separate node — this avoids an extra hop during traversal.

---

## Relationship Direction

Neo4j traverses a relationship in either direction with no performance penalty, so direction is modelled by **natural-language logic**, not query convenience: a user *rates* a movie → `(:User)-[:RATED]->(:Movie)`. Queries then traverse `<-[:RATED]-` to go from movie back to raters. Always declare a direction; never model an undirected relationship.

---

## Graph "Gravity"

`User` and `Movie` are the primary anchors — every recommendation query starts from one of them by key. Model auxiliary entities (`Genre`, `Tag`) as satellites reachable in one hop so that collaborative-filtering paths stay short (`User`→`Movie`→`User`).

---

## Boundaries

- Every node label and relationship type must be justified by the PRD/data model — no speculative or placeholder labels.
- Keys (`userId`, `movieId`, `tagId`) are integers cast at ingestion time, never strings.
- Interaction attributes live on relationships, not as intermediate nodes.
- Do not encode lists that are traversal targets as array properties — promote them to nodes.
