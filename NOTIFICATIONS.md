# In-app notifications

Notifications are created immediately for task assignments, group invitations and join requests, meeting invitations, contract acceptance requests, new decisions, and valid member mentions. Duplicate event delivery is prevented per recipient with a unique event key.

Task deadline and overdue notices, plus reminders for meetings starting within 24 hours, are time-based. Run this command from the project directory on a daily schedule (or more often if desired):

```text
python manage.py create_task_reminders --days-ahead 2
```

The command is idempotent for each task deadline or meeting reminder. The repository does not include a scheduler; configure cron, Windows Task Scheduler, or the deployment platform to run it. No additional package is required.
