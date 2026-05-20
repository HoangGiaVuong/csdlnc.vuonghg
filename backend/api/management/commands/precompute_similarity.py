"""
Management command: precompute_similarity

Runs the GDS-backed similarity precompute step ONCE, in a single process,
BEFORE gunicorn forks workers.  This eliminates the 8-way race that occurred
when GraphConfig.ready() ran the same step inside every gunicorn worker
(--workers 8), causing concurrent DROP/CREATE on 'recGraph' and producing
0 SIMILAR_TO edges.

Behaviour
---------
- Instantiates RecommendationRepository and calls
  ``ensure_precomputed_similarity(top_k=50)`` — the existing idempotent
  method that executes the 9-statement precompute_similarity.cypher.
- Logs a concise banner with the returned summary (SIMILAR_TO edge count,
  SIMILAR_TO_ITEM edge count, algorithm name, topK).
- Idempotent: safe to re-run; the underlying Cypher uses MERGE semantics.
- Tolerant: Neo4j unavailability or any GraphError is caught and logged as
  WARNING.  The command exits cleanly (no non-zero exit) so the Dockerfile CMD
  chain (seed_dev_user && precompute_similarity && gunicorn) is never broken.
  If precompute is skipped, the lazy-rebuild path in
  RecommendationRepository.ensure_precomputed_or_build() handles it on the
  first optimized recommendation request (HLD §10.11).

Design ref: HLD §6.5.4, §10.11.
"""

from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from graph.errors import GraphError
from graph.repositories import RecommendationRepository

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Idempotently builds the GDS 'recGraph' projection and writes "
        "SIMILAR_TO / SIMILAR_TO_ITEM edges before gunicorn forks workers."
    )

    def handle(self, *args, **options) -> None:
        repo = RecommendationRepository()

        try:
            summary = repo.ensure_precomputed_similarity(top_k=50)

            similar_to_count = summary.get("similarToEdgeCount")
            similar_to_item_count = summary.get("similarToItemEdgeCount")
            algorithm = summary.get("algorithmUsed")
            top_k = summary.get("topKPerNode")

            self.stdout.write(
                f"precompute_similarity: GDS precompute complete — "
                f"SIMILAR_TO edges={similar_to_count}, "
                f"SIMILAR_TO_ITEM edges={similar_to_item_count}, "
                f"algorithm={algorithm}, topK={top_k}."
            )
            logger.info(
                "precompute_similarity: GDS precompute complete — "
                "SIMILAR_TO edges=%s, SIMILAR_TO_ITEM edges=%s, "
                "algorithm=%s, topK=%s",
                similar_to_count,
                similar_to_item_count,
                algorithm,
                top_k,
            )

        except GraphError as exc:
            logger.warning(
                "precompute_similarity: GDS precompute failed (Neo4j may not be "
                "ready yet). Lazy-rebuild in RecommendationRepository will retry "
                "on first optimized recommendation request (HLD §10.11). Error: %s",
                exc,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"precompute_similarity: Neo4j unavailable or GDS error at "
                    f"startup — precompute deferred to lazy-rebuild. ({exc})"
                )
            )

        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "precompute_similarity: unexpected error during GDS precompute — "
                "lazy-rebuild will handle it on first request (HLD §10.11). "
                "Error: %s",
                exc,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"precompute_similarity: unexpected error at startup — "
                    f"precompute deferred to lazy-rebuild. ({exc})"
                )
            )
