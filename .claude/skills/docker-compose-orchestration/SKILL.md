# Skill: docker-compose-orchestration

## Context
Execute Docker Compose commands to spin up, rebuild, or tear down the containerized environment (Neo4j, Django, Angular).

## Best Practices
- **Clean Slates**: Always use `--remove-orphans` to prevent legacy containers from interfering with the current build.
- **Detached Execution**: Run infrastructure containers (like Neo4j) in detached mode (`-d`), but capture logs immediately after to verify the startup state.
- **Fail-Fast**: If `docker-compose build` fails, do not attempt to run `docker-compose up`. Return the exit code immediately.

## Implementation Guide
1. **To start/build services**: Run `docker-compose up -d --build <service_name>`.
2. **Health Check**: After starting a database container, use a wait strategy (e.g., waiting for "Started" in Neo4j logs) before yielding success.
3. **Log Capture**: Retrieve logs using `docker-compose logs --no-color <service_name>` to return raw, readable output to the Orchestrator.
4. **Exit Code**: Capture the bash exit code (`$?`) of the `docker-compose` command and return it at the end of your output.