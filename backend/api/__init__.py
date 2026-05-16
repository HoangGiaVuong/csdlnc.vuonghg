"""
API layer — DRF views, serializers, JWT auth, exception handler, URL routing.

Stage 5 of the implementation (HLD §6.6, §9 stage 5).

This package owns:
  - Auth enforcement (SimpleJWT via DRF permission classes)
  - Request validation (DRF Serializers at the boundary, §6.2)
  - Response envelope shaping (§4.1)
  - Error → HTTP mapping (single exception handler, §6.3/§4.4)
  - URL routing (§5.4, §7.2)

Must NOT contain:
  - Business rules (delegate to services/*)
  - Cypher or neo4j driver calls (delegate to graph/*)
  - Raw driver/Cypher error text in any response
"""
