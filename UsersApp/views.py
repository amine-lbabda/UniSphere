from django.contrib.auth import login
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from UsersApp.forms import RegistrationForm
from UsersApp.models import Utilisateur

# Create your views here.


class RegistrationView(CreateView):
    model = Utilisateur
    form_class = RegistrationForm
    template_name = "registration/register.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response
