from django import forms

from .models import (
    ContractAcceptance, Decision, Group, GroupInvitation,
    GroupMember, Meeting, MeetingAttendance, MeetingMinutes, Project, ProjectMember,
    ProjectRole, ProjectMilestone, ProjectTemplate, Task, TaskAssignment, TaskLabel, TeamContract,
    SharedFile,
)


class StyledModelForm(forms.ModelForm):
    """Apply consistent Bootstrap classes to generated model fields."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-check-input')
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            else:
                widget.attrs.setdefault('class', 'form-control')
            if isinstance(widget, forms.DateInput):
                widget.attrs.setdefault('type', 'date')
            elif isinstance(widget, forms.TimeInput):
                widget.attrs.setdefault('type', 'time')
            if isinstance(widget, forms.Textarea):
                widget.attrs.setdefault('rows', 4)


class GroupForm(StyledModelForm):
    class Meta:
        model = Group
        fields = ('name', 'description', 'max_members')
        labels = {
            'name': 'Nom du groupe',
            'description': 'Description',
            'max_members': 'Nombre maximal de membres',
        }
        widgets = {'description': forms.Textarea}


class ProjectForm(StyledModelForm):
    class Meta:
        model = Project
        fields = ('group', 'title', 'description', 'start_date', 'deadline', 'status')
        labels = {
            'group': 'Groupe', 'title': 'Nom du projet', 'description': 'Description',
            'start_date': 'Date de début', 'deadline': 'Date limite', 'status': 'Statut',
        }
        widgets = {
            'description': forms.Textarea,
            'start_date': forms.DateInput,
            'deadline': forms.DateInput,
        }

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('deadline') and data['deadline'] < data['start_date']:
            self.add_error('deadline', 'La date limite doit être postérieure ou égale à la date de début.')
        return data


class ProjectMilestoneForm(StyledModelForm):
    class Meta:
        model = ProjectMilestone
        fields = ('title', 'description', 'start_date', 'due_date', 'status')
        widgets = {'description': forms.Textarea, 'start_date': forms.DateInput, 'due_date': forms.DateInput}

    def __init__(self, *args, project=None, **kwargs):
        self.project = project
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        start, due = data.get('start_date'), data.get('due_date')
        if start and due and due < start:
            self.add_error('due_date', 'La date limite doit suivre la date de début.')
        if self.project and start and start < self.project.start_date:
            self.add_error('start_date', 'Le jalon ne peut pas commencer avant le projet.')
        if self.project and due and due > self.project.deadline:
            self.add_error('due_date', 'Le jalon ne peut pas dépasser la date limite du projet.')
        return data


class ProjectTemplateForm(StyledModelForm):
    class Meta:
        model = ProjectTemplate
        fields = ('name', 'description')


class TaskForm(StyledModelForm):
    class Meta:
        model = Task
        fields = ('project', 'title', 'description', 'status', 'priority', 'start_date', 'deadline',
                  'estimated_hours', 'actual_hours', 'parent_task', 'depends_on', 'labels', 'recurrence', 'recurrence_end')
        labels = {
            'project': 'Projet', 'title': 'Nom de la tâche', 'description': 'Description',
            'status': 'Avancement', 'priority': 'Priorité', 'start_date': 'Date de début',
            'deadline': 'Date limite', 'estimated_hours': 'Durée estimée (heures)',
        }
        widgets = {
            'description': forms.Textarea,
            'start_date': forms.DateInput,
            'deadline': forms.DateInput,
            'recurrence_end': forms.DateInput,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_id = (self.data.get('project') if self.is_bound else None) or getattr(self.instance, 'project_id', None)
        tasks = Task.objects.filter(project_id=project_id) if project_id else Task.objects.none()
        if self.instance.pk:
            tasks = tasks.exclude(pk=self.instance.pk)
        self.fields['parent_task'].queryset = tasks
        self.fields['depends_on'].queryset = tasks
        self.fields['labels'].queryset = TaskLabel.objects.filter(project_id=project_id) if project_id else TaskLabel.objects.none()

    def clean(self):
        data = super().clean()
        start, deadline = data.get('start_date'), data.get('deadline')
        project = data.get('project')
        if start and deadline and deadline < start:
            self.add_error('deadline', 'La date limite doit être postérieure ou égale à la date de début.')
        if project and start and start < project.start_date:
            self.add_error('start_date', 'La tâche ne peut pas commencer avant le projet.')
        if project and deadline and deadline > project.deadline:
            self.add_error('deadline', 'La tâche ne peut pas se terminer après la date limite du projet.')
        hours = data.get('estimated_hours')
        if hours is not None and hours <= 0:
            self.add_error('estimated_hours', 'La durée estimée doit être supérieure à zéro.')
        actual = data.get('actual_hours')
        if actual is not None and actual < 0:
            self.add_error('actual_hours', 'Les heures réelles ne peuvent pas être négatives.')
        if project:
            if data.get('parent_task') and data['parent_task'].project_id != project.pk:
                self.add_error('parent_task', 'Le parent doit appartenir au même projet.')
            if any(item.project_id != project.pk for item in data.get('depends_on', [])):
                self.add_error('depends_on', 'Les dépendances doivent appartenir au même projet.')
            if any(item.project_id != project.pk for item in data.get('labels', [])):
                self.add_error('labels', 'Les étiquettes doivent appartenir au même projet.')
        if data.get('recurrence') not in (None, 'none') and data.get('recurrence_end') and start and data['recurrence_end'] < start:
            self.add_error('recurrence_end', 'La fin de récurrence doit suivre le début de la tâche.')
        if project and data.get('recurrence_end') and data['recurrence_end'] > project.deadline:
            self.add_error('recurrence_end', 'La récurrence ne peut pas dépasser la date limite du projet.')
        return data


class MeetingForm(StyledModelForm):
    class Meta:
        model = Meeting
        fields = ('project', 'group', 'title', 'description', 'agenda', 'date', 'start_time', 'end_time', 'location', 'meeting_link', 'status')
        labels = {
            'project': 'Projet (facultatif si un groupe est choisi)', 'group': 'Groupe (facultatif si un projet est choisi)',
            'title': 'Nom de la réunion', 'description': 'Description', 'agenda': 'Ordre du jour',
            'date': 'Date', 'start_time': 'Heure de début', 'end_time': 'Heure de fin',
            'location': 'Lieu', 'meeting_link': 'Lien de la réunion', 'status': 'Statut',
        }
        widgets = {
            'description': forms.Textarea,
            'agenda': forms.Textarea,
            'date': forms.DateInput,
            'start_time': forms.TimeInput,
            'end_time': forms.TimeInput,
        }

    def clean(self):
        data = super().clean()
        if bool(data.get('project')) == bool(data.get('group')):
            raise forms.ValidationError('Choisissez exactement un projet ou un groupe.')
        if data.get('start_time') and data.get('end_time') and data['end_time'] <= data['start_time']:
            self.add_error('end_time', "L'heure de fin doit être postérieure à l'heure de début.")
        return data


# Forms for the collaboration workflows that are also available from Django admin.
# Keeping them here gives the web views the same field styling and validation.
class GroupMemberForm(StyledModelForm):
    class Meta:
        model = GroupMember
        fields = ('user', 'role', 'status')


class GroupInvitationForm(StyledModelForm):
    class Meta:
        model = GroupInvitation
        fields = ('invited_user',)


class TeamContractForm(StyledModelForm):
    class Meta:
        model = TeamContract
        fields = ('rules', 'objectives')


class ContractAcceptanceForm(StyledModelForm):
    class Meta:
        model = ContractAcceptance
        fields = ('accepted',)


class ProjectRoleForm(StyledModelForm):
    class Meta:
        model = ProjectRole
        fields = ('name', 'description')


class ProjectMemberForm(StyledModelForm):
    class Meta:
        model = ProjectMember
        fields = ('group_member', 'role')


class TaskAssignmentForm(StyledModelForm):
    class Meta:
        model = TaskAssignment
        fields = ('project_member',)


class MeetingAttendanceForm(StyledModelForm):
    class Meta:
        model = MeetingAttendance
        fields = ('status',)


class MeetingMinutesForm(StyledModelForm):
    class Meta:
        model = MeetingMinutes
        fields = ('discussion_summary', 'decisions', 'action_items')


class DecisionForm(StyledModelForm):
    class Meta:
        model = Decision
        fields = ('title', 'description', 'responsible_member', 'deadline', 'status')


class ContributionEvaluationForm(forms.Form):
    SCORE_CHOICES = [(score, f'{score}/5') for score in range(6)]

    project_member = forms.ModelChoiceField(
        queryset=ProjectMember.objects.none(), label='Membre évalué'
    )
    collaboration_score = forms.TypedChoiceField(
        choices=SCORE_CHOICES, coerce=int, widget=forms.RadioSelect, label='Collaboration'
    )
    communication_score = forms.TypedChoiceField(
        choices=SCORE_CHOICES, coerce=int, widget=forms.RadioSelect, label='Communication'
    )
    reliability_score = forms.TypedChoiceField(
        choices=SCORE_CHOICES, coerce=int, widget=forms.RadioSelect, label='Fiabilité'
    )
    participation_score = forms.TypedChoiceField(
        choices=SCORE_CHOICES, coerce=int, widget=forms.RadioSelect, label='Participation'
    )
    work_quality_score = forms.TypedChoiceField(
        choices=SCORE_CHOICES, coerce=int, widget=forms.RadioSelect, label='Qualité du travail'
    )
    feedback = forms.CharField(
        required=False, max_length=5000, label='Commentaire',
        widget=forms.Textarea(attrs={'rows': 3}),
    )
    is_anonymous = forms.BooleanField(
        required=False, label='Envoyer anonymement (votre nom ne sera visible par personne d’autre)',
    )

    def __init__(self, *args, project_members=None, current_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if project_members is not None:
            self.fields['project_member'].queryset = project_members
        user_id = getattr(current_user, 'pk', None)

        def label(member):
            user = member.group_member.user
            name = user.get_full_name() or user.get_username()
            return f'Moi-même — auto-évaluation ({name})' if user.pk == user_id else name

        self.fields['project_member'].label_from_instance = label
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                'class', 'form-check-input' if isinstance(field.widget, (forms.RadioSelect, forms.CheckboxInput))
                else 'form-select' if isinstance(field.widget, forms.Select)
                else 'form-control'
            )

    def clean(self):
        cleaned = super().clean()
        member = cleaned.get('project_member')
        # Une auto-évaluation n'a pas à être anonyme : chacun sait qui s'évalue.
        if member and cleaned.get('is_anonymous') and getattr(self, '_current_user_id', None) == member.group_member.user_id:
            cleaned['is_anonymous'] = False
        return cleaned


class SharedFileUploadForm(forms.Form):
    group = forms.ModelChoiceField(queryset=Group.objects.none(), required=False, label='Groupe')
    project = forms.ModelChoiceField(queryset=Project.objects.none(), required=False, label='Projet')
    visibility = forms.ChoiceField(choices=SharedFile.VISIBILITY_CHOICES, label='Visibilité')
    file = forms.FileField(label='Fichier')

    def __init__(self, *args, groups=None, projects=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['group'].queryset = groups if groups is not None else Group.objects.none()
        self.fields['project'].queryset = projects if projects is not None else Project.objects.none()
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control' if not isinstance(field.widget, forms.Select) else 'form-select')

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get('group')) == bool(cleaned.get('project')):
            raise forms.ValidationError('Choisissez exactement un groupe ou un projet.')
        if cleaned.get('visibility') == 'project' and not cleaned.get('project'):
            self.add_error('visibility', 'Cette visibilité nécessite une association à un projet.')
        return cleaned

    def clean_file(self):
        upload = self.cleaned_data['file']
        import os
        extension = os.path.splitext(upload.name)[1].lower().lstrip('.')
        if extension not in SharedFile.ALLOWED_EXTENSIONS:
            raise forms.ValidationError('Type de fichier non autorisé.')
        if upload.size > SharedFile.MAX_SIZE:
            raise forms.ValidationError('La taille maximale est de 25 Mo.')
        return upload
