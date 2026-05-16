# Skill: django-management-build

## Context
Run Django management commands to validate the integrity of the Backend codebase, apply migrations (if any SQLite/Postgres fallback is used for admin), and verify the application starts without syntax errors.

## Best Practices
- **Dry Runs**: Use `--dry-run` or check commands to validate code without permanently altering state, unless specifically instructed to migrate.
- **Environment Parity**: Ensure environment variables (`.env`) are loaded before running any Django command.
- **No Test Execution**: Per project rules, do not run `pytest` or `manage.py test`. Focus strictly on build and runtime health.

## Implementation Guide
1. **Code Validation**: Run `python manage.py check` to catch structural errors in Models, Views, or URL configurations.
2. **Dependency Check**: If `requirements.txt` is updated, ensure `pip install -r requirements.txt` is executed successfully first.
3. **Log Capture**: Capture all output. Look out for `ImproperlyConfigured` or `SyntaxError` tracebacks.
4. **Exit Code**: Return the exit code of the final `manage.py` command.