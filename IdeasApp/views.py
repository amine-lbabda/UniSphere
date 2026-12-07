from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, redirect, render

from .forms import IdeaForm
from .models import Idea

from django.http import JsonResponse, request
from django.views.decorators.http import require_POST

from .ai_services import correct_text, correct_title, generate_idea, detect_inappropriate_words
import traceback

from .emails import send_idea_confirmation

def is_admin(user):
    return user.is_authenticated and user.is_staff

@login_required
def idea_list(request):
    """2.2 Consulter mes idées."""
    ideas = Idea.objects.filter(author=request.user)
    return render(request, 'IdeasApp/idea_list.html', {'ideas': ideas})


@login_required
def idea_detail(request, pk):
    idea = get_object_or_404(Idea, pk=pk, author=request.user)
    return render(request, 'IdeasApp/idea_detail.html', {'idea': idea})


@login_required
def idea_create(request):
    """2.1 Soumettre une suggestion ou une réclamation."""
    if request.method == 'POST':
        form = IdeaForm(request.POST)
        if form.is_valid():
            idea = form.save(commit=False)
            idea.author = request.user
            idea.save()
            if send_idea_confirmation(idea):
                messages.success(request, "Idée enregistrée. Un e-mail de confirmation vous a été envoyé.")
            else:
                 messages.error(request, "Idée enregistrée. L'e-mail de confirmation n'a pas pu être envoyé.")
            messages.success(request, "Votre idée a été soumise avec succès.")
            return redirect('ideas:idea_list')
    else:
        form = IdeaForm()
    return render(request, 'IdeasApp/idea_form.html', {'form': form, 'title': 'Soumettre une idée'})


@login_required
def idea_update(request, pk):
    """2.3 Modifier mes idées."""
    idea = get_object_or_404(Idea, pk=pk, author=request.user)
    if request.method == 'POST':
        form = IdeaForm(request.POST, instance=idea)
        if form.is_valid():
            form.save()
            messages.success(request, "Votre idée a été modifiée.")
            return redirect('ideas:idea_list')
    else:
        form = IdeaForm(instance=idea)
    return render(request, 'IdeasApp/idea_form.html', {'form': form, 'title': 'Modifier mon idée'})


@login_required
def idea_delete(request, pk):
    """2.4 Supprimer mes idées."""
    idea = get_object_or_404(Idea, pk=pk, author=request.user)
    if request.method == 'POST':
        idea.delete()
        messages.success(request, "Votre idée a été supprimée.")
        return redirect('ideas:idea_list')
    return render(request, 'IdeasApp/idea_confirm_delete.html', {'idea': idea})


# ---------- Administrateur (2.9, 2.10) ----------

@user_passes_test(is_admin)
def admin_idea_list(request):
    """2.9 Consulter toutes les idées + 2.10 filtres simples."""
    ideas = Idea.objects.select_related('author')
    idea_type = request.GET.get('type', '')
    status = request.GET.get('status', '')
    if idea_type:
        ideas = ideas.filter(type=idea_type)
    if status:
        ideas = ideas.filter(status=status)
    context = {
        'ideas': ideas,
        'type_choices': Idea.TYPE_CHOICES,
        'status_choices': Idea.STATUS_CHOICES,
        'selected_type': idea_type,
        'selected_status': status,
    }
    return render(request, 'IdeasApp/admin_idea_list.html', context)


@user_passes_test(is_admin)
@require_POST
def idea_set_status(request, pk, status):
    """2.11 / 2.12 / 2.13 : changer le statut d'une idée."""
    if status not in dict(Idea.STATUS_CHOICES):
        messages.error(request, "Statut invalide.")
        return redirect('ideas:admin_idea_list')
    idea = get_object_or_404(Idea, pk=pk)
    idea.status = status
    idea.save()
    messages.success(request, f"Statut de « {idea.title} » mis à jour : {idea.get_status_display()}.")
    return redirect('ideas:admin_idea_list')

@login_required
@require_POST
def idea_correct(request):
    """Correction automatique du titre et du contenu de l'idée."""
    title = request.POST.get('title', '').strip()[:200]
    content = request.POST.get('content', '').strip()[:3000]
    if not title and not content:
        return JsonResponse({'error': "Le titre et le contenu sont vides."}, status=400)
    try:
        return JsonResponse({
            'title': correct_title(title,content) if title else '',
            'content': correct_text(content) if content else '',
        })
    except Exception:
        traceback.print_exc()
        return JsonResponse({'error': "Correction indisponible pour le moment."}, status=502)

@login_required
@require_POST
def idea_generate(request):
    """Génération du texte d'une idée à partir d'un thème."""
    theme = request.POST.get('theme', '').strip()[:200]
    idea_type = request.POST.get('type', '').strip()
    if not theme:
        return JsonResponse({'error': "Veuillez écrire un thème : le champ est vide."}, status=400)
    if idea_type not in dict(Idea.TYPE_CHOICES):
        return JsonResponse({'error': "Veuillez choisir un type d'abord."}, status=400)
    try:
        return JsonResponse(generate_idea(idea_type, theme))
    except Exception:
        traceback.print_exc()
        return JsonResponse({'error': "Génération indisponible pour le moment."}, status=502)


@login_required
@require_POST
def idea_check_text(request):
    """Détection des mots inappropriés par l'IA."""
    texts = {}
    for key in ('title', 'content'):
        value = request.POST.get(key, '').strip()[:3000]
        if value:
            texts[key] = value
    result = {'title': False, 'content': False}
    if not texts:
        return JsonResponse(result)
    try:
        result.update(detect_inappropriate_words(texts))
    except Exception:
        traceback.print_exc()
        result['unavailable'] = True
    return JsonResponse(result)


# ← même décorateur que admin_idea_list
def admin_idea_detail(request, pk):
    idea = get_object_or_404(Idea.objects.select_related("author", "author__profile"), pk=pk)
    return render(request, "IdeasApp/admin_idea_detail.html", {"idea": idea})