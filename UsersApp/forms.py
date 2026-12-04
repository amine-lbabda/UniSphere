from django.contrib.auth.forms import UserCreationForm

from UsersApp.models import Utilisateur


class RegistrationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = Utilisateur
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "telephone",
            "role",
            "specialite",
        )
