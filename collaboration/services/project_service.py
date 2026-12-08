
from django.db import transaction
from collaboration.models import Project, GroupMember, ProjectActivity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def create_project(group, requester, title, description, start_date, deadline):

    # Only the active group leader can create a project
    leader = GroupMember.objects.filter(
        group=group,
        user=requester,
        role='leader',
        status='active'
    ).first()

    if not leader:
        raise ValueError("Seul le responsable du groupe peut créer un projet.")

    # One project per group
    if Project.objects.filter(group=group).exists():
        raise ValueError("Ce groupe possède déjà un projet.")

    if deadline < start_date:
        raise ValueError("La date limite ne peut pas précéder la date de début.")

    if not title.strip():
        raise ValueError("Le nom du projet ne peut pas être vide.")

    project = Project.objects.create(
        group=group,
        title=title,
        description=description,
        start_date=start_date,
        deadline=deadline,
        status='planning'
    )
    ProjectActivity.objects.create(project=project, actor=requester, event='created', description='Projet créé.')
    record_audit_event(
        requester, 'project_created', project,
        f'{requester.get_username()} a créé le projet {project.title}.',
        new_value={'title': project.title, 'status': project.status},
    )

    return project
