---
name: recommendation-ranking-optimization
description: Recommendation ranking and scoring reference. Load before writing score normalization, popularity penalties, weighted aggregation, cold-start fallback, or explainability logic — turning raw algorithm output into a final ranked list.
user-invocable: false
---

## Purpose

This skill specifies how raw collaborative/GDS scores are refined into a final, normalised ranked list balancing accuracy, popularity, and relevance. It consumes scores from `cypher-collaborative-filtering` and `neo4j-gds-algorithms` and emits the list returned to the backend.

---

## Normalization (mandatory)

Every component score is scaled to **[0.0, 1.0]** before aggregation — components on different scales cannot be summed meaningfully. Use min-max over the candidate set:

```cypher
WITH collect({movieId: movieId, raw: rawScore}) AS rows
WITH rows,
     reduce(mn = 1e18, x IN rows | CASE WHEN x.raw < mn THEN x.raw ELSE mn END) AS mn,
     reduce(mx = -1e18, x IN rows | CASE WHEN x.raw > mx THEN x.raw ELSE mx END) AS mx
UNWIND rows AS row
WITH row.movieId AS movieId,
     CASE WHEN mx = mn THEN 0.0 ELSE (row.raw - mn) / (mx - mn) END AS normScore
```

The final score returned to the backend is always in [0, 1].

---

## Weighted Aggregation

Combine the normalised components with explicit, tunable weights:

```
final = wC·collaborativeScore        // peers / GDS similarity
      + wR·contentScore              // genome-tag relevance match
      − wP·popularityPenalty         // de-bias blockbusters
```

| Component | Source | Default weight |
|---|---|---|
| Collaborative | `cypher-collaborative-filtering` / GDS | `wC = 0.6` |
| Content relevance | `:HAS_TAG_RELEVANCE` genome scores | `wR = 0.3` |
| Popularity penalty | rating count | `wP = 0.1` |

Weights are parameters/config, never hardcoded literals scattered in queries. Surface any ambiguity in the intended weighting rather than guessing.

---

## Popularity-Bias Mitigation

Blockbusters everyone rates crowd out "hidden gems". Penalise by inverse log of total ratings (read the pre-aggregated count from the `:Movie` node per `graph-performance-optimization`):

```
popularityPenalty = 1.0 / log(10 + ratingCount)
```

This dampens, not eliminates, popular titles — high-quality popular movies still surface, just without an unfair monopoly.

---

## Cold-Start Fallback

When the target user has too few ratings for reliable CF, route to a fallback instead of returning an empty list:

| Signal available | Fallback |
|---|---|
| Some genre affinity | Top-rated in the user's preferred genres |
| Louvain community (GDS) | Popular items in the user's interest community |
| Nothing | Globally trending / top genome-relevance titles |

The fallback path is selected by the service, but its ranking still passes through normalization.

---

## Explainability

Capture the path that produced each recommendation so the frontend can show "why":

```cypher
// e.g. (target)-[:RATED]->(m)<-[:RATED]-(peer)-[:RATED]->(rec)
RETURN rec.movieId AS movieId, finalScore AS score,
       collect(DISTINCT peer.userId)[0..3] AS becausePeers,
       [(rec)-[:IN_GENRE]->(g) | g.name] AS sharedGenres;
```

Return a compact reason payload alongside the score — never the raw traversal.

---

## Boundaries

- Final scores are always normalised to [0, 1] before leaving this layer.
- Weights, penalty constants, and cutoffs are configurable parameters, not magic numbers.
- A cold-start user must receive a ranked fallback, never an empty/raw result.
- Scoring ambiguities are surfaced to the Orchestrator, not silently assumed.
