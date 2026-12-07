from django.db import transaction


def _depends_on(task, target, seen=None):
    seen = seen or set()
    if task.pk in seen:
        return False
    seen.add(task.pk)
    if task.depends_on.filter(pk=target.pk).exists():
        return True
    return any(_depends_on(item, target, seen) for item in task.depends_on.all())


@transaction.atomic
def add_task_dependency(task, prerequisite, requester):
    if task.project_id != prerequisite.project_id or task.pk == prerequisite.pk:
        raise ValueError('Une dépendance doit être une autre tâche du même projet.')
    if _depends_on(prerequisite, task):
        raise ValueError('Cette dépendance créerait une boucle.')
    task.depends_on.add(prerequisite)


@transaction.atomic
def replace_task_dependencies(task, prerequisites):
    previous = list(task.depends_on.all())
    task.depends_on.clear()
    try:
        for prerequisite in prerequisites:
            if task.project_id != prerequisite.project_id or task.pk == prerequisite.pk:
                raise ValueError('Une dépendance doit être une autre tâche du même projet.')
            if _depends_on(prerequisite, task):
                raise ValueError('Cette dépendance créerait une boucle.')
            task.depends_on.add(prerequisite)
    except Exception:
        task.depends_on.set(previous)
        raise


@transaction.atomic
def set_task_parent(task, parent, requester):
    if parent and (parent.project_id != task.project_id or parent.pk == task.pk):
        raise ValueError('Une sous-tâche doit avoir un parent différent dans le même projet.')
    cursor = parent
    while cursor:
        if cursor.pk == task.pk:
            raise ValueError('Cette hiérarchie créerait une boucle.')
        cursor = cursor.parent_task
    task.parent_task = parent
    task.save(update_fields=['parent_task', 'updated_at'])
