
from django.db import transaction
from collaboration.models import GroupMember, Task, ProjectActivity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def update_project(
    project,
    requester,
    title=None,
    description=None,
    start_date=None,
    deadline=None,
    status=None
):
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')
    # Check group leader permissions
    is_leader = GroupMember.objects.filter(
        group=project.group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut modifier ce projet.")

    previous_value = {
        'title': project.title,
        'status': project.status,
        'start_date': project.start_date.isoformat(),
        'deadline': project.deadline.isoformat(),
    }

    if title is not None:
        if not title.strip():
            raise ValueError("Le nom du projet ne peut pas être vide.")
        project.title = title.strip()

    if description is not None:
        project.description = description

    if start_date is not None:
        project.start_date = start_date

    if deadline is not None:
        project.deadline = deadline

    if status is not None:
        valid_statuses = [
            'planning',
            'in_progress',
            'completed',
            'cancelled'
        ]

        if status not in valid_statuses:
            raise ValueError("Le statut du projet est invalide.")

        project.status = status

    if project.deadline < project.start_date:
        raise ValueError("La date limite du projet ne peut pas précéder sa date de début.")

    # Existing tasks must remain within the project dates
    tasks = Task.objects.filter(project=project)

    if tasks.filter(start_date__lt=project.start_date).exists():
        raise ValueError("Le projet ne peut pas commencer après une tâche déjà planifiée.")

    if tasks.filter(deadline__gt=project.deadline).exists():
        raise ValueError("La date limite du projet ne peut pas précéder celle d'une tâche existante.")

    milestones = project.milestones.all()
    if milestones.filter(start_date__lt=project.start_date).exists() or milestones.filter(due_date__gt=project.deadline).exists():
        raise ValueError('Les dates du projet doivent contenir tous les jalons existants.')

    project.save()
    ProjectActivity.objects.create(project=project, actor=requester, event='project_updated', description='Informations du projet mises à jour.')
    record_audit_event(
        requester, 'project_modified', project,
        f'{requester.get_username()} a modifié le projet {project.title}.',
        previous_value=previous_value,
        new_value={
            'title': project.title,
            'status': project.status,
            'start_date': project.start_date.isoformat(),
            'deadline': project.deadline.isoformat(),
        },
    )

    return project
