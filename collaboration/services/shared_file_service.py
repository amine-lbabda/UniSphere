import os
import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from collaboration.models import GroupMember, ProjectMember, SharedFile
from collaboration.services.audit_service import record_audit_event


def accessible_group_ids(user):
    return GroupMember.objects.filter(user=user, status='active').values_list('group_id', flat=True)


def accessible_project_ids(user):
    return ProjectMember.objects.filter(group_member__user=user, group_member__status='active').values_list('project_id', flat=True)


def visible_shared_files(user, *, include_deleted=False):
    groups = accessible_group_ids(user)
    projects = accessible_project_ids(user)
    leaders = GroupMember.objects.filter(user=user, status='active', role='leader').values_list('group_id', flat=True)
    queryset = SharedFile.objects.filter(
        Q(visibility='private', owner=user)
        | Q(visibility='group', group_id__in=groups)
        | Q(visibility='group', project__group_id__in=groups)
        | Q(visibility='project', project_id__in=projects)
        | Q(visibility='project', project__group_id__in=leaders)
    ).select_related('owner', 'group', 'project', 'project__group').distinct()
    if include_deleted:
        queryset = queryset.filter(Q(deleted_at__isnull=True) | Q(owner=user) | Q(group_id__in=leaders) | Q(project__group_id__in=leaders))
    else:
        queryset = queryset.filter(deleted_at__isnull=True)
    return queryset


def can_view_shared_file(user, shared_file):
    if shared_file.deleted_at:
        return False
    if shared_file.visibility == 'private':
        return shared_file.owner_id == user.pk
    group = shared_file.scope_group
    if shared_file.visibility == 'group':
        return GroupMember.objects.filter(group=group, user=user, status='active').exists()
    is_leader = GroupMember.objects.filter(group=group, user=user, status='active', role='leader').exists()
    return is_leader or ProjectMember.objects.filter(project=shared_file.project,
        group_member__user=user, group_member__status='active').exists()


def can_manage_shared_file(user, shared_file):
    if shared_file.visibility == 'private':
        return shared_file.owner_id == user.pk
    is_leader = GroupMember.objects.filter(
        group=shared_file.scope_group, user=user, status='active', role='leader'
    ).exists()
    if shared_file.visibility == 'group':
        is_scope_member = GroupMember.objects.filter(
            group=shared_file.scope_group, user=user, status='active'
        ).exists()
    else:
        is_scope_member = ProjectMember.objects.filter(
            project=shared_file.project, group_member__user=user,
            group_member__status='active',
        ).exists()
    return is_leader or (shared_file.owner_id == user.pk and is_scope_member)


def safe_display_name(name):
    name = (name or '').replace('\\', '/').split('/')[-1]
    name = re.sub(r'[\x00-\x1f\x7f]', '', name).strip()
    return name[:255]


@transaction.atomic
def rename_shared_file(shared_file, requester, name):
    if not can_manage_shared_file(requester, shared_file):
        raise PermissionError('Vous ne pouvez pas modifier ce fichier.')
    safe_name = safe_display_name(name)
    if not safe_name or os.path.splitext(safe_name)[1].lower() != os.path.splitext(shared_file.original_name)[1].lower():
        raise ValueError('Le nom doit être renseigné et conserver son extension.')
    old_name = shared_file.original_name
    shared_file.original_name = safe_name
    shared_file.save(update_fields=['original_name', 'updated_at'])
    record_audit_event(
        requester, 'file_renamed', shared_file,
        f'{requester.get_username()} a renommé {old_name} en {safe_name}.',
        previous_value={'name': old_name},
        new_value={'name': safe_name},
    )
    return shared_file


@transaction.atomic
def soft_delete_shared_file(shared_file, requester):
    if not can_manage_shared_file(requester, shared_file):
        raise PermissionError('Vous ne pouvez pas supprimer ce fichier.')
    if not shared_file.deleted_at:
        shared_file.deleted_at = timezone.now()
        shared_file.deleted_by = requester
        shared_file.save(update_fields=['deleted_at', 'deleted_by', 'updated_at'])
        record_audit_event(
            requester, 'file_deleted', shared_file,
            f'{requester.get_username()} a supprimé le fichier {shared_file.original_name}.',
            previous_value={'deleted': False},
            new_value={'deleted': True},
        )
    return shared_file


@transaction.atomic
def restore_shared_file(shared_file, requester):
    if not can_manage_shared_file(requester, shared_file):
        raise PermissionError('Vous ne pouvez pas restaurer ce fichier.')
    shared_file.deleted_at = None
    shared_file.deleted_by = None
    shared_file.save(update_fields=['deleted_at', 'deleted_by', 'updated_at'])
    record_audit_event(
        requester, 'file_restored', shared_file,
        f'{requester.get_username()} a restauré le fichier {shared_file.original_name}.',
        previous_value={'deleted': True},
        new_value={'deleted': False},
    )
    return shared_file
