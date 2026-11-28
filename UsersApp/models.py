from django.contrib.auth.models import AbstractUser
from django.db import models

from .programs import *

# Create your models here.
ENUM_USERS = [("etudiant", "Etudiant"), ("enseignant", "Enseignant")]


class Utilisateur(AbstractUser):
    telephone = models.CharField(max_length=30,default="")
    role = models.CharField(choices=ENUM_USERS, max_length=30, default="etudiant")
    specialite = models.CharField(max_length=100, choices=PROGRAM_CHOICES)
    photo = models.ImageField(
        upload_to="avatars/",
        blank=True,
        null=True,
    )
