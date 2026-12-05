import logging

from django import forms

from .ai_services import detect_inappropriate_words
from .models import Idea

logger = logging.getLogger(__name__)

BAD_WORDS_MESSAGE = "Ce champ contient des mots inappropriés. Veuillez le reformuler."


class IdeaForm(forms.ModelForm):
    class Meta:
        model = Idea
        fields = ['type', 'title', 'content']
        widgets = {
            'type': forms.Select(attrs={'class': 'form-select'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Titre'}),
            'content': forms.Textarea(attrs={'class': 'form-control', 'rows': 6,
                                             'placeholder': 'Décrivez votre idée...'}),
        }
        labels = {
            'type': 'Type',
            'title': 'Titre',
            'content': 'Contenu',
        }

    def clean(self):
        cleaned = super().clean()
        texts = {k: cleaned[k] for k in ('title', 'content') if cleaned.get(k)}
        if texts:
            try:
                flags = detect_inappropriate_words(texts)
            except Exception:
                # Si l'IA est indisponible, on n'empêche pas l'enregistrement
                logger.exception("Détection de contenu inapproprié indisponible")
                return cleaned
            for field, flagged in flags.items():
                if flagged:
                    self.add_error(field, BAD_WORDS_MESSAGE)
        return cleaned

