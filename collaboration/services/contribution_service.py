from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F

from collaboration.models import ContributionEvaluation, ProjectMember


RUBRIC_FIELDS = (
    ('collaboration_score', 'Collaboration'),
    ('communication_score', 'Communication'),
    ('reliability_score', 'Fiabilité'),
    ('participation_score', 'Participation'),
    ('work_quality_score', 'Qualité du travail'),
)


@transaction.atomic
def evaluate_member(project, project_member, requester, *, collaboration_score, communication_score,
                    reliability_score, participation_score, work_quality_score, feedback='', is_anonymous=False):
    """Évaluation immuable d'un membre actif : par un pair (éventuellement anonyme) ou par
    soi-même (auto-évaluation, jamais anonyme et exclue des moyennes des pairs)."""
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas recevoir d’évaluation.')
    if project_member.project_id != project.pk or project_member.group_member.status != 'active':
        raise ValueError('Le membre évalué doit participer activement à ce projet.')
    evaluator = ProjectMember.objects.filter(
        project=project, group_member__user=requester, group_member__status='active'
    ).first()
    if not evaluator:
        raise ValueError('Seuls les membres actifs du projet peuvent évaluer.')
    is_self = evaluator.pk == project_member.pk
    scores = {
        'collaboration_score': collaboration_score,
        'communication_score': communication_score,
        'reliability_score': reliability_score,
        'participation_score': participation_score,
        'work_quality_score': work_quality_score,
    }
    if any(not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 5
            for score in scores.values()):
        raise ValueError('Chaque critère doit être une note entière comprise entre 0 et 5.')
    if ContributionEvaluation.objects.filter(project=project, project_member=project_member,
            evaluated_by=requester).exists():
        raise ValueError('Vous avez déjà soumis une évaluation pour ce membre.')
    try:
        with transaction.atomic():
            return ContributionEvaluation.objects.create(project=project, project_member=project_member,
                evaluated_by=requester, **scores, feedback=(feedback or '').strip()[:5000],
                is_anonymous=bool(is_anonymous) and not is_self)
    except IntegrityError as exc:
        raise ValueError('Une évaluation identique a déjà été soumise.') from exc


def get_project_evaluations(project):
    active_members = ProjectMember.objects.filter(
        project=project, group_member__status='active'
    )
    return ContributionEvaluation.objects.filter(
        project=project, project_member__in=active_members,
        evaluated_by_id__in=active_members.values('group_member__user_id'),
        participation_score__isnull=False,
        collaboration_score__isnull=False,
        communication_score__isnull=False,
        reliability_score__isnull=False,
        work_quality_score__isnull=False,
    ).exclude(
        evaluated_by_id=F('project_member__group_member__user_id')
    ).select_related(
        'project_member__group_member__user', 'evaluated_by'
    ).order_by('-created_at')


def get_evaluation_summary(project):
    """Summarize submitted peer reviews and expected evaluator/member pairs."""
    members = list(ProjectMember.objects.filter(
        project=project, group_member__status='active'
    ).select_related('group_member__user', 'role').order_by('group_member__user__username'))
    member_ids = [member.pk for member in members]
    evaluator_ids = [member.group_member.user_id for member in members]
    aggregates = ContributionEvaluation.objects.filter(
        project=project, project_member_id__in=member_ids,
        evaluated_by_id__in=evaluator_ids, participation_score__isnull=False,
        collaboration_score__isnull=False,
        communication_score__isnull=False,
        reliability_score__isnull=False,
        work_quality_score__isnull=False,
    ).exclude(
        evaluated_by_id=F('project_member__group_member__user_id')
    ).values('project_member_id').annotate(
        collaboration=Avg('collaboration_score'),
        communication=Avg('communication_score'),
        reliability=Avg('reliability_score'),
        participation=Avg('participation_score'),
        quality=Avg('work_quality_score'),
        count=Count('pk'),
    )
    by_member = {row['project_member_id']: row for row in aggregates}
    results = []
    for member in members:
        averages = by_member.get(member.pk, {
            'collaboration': None, 'communication': None, 'reliability': None,
            'participation': None, 'quality': None, 'count': 0,
        })
        expected = max(len(members) - 1, 0)
        count = averages['count']
        criteria = [averages[key] for key in ('collaboration', 'communication', 'reliability', 'participation', 'quality')]
        overall = round(sum(criteria) / len(criteria), 2) if count and all(value is not None for value in criteria) else None
        results.append({'member': member, 'submitted': count, 'pending': max(expected - count, 0),
            'expected': expected, 'averages': averages, 'overall': overall})
    expected_total = sum(item['expected'] for item in results)
    submitted_total = sum(item['submitted'] for item in results)
    team_averages = {}
    for key in ('collaboration', 'communication', 'reliability', 'participation', 'quality'):
        weighted_total = sum(
            (item['averages'][key] or 0) * item['submitted'] for item in results
        )
        team_averages[key] = round(weighted_total / submitted_total, 2) if submitted_total else None
    team_criteria = [team_averages[key] for key in (
        'collaboration', 'communication', 'reliability', 'participation', 'quality'
    )]
    self_assessments = {
        evaluation.project_member_id: evaluation
        for evaluation in ContributionEvaluation.objects.filter(
            project=project, project_member_id__in=member_ids, participation_score__isnull=False,
            evaluated_by_id=F('project_member__group_member__user_id'),
        )
    }
    for item in results:
        own = self_assessments.get(item['member'].pk)
        item['self_assessment'] = own
        item['self_gap'] = (round(own.overall_score - item['overall'], 2)
                            if own is not None and item['overall'] is not None else None)
    return {'members': results, 'submitted': submitted_total,
        'self_assessments': list(self_assessments.values()),
        'pending': max(expected_total - submitted_total, 0), 'expected': expected_total,
        'team_averages': team_averages,
        'team_overall': round(sum(team_criteria) / len(team_criteria), 2)
            if submitted_total and all(value is not None for value in team_criteria) else None,
        'history': get_project_evaluations(project)}
