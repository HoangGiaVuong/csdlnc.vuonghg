# Skill: neo4j-cypher-execution

## Context
Execute Cypher scripts (`.cypher` files) directly against the Neo4j database to initialize schemas, constraints, and trigger the `LOAD CSV` ingestion pipelines.

## Best Practices
- **Connection Verification**: Ensure the Neo4j container is fully ready to accept connections before piping scripts.
- **Sequential Execution**: Run Schema/Constraint scripts first, verify success, then run Data Ingestion scripts.
- **Error Surfacing**: Cypher syntax errors or constraint violations must be captured in full. Do not truncate the stack trace.

## Implementation Guide
1. **Execution Tool**: Use `cypher-shell` (available inside the Neo4j container).
2. **Command Format**: `docker exec -i <neo4j_container_name> cypher-shell -u <username> -p <password> < path/to/script.cypher`.
3. **Log Capture**: Stream `stdout` and `stderr` directly to your output block.
4. **Exit Code**: If `cypher-shell` returns a non-zero exit code, halt execution of subsequent scripts and return the code immediately.