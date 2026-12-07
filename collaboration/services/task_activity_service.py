from collaboration.models import TaskActivity


def record_task_activity(task, actor, action, description):
    return TaskActivity.objects.create(
        task=task, task_title=task.title, actor=actor,
        action=action, description=description,
    )
