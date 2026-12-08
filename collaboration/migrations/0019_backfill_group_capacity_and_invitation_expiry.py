from datetime import timedelta

from django.db import migrations


def backfill_group_capacity_and_expiry(apps, schema_editor):
    Group = apps.get_model('collaboration', 'Group')
    GroupMember = apps.get_model('collaboration', 'GroupMember')
    GroupInvitation = apps.get_model('collaboration', 'GroupInvitation')
    database = schema_editor.connection.alias

    for group in Group.objects.using(database).exclude(status__in=('closed', 'archived')).iterator():
        active_count = GroupMember.objects.using(database).filter(
            group_id=group.pk, status='active'
        ).count()
        status = 'full' if active_count >= group.max_members else 'open'
        if group.status != status:
            Group.objects.using(database).filter(pk=group.pk).update(status=status)

    for invitation in GroupInvitation.objects.using(database).filter(
        status='pending', expires_at__isnull=True
    ).iterator():
        GroupInvitation.objects.using(database).filter(pk=invitation.pk).update(
            expires_at=invitation.created_at + timedelta(days=14)
        )


class Migration(migrations.Migration):
    dependencies = [
        ('collaboration', '0018_groupactivity_groupjoinrequest_group_archived_at_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_group_capacity_and_expiry, migrations.RunPython.noop),
    ]
