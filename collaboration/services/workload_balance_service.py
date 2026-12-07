from collaboration.services.workload_service import get_member_workload


def analyze_workload_balance(project):
    """Compare scheduled weekly effort to an explicitly supplied member capacity."""
    members = []
    for item in get_member_workload(project):
        if item['weekly_capacity'] is None:
            status = 'capacity_unset'
        elif item['weekly_load'] > item['weekly_capacity']:
            status = 'overloaded'
        else:
            status = 'within_capacity'
        members.append({**item, 'status': status})
    return {'members': members}
