# Batch scoring and model release implementation plan

Use Superpowers test-driven development and verify the complete backend suite on a disposable SQL Server database.

1. Exercise registration through the CLI with two sklearn artifacts. Exercise promotion, explicit version selection and rollback through authenticated API requests in two running API instances. Check the model metadata, audit events and artifact checksum. Complete the existing registry and promotion flow with per-process model caches and SQL Server as the authority for the production version. Use the local artifact storage option.
2. Exercise the admin job API with a Celery worker and ten company-year feature rows. Check the SQL scores, inbox alerts, audit totals, skip and overwrite behavior, and replay of a single task ID. Add a Redis result backend, a weekly Beat entry for the latest fiscal year, and transactional score and alert persistence.
3. Exercise report retention with expired and current report files. Add the cleanup task and share model and report volumes with the worker. Validate Compose and document the deployment and API examples.

## Implementation decisions

- A scheduled run selects the latest fiscal year and refreshes existing production scores. A manual run skips existing scores by default and can select a registered version.
- Score writes, inbox alerts, and the success audit commit together. A replay reads the committed summary by task ID before contending for the import lock. Portfolio cache entries use a new generation after a score write.
- Rollback uses the current production ID and reactivates the most recently archived model. The notebook artifact remains in shared local storage and is readable by the Compose runtime user.
