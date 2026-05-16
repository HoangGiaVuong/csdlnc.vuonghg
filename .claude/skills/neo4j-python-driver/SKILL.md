---
name: neo4j-python-driver
description: Neo4j Python driver reference for the backend data layer. Load when writing connection management, sessions, read/write transactions, Cypher execution, or result mapping — driver lifecycle, transaction functions, parameterised queries, and error wrapping.
user-invocable: false
---

## Purpose

This skill covers the official `neo4j` Python driver API used by the data-access layer. It specifies driver lifecycle, session and transaction usage, parameterised Cypher execution, and how raw driver errors are wrapped before leaving the data layer. It complements `graph-service-layer` (where this layer is called from).

---

## Driver Lifecycle

The `Driver` instance is thread-safe and long-lived — created **once** per process and shared. Never create a driver per request:

```python
# graph/connection.py
from neo4j import GraphDatabase, Driver
from django.conf import settings

_driver: Driver | None = None


def get_driver() -> Driver:
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
        )
    return _driver


def close_driver() -> None:
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None
```

Credentials and URI come from settings/environment, never hardcoded. `close_driver()` is wired to process shutdown.

---

## Sessions and Transactions

A session is short-lived and **not** thread-safe — open one per logical operation using a context manager so it always closes. Use transaction functions, never autocommit, for application queries:

```python
def get_movie(self, movie_id: int) -> dict | None:
    def _work(tx):
        result = tx.run(
            "MATCH (m:Movie {movieId: $movie_id}) "
            "RETURN m.movieId AS movie_id, m.title AS title, "
            "       [(m)-[:IN_GENRE]->(g) | g.name] AS genres",
            movie_id=movie_id,
        )
        record = result.single()
        return record.data() if record else None

    with get_driver().session() as session:
        return session.execute_read(_work)
```

| Operation | Method |
|---|---|
| Recommendation / read query | `session.execute_read(fn)` |
| Update rating / write | `session.execute_write(fn)` |

Transaction functions may be retried automatically — they must be **idempotent** with no side effects outside the transaction.

---

## Parameterised Cypher

**Always** pass values as `$param` arguments. Never use string concatenation or f-strings for user input — this prevents Cypher injection and enables server-side plan caching:

```python
tx.run(
    "MATCH (u:User {userId: $user_id})-[r:RATED]->(m:Movie) "
    "WHERE r.rating >= $min_rating "
    "RETURN m.movieId AS movie_id LIMIT $limit",
    user_id=user_id,
    min_rating=min_rating,
    limit=limit,
)
```

---

## Result Mapping

Convert `neo4j.Record` objects to native Python `dict`/`list`/primitives **inside** the transaction function. Do not return live `Result` or `Record` objects out of the session — they are invalid once the session closes, and the serializer layer must never see driver objects:

```python
def _work(tx):
    result = tx.run("MATCH (m:Movie) RETURN m.movieId AS id, m.title AS title LIMIT $n", n=n)
    return [record.data() for record in result]
```

| Need | API |
|---|---|
| Single row or `None` | `result.single()` |
| All rows | iterate `result` |
| Row as dict | `record.data()` |
| Named field | `record["title"]` |

---

## Error Wrapping

Raw driver exceptions must **not** propagate past the data layer. Catch `ServiceUnavailable` / `SessionExpired` / `Neo4jError` at the boundary and re-raise as typed application errors:

```python
from neo4j.exceptions import Neo4jError, ServiceUnavailable
from graph.errors import GraphServiceError, GraphUnavailableError


def get_movie(self, movie_id: int) -> dict | None:
    try:
        with get_driver().session() as session:
            return session.execute_read(_work)
    except ServiceUnavailable as exc:
        raise GraphUnavailableError("Graph database unavailable") from exc
    except Neo4jError as exc:
        raise GraphServiceError("Graph query failed") from exc
```

Always chain with `from exc`. Callers see only typed `GraphServiceError` subclasses — never Cypher text or driver internals.

---

## Boundaries

- One driver per process; one session per operation; never share sessions across threads.
- All queries parameterised — no string interpolation of inputs.
- Records converted to native data before the session closes.
- No raw driver errors cross the data-layer boundary.
