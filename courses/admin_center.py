"""
Console admin — gestion avancée des utilisateurs :
import en masse, actions groupées, export, journal d'audit, centre de sécurité,
« Se connecter en tant que », groupes / classes, absences, suivi des enseignants,
données personnelles (anonymisation, demandes de suppression).
"""

import csv
import io
import unicodedata
from collections import Counter
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import admin_tools
from .admin_tools import audit
from .forms import AdminUserCreateForm
from .models import (
    AccountDeletionRequest,
    AccountLock,
    Announcement,
    AttendanceSession,
    AuditLog,
    LoginAlert,
    LoginHistory,
    Notification,
    StudentFollowUp,
    StudentGroup,
    UserPreferences,
    UserProfile,
)
from .programs import PROGRAM_CHOICES, PROGRAM_LABELS
from .roles import admin_required, user_is_admin

A = AuditLog.Action


def _name(u):
    return u.get_full_name() or u.username


# ═══ 1. Import en masse ═══════════════════════════════════

IMPORT_COLUMNS = {
    "prenom": "first_name", "first_name": "first_name", "firstname": "first_name",
    "nom": "last_name", "last_name": "last_name", "lastname": "last_name",
    "email": "email", "mail": "email", "e-mail": "email", "adresse email": "email",
    "role": "role", "type": "role", "statut": "role",
    "parcours": "academic_level", "niveau": "academic_level", "classe": "academic_level", "specialite": "academic_level",
    "matricule": "student_id", "identifiant": "student_id",
    "telephone": "phone", "tel": "phone", "phone": "phone",
}
ROLE_ALIASES = {
    "etudiant": "student", "student": "student", "eleve": "student",
    "enseignant": "teacher", "teacher": "teacher", "professeur": "teacher", "prof": "teacher",
}
MAX_IMPORT_ROWS = 500
IMPORT_SESSION_KEY = "user_import_rows"


def _norm(value):
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return value.strip().lower()


def _read_table(upload):
    name = (upload.name or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        import openpyxl

        wb = openpyxl.load_workbook(upload, read_only=True, data_only=True)
        rows = [[("" if c is None else str(c)).strip() for c in r] for r in wb.active.iter_rows(values_only=True)]
    elif name.endswith((".csv", ".txt")):
        raw = upload.read()
        text = None
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("Encodage du fichier non reconnu.")
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t") if text.strip() else csv.excel
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise ValueError("Format non pris en charge : utilisez un fichier .csv ou .xlsx.")
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ValueError("Le fichier est vide.")
    header = [IMPORT_COLUMNS.get(_norm(h)) for h in rows[0]]
    if not {"first_name", "last_name", "email"} <= set(header):
        raise ValueError("Colonnes obligatoires : prénom, nom, email (sur la première ligne).")
    out = []
    for r in rows[1:MAX_IMPORT_ROWS + 1]:
        out.append({key: (r[i] if i < len(r) else "") for i, key in enumerate(header) if key})
    return out, len(rows) - 1 > MAX_IMPORT_ROWS


def _program_code(value):
    """« 3IA », « 3ia », « 3IA — Intelligence Artificielle » ou « Intelligence artificielle » → 3IA."""
    def squash(text):
        return "".join(ch for ch in _norm(text) if ch.isalnum())

    v = squash(value)
    if not v:
        return ""
    for code, label in PROGRAM_CHOICES:
        name = label.split("—", 1)[-1] if "—" in label else label
        if v in (squash(code), squash(label), squash(name)):
            return code
    return value  # laissé tel quel → le formulaire signalera l'erreur


def _validate_rows(rows, default_role):
    seen = set()
    checked = []
    for n, row in enumerate(rows, start=2):
        role = ROLE_ALIASES.get(_norm(row.get("role")), default_role) if row.get("role") else default_role
        data = {
            "first_name": row.get("first_name", ""),
            "last_name": row.get("last_name", ""),
            "email": (row.get("email") or "").strip().lower(),
            "role": role,
            "academic_level": _program_code(row.get("academic_level")) if role == "student" else "",
            "student_id": row.get("student_id", ""),
            "phone": row.get("phone", ""),
            "send_invitation": "on",
            "is_active": "on",
        }
        form = AdminUserCreateForm(data)
        errors = []
        if not form.is_valid():
            for field, errs in form.errors.items():
                label = form.fields[field].label if field in form.fields else ""
                errors += [f"{label} : {e}" if label else str(e) for e in errs]
        if data["email"] in seen:
            errors.append("Email en double dans le fichier")
        seen.add(data["email"])
        checked.append({"line": n, "data": data, "errors": errors})
    return checked


@login_required
@admin_required
def users_import(request):
    if request.method == "POST" and request.POST.get("step") == "confirm":
        rows = request.session.pop(IMPORT_SESSION_KEY, None)
        if not rows:
            messages.error(request, "Aperçu expiré : déposez à nouveau le fichier.")
            return redirect("courses:admin_users_import")
        from .auth_views import send_account_invitation

        created, sent, skipped = [], 0, 0
        send = request.POST.get("send_invitations") == "on"
        for row in _validate_rows(rows, "student"):
            if row["errors"]:
                skipped += 1
                continue
            data = dict(row["data"])
            if not send:
                data.pop("send_invitation")
                # Sans invitation : mot de passe aléatoire jamais communiqué (la personne passera par « mot de passe oublié »).
                data["password"] = data["password_confirm"] = _random_password()
            form = AdminUserCreateForm(data)
            if not form.is_valid():
                skipped += 1
                continue
            user = form.save()
            created.append(user)
            if send and send_account_invitation(request, user, invited_by=request.user):
                sent += 1
        audit(request, A.IMPORT, f"Import en masse : {len(created)} compte(s) créé(s), {skipped} ligne(s) ignorée(s)",
              changes={"Comptes": [None, [u.username for u in created][:100]]})
        msg = f"✅ {len(created)} compte(s) créé(s)"
        if send:
            msg += f", {sent} invitation(s) envoyée(s)"
        if skipped:
            msg += f" — {skipped} ligne(s) ignorée(s) (erreurs)"
        messages.success(request, msg)
        return redirect(reverse("courses:admin_users") + "?sort=")

    preview = None
    if request.method == "POST" and request.FILES.get("file"):
        default_role = request.POST.get("default_role") if request.POST.get("default_role") in ("student", "teacher") else "student"
        try:
            rows, truncated = _read_table(request.FILES["file"])
        except Exception as exc:  # fichier illisible
            messages.error(request, f"Fichier illisible : {exc}")
            return redirect("courses:admin_users_import")
        checked = _validate_rows(rows, default_role)
        request.session[IMPORT_SESSION_KEY] = [r["data"] for r in checked]
        preview = {
            "rows": checked,
            "ok": sum(1 for r in checked if not r["errors"]),
            "ko": sum(1 for r in checked if r["errors"]),
            "truncated": truncated,
            "file": request.FILES["file"].name,
            "roles": Counter(r["data"]["role"] for r in checked if not r["errors"]).most_common(),
        }
    return render(request, "courses/admin/users_import.html", {
        "preview": preview, "max_rows": MAX_IMPORT_ROWS, "programs": PROGRAM_CHOICES,
    })


def _random_password():
    import secrets

    return secrets.token_urlsafe(14)


@login_required
@admin_required
def users_import_template(request):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Utilisateurs"
    ws.append(["prenom", "nom", "email", "role", "parcours", "matricule", "telephone"])
    ws.append(["Sara", "Mansouri", "sara.mansouri@esprit.tn", "etudiant", "1A", "241JFT0001", "+216 20 000 000"])
    ws.append(["Karim", "Trabelsi", "karim.trabelsi@esprit.tn", "enseignant", "", "", ""])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="5B5CE2")
    for col, width in zip("ABCDEFG", (14, 16, 30, 12, 12, 14, 18)):
        ws.column_dimensions[col].width = width
    ref = wb.create_sheet("Parcours valides")
    ref.append(["Code", "Libellé"])
    for code, label in PROGRAM_CHOICES:
        ref.append([code, label])
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="modele-import-unisphere.xlsx"'
    return resp


# ═══ 2. Actions groupées ══════════════════════════════════


@login_required
@admin_required
@require_POST
def users_bulk(request):
    from .auth_views import invitation_pending, send_account_invitation

    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    action = request.POST.get("action") or ""
    back = request.POST.get("next") or reverse("courses:admin_users")
    if not ids:
        messages.error(request, "Sélectionnez au moins un utilisateur.")
        return redirect(back)
    users = list(get_user_model().objects.filter(pk__in=ids).select_related("profile"))
    # Jamais sur soi-même ni sur un superutilisateur (évite de se bloquer).
    protected = [u for u in users if u.pk == request.user.pk or u.is_superuser]
    users = [u for u in users if u not in protected]
    names = [u.username for u in users]
    done = 0
    if action in ("activate", "deactivate"):
        value = action == "activate"
        for u in users:
            if u.is_active != value:
                u.is_active = value
                u.save(update_fields=["is_active"])
                done += 1
        label = "activé(s)" if value else "désactivé(s)"
    elif action == "program":
        code = request.POST.get("program") or ""
        if code not in PROGRAM_LABELS:
            messages.error(request, "Choisissez un parcours.")
            return redirect(back)
        done = UserProfile.objects.filter(user__in=users, role=UserProfile.Role.STUDENT).update(academic_level=code)
        label = f"passé(s) en {PROGRAM_LABELS[code]}"
    elif action == "role":
        role = request.POST.get("role") or ""
        if role not in (UserProfile.Role.STUDENT, UserProfile.Role.TEACHER):
            messages.error(request, "Choisissez un rôle.")
            return redirect(back)
        done = UserProfile.objects.filter(user__in=users).exclude(role=UserProfile.Role.ADMIN).update(role=role)
        label = f"passé(s) {dict(UserProfile.Role.choices)[role].lower()}"
    elif action == "invite":
        for u in users:
            if invitation_pending(u) and send_account_invitation(request, u, invited_by=request.user):
                done += 1
        label = "invité(s) à nouveau"
    elif action == "delete":
        if request.POST.get("confirm") != "SUPPRIMER":
            messages.error(request, "Pour supprimer, tapez SUPPRIMER dans la case de confirmation.")
            return redirect(back)
        for u in users:
            audit(request, A.USER_DELETE, f"Suppression (action groupée) de @{u.username}", target=None,
                  changes=admin_tools.user_snapshot(u))
            u.delete()
            done += 1
        label = "supprimé(s)"
    elif action == "export":
        return _export_users(request, get_user_model().objects.filter(pk__in=[u.pk for u in users]).select_related("profile"),
                             request.POST.get("format") or "xlsx", "Sélection")
    else:
        messages.error(request, "Action inconnue.")
        return redirect(back)
    audit(request, A.BULK, f"Action groupée « {action} » : {done} compte(s) {label}",
          changes={"Comptes": [None, names[:100]]})
    msg = f"{done} compte(s) {label}."
    if protected:
        msg += f" ({len(protected)} ignoré(s) : votre compte / superutilisateur.)"
    messages.success(request, msg)
    return redirect(back)


# ═══ 3. Export ════════════════════════════════════════════


def _export_rows(users):
    absent = UserPreferences.absent_user_ids()
    groups = {}
    for g in StudentGroup.objects.prefetch_related("students"):
        for s in g.students.all():
            groups.setdefault(s.pk, []).append(g.name)
    for u in users:
        p = getattr(u, "profile", None)
        yield [
            u.username, u.last_name, u.first_name, u.email,
            p.get_role_display() if p else "",
            p.get_academic_level_display() if p and p.role == UserProfile.Role.STUDENT else "",
            ", ".join(groups.get(u.pk, [])),
            p.student_id if p else "", p.phone if p else "",
            "Actif" if u.is_active else "Désactivé",
            "Oui" if u.pk in absent else "",
            timezone.localtime(u.date_joined).strftime("%d/%m/%Y"),
            timezone.localtime(u.last_login).strftime("%d/%m/%Y %H:%M") if u.last_login else "Jamais",
        ]


EXPORT_HEADER = ["Identifiant", "Nom", "Prénom", "Email", "Rôle", "Parcours", "Groupe(s)", "Matricule",
                 "Téléphone", "Statut", "Absent", "Inscrit le", "Dernière connexion"]


def _export_users(request, users, fmt, label):
    stamp = timezone.localdate().strftime("%Y-%m-%d")
    rows = list(_export_rows(users))
    audit(request, A.EXPORT, f"Export {fmt.upper()} de {len(rows)} utilisateur(s) ({label})")
    if fmt == "pdf":
        from .data_export import build_users_pdf

        resp = HttpResponse(build_users_pdf(EXPORT_HEADER, rows, label, request.user), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="utilisateurs-{stamp}.pdf"'
        return resp
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Utilisateurs"
    ws.append(EXPORT_HEADER)
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="5B5CE2")
    for i, h in enumerate(EXPORT_HEADER, start=1):
        width = max([len(h)] + [len(str(r[i - 1])) for r in rows[:300]]) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(width, 40)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="utilisateurs-{stamp}.xlsx"'
    return resp


# ═══ 4. Journal d'audit ═══════════════════════════════════


@login_required
@admin_required
def audit_log(request):
    logs = AuditLog.objects.select_related("actor", "target")
    q = (request.GET.get("q") or "").strip()
    action = request.GET.get("action") or ""
    period = request.GET.get("period") or ""
    if q:
        logs = logs.filter(Q(summary__icontains=q) | Q(actor_label__icontains=q) | Q(target_label__icontains=q))
    if action in A.values:
        logs = logs.filter(action=action)
    if period in ("1", "7", "30"):
        logs = logs.filter(created_at__gte=timezone.now() - timedelta(days=int(period)))
    if request.GET.get("format") == "xlsx":
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Date", "Auteur", "Action", "Compte concerné", "Résumé", "Modifications", "IP"])
        for log in logs[:5000]:
            ws.append([
                timezone.localtime(log.created_at).strftime("%d/%m/%Y %H:%M:%S"), log.actor_label,
                log.get_action_display(), log.target_label, log.summary,
                "; ".join(f"{k} : {v[0]} → {v[1]}" for k, v in log.changes.items() if isinstance(v, list)),
                log.ip_address or "",
            ])
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = 'attachment; filename="journal-audit.xlsx"'
        return resp
    page = Paginator(logs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "courses/admin/audit_log.html", {
        "page": page, "q": q, "action": action, "period": period,
        "actions": A.choices, "filter_qs": params.urlencode(),
        "today_count": AuditLog.objects.filter(created_at__date=timezone.localdate()).count(),
    })


# ═══ 5. Centre de sécurité ════════════════════════════════


@login_required
@admin_required
def security_center(request):
    if request.method == "POST":
        if request.POST.get("action") == "unlock":
            lock = AccountLock.objects.filter(pk=request.POST.get("lock")).select_related("user").first()
            if lock:
                user = lock.user
                lock.delete()
                audit(request, A.UNLOCK, f"Déverrouillage du compte @{user.username}", target=user)
                messages.success(request, f"🔓 Compte @{user.username} déverrouillé.")
        return redirect("courses:admin_security")
    now = timezone.now()
    day = now - timedelta(hours=24)
    failed = LoginHistory.objects.filter(event=LoginHistory.Event.FAILED, created_at__gte=day)
    ip_rows = (
        failed.exclude(ip_address__isnull=True).values("ip_address")
        .annotate(n=Count("id"), accounts=Count("username", distinct=True)).order_by("-n")[:10]
    )
    locks = AccountLock.objects.filter(locked_until__gt=now).select_related("user")
    watched = AccountLock.objects.filter(locked_until__lte=now, failures__gt=0,
                                         locked_at__gte=now - admin_tools.LOCK_WINDOW).select_related("user")
    alerts = LoginAlert.objects.select_related("user")[:20]
    blocked = LoginAlert.objects.filter(status=LoginAlert.Status.BLOCKED, created_at__gte=now - timedelta(days=30))
    # Courbe des échecs sur 24 h (par heure)
    hours = Counter(timezone.localtime(t).replace(minute=0, second=0, microsecond=0)
                    for t in failed.values_list("created_at", flat=True))
    start = timezone.localtime(now).replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    series = [(start + timedelta(hours=i)) for i in range(24)]
    return render(request, "courses/admin/security_center.html", {
        "kpi": {
            "failed": failed.count(),
            "locked": locks.count(),
            "pending_alerts": LoginAlert.objects.filter(status=LoginAlert.Status.PENDING).count(),
            "blocked": blocked.count(),
            "suspicious_ips": sum(1 for r in ip_rows if r["n"] >= admin_tools.LOCK_MAX_FAILURES),
        },
        "ip_rows": ip_rows,
        "threshold": admin_tools.LOCK_MAX_FAILURES,
        "locks": locks,
        "watched": watched,
        "alerts": alerts,
        "policy": {
            "max": admin_tools.LOCK_MAX_FAILURES,
            "window": int(admin_tools.LOCK_WINDOW.total_seconds() // 60),
            "duration": int(admin_tools.LOCK_DURATION.total_seconds() // 60),
        },
        "chart_failed": {"labels": [h.strftime("%Hh") for h in series], "data": [hours.get(h, 0) for h in series]},
        "recent_failed": failed.select_related("user")[:15],
    })


# ═══ 6. « Se connecter en tant que » ══════════════════════


@login_required
@admin_required
@require_POST
def impersonate_start(request, pk):
    target = get_object_or_404(get_user_model(), pk=pk)
    if admin_tools.impersonator(request):
        messages.error(request, "Revenez d’abord à votre compte administrateur.")
        return redirect("courses:role_home")
    if not admin_tools.can_impersonate(request.user, target):
        messages.error(request, "Impossible : compte administrateur, désactivé, ou votre propre compte.")
        return redirect("courses:admin_user_detail", pk=pk)
    admin_tools.start_impersonation(request, target)
    messages.warning(request, f"🕵️ Vous voyez maintenant UniSphere comme {_name(target)}.")
    return redirect("courses:role_home")


@require_POST
def impersonate_stop(request):
    target = request.user
    admin = admin_tools.stop_impersonation(request)
    if admin is None:
        return redirect("login")
    messages.success(request, "👋 Vous êtes revenu(e) à votre compte administrateur.")
    return redirect("courses:admin_user_detail", pk=target.pk)


# ═══ 9. Groupes / classes ═════════════════════════════════


def _students_qs():
    return get_user_model().objects.filter(profile__role=UserProfile.Role.STUDENT, is_active=True).select_related("profile")


def _teachers_qs():
    return get_user_model().objects.filter(profile__role=UserProfile.Role.TEACHER, is_active=True).order_by("last_name", "first_name")


@login_required
@admin_required
def groups(request):
    year = request.GET.get("year") or StudentGroup.current_year()
    if request.method == "POST":
        action = request.POST.get("action")
        program = request.POST.get("program") or ""
        year_post = (request.POST.get("academic_year") or StudentGroup.current_year()).strip()[:9]
        if program not in PROGRAM_LABELS:
            messages.error(request, "Choisissez un parcours.")
            return redirect("courses:admin_groups")
        if action == "create":
            name = (request.POST.get("name") or "").strip()[:40]
            if not name:
                messages.error(request, "Donnez un nom au groupe.")
            elif StudentGroup.objects.filter(name__iexact=name, academic_year=year_post).exists():
                messages.error(request, f"Le groupe {name} existe déjà pour {year_post}.")
            else:
                g = StudentGroup.objects.create(name=name, program=program, academic_year=year_post)
                audit(request, A.GROUP, f"Création du groupe {g}")
                return redirect("courses:admin_group_detail", pk=g.pk)
        elif action == "split":
            # Répartition automatique : les étudiants du parcours sans groupe cette année.
            try:
                count = max(1, min(12, int(request.POST.get("count") or 2)))
            except ValueError:
                count = 2
            taken = StudentGroup.objects.filter(academic_year=year_post).values_list("students", flat=True)
            pool = list(_students_qs().filter(profile__academic_level=program).exclude(pk__in=[t for t in taken if t])
                        .order_by("last_name", "first_name", "username"))
            if not pool:
                messages.info(request, "Tous les étudiants de ce parcours ont déjà un groupe.")
                return redirect(reverse("courses:admin_groups") + f"?year={year_post}")
            created = []
            existing = StudentGroup.objects.filter(academic_year=year_post, program=program).count()
            for i in range(count):
                name = f"{program}-{existing + i + 1}"
                g, _ = StudentGroup.objects.get_or_create(name=name, academic_year=year_post, defaults={"program": program})
                created.append(g)
            for i, s in enumerate(pool):  # répartition équilibrée, ordre alphabétique
                created[i * count // len(pool)].students.add(s)
            audit(request, A.GROUP, f"Répartition automatique de {len(pool)} étudiant(s) de {program} en {count} groupe(s)")
            messages.success(request, f"✨ {len(pool)} étudiant(s) répartis en {count} groupe(s).")
        return redirect(reverse("courses:admin_groups") + f"?year={year_post}")

    qs = StudentGroup.objects.filter(academic_year=year).annotate(
        n=Count("students", distinct=True), t=Count("teachers", distinct=True)
    ).prefetch_related("teachers")
    years = sorted(set(StudentGroup.objects.values_list("academic_year", flat=True)) | {StudentGroup.current_year()}, reverse=True)
    grouped = set(StudentGroup.objects.filter(academic_year=year).values_list("students", flat=True))
    without = Counter(_students_qs().exclude(pk__in=[g for g in grouped if g]).values_list("profile__academic_level", flat=True))
    return render(request, "courses/admin/groups.html", {
        "groups": qs, "year": year, "years": years, "programs": PROGRAM_CHOICES,
        "without": [(c, PROGRAM_LABELS.get(c, c), n) for c, n in sorted(without.items()) if c],
        "current_year": StudentGroup.current_year(),
    })


@login_required
@admin_required
def group_detail(request, pk):
    group = get_object_or_404(StudentGroup, pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_students":
            ids = [i for i in request.POST.getlist("students") if i.isdigit()]
            added = _students_qs().filter(pk__in=ids)
            group.students.add(*added)
            messages.success(request, f"{added.count()} étudiant(s) ajouté(s).")
        elif action == "remove_student":
            group.students.remove(*get_user_model().objects.filter(pk=request.POST.get("user")))
        elif action == "teachers":
            ids = [i for i in request.POST.getlist("teachers") if i.isdigit()]
            group.teachers.set(_teachers_qs().filter(pk__in=ids))
            messages.success(request, "Enseignants référents mis à jour.")
        elif action == "rename":
            name = (request.POST.get("name") or "").strip()[:40]
            if name and not StudentGroup.objects.filter(name__iexact=name, academic_year=group.academic_year).exclude(pk=group.pk).exists():
                group.name = name
                group.save(update_fields=["name"])
        elif action == "delete":
            audit(request, A.GROUP, f"Suppression du groupe {group}")
            group.delete()
            messages.success(request, "Groupe supprimé.")
            return redirect("courses:admin_groups")
        audit(request, A.GROUP, f"Groupe {group} : {action}")
        return redirect("courses:admin_group_detail", pk=group.pk)
    members = group.students.select_related("profile").order_by("last_name", "first_name")
    in_year = StudentGroup.objects.filter(academic_year=group.academic_year).exclude(pk=group.pk).values_list("students", flat=True)
    candidates = _students_qs().filter(profile__academic_level=group.program).exclude(
        pk__in=[m.pk for m in members] + [i for i in in_year if i]
    ).order_by("last_name", "first_name")
    others = _students_qs().exclude(profile__academic_level=group.program).exclude(pk__in=[m.pk for m in members]).order_by("profile__academic_level", "last_name")
    return render(request, "courses/admin/group_detail.html", {
        "group": group, "members": members, "candidates": candidates, "others": others[:300],
        "teachers": _teachers_qs(), "group_teachers": set(group.teachers.values_list("pk", flat=True)),
        "absent_ids": UserPreferences.absent_user_ids(),
    })


# ═══ 10. Absences ═════════════════════════════════════════


@login_required
@admin_required
def absences(request):
    if request.method == "POST" and request.POST.get("action") == "end":
        prefs = UserPreferences.objects.filter(pk=request.POST.get("prefs")).select_related("user").first()
        if prefs and prefs.absence_active:
            prefs.absence_until = None
            prefs.absence_reason = ""
            prefs.absence_message = ""
            prefs.save()
            Notification.objects.create(
                recipient=prefs.user, title="Mode absence terminé",
                message="L’administration a mis fin à votre mode absence. Bon retour !",
                link=reverse("courses:settings") + "#absence",
            )
            audit(request, A.ABSENCE, f"Fin du mode absence de @{prefs.user.username} par l’administration", target=prefs.user)
            messages.success(request, "Absence terminée.")
        return redirect("courses:admin_absences")
    today = timezone.localdate()
    qs = UserPreferences.objects.filter(absence_until__gte=today).select_related("user", "user__profile").order_by("absence_until")
    role = request.GET.get("role") or ""
    reason = request.GET.get("reason") or ""
    if role in (UserProfile.Role.STUDENT, UserProfile.Role.TEACHER):
        qs = qs.filter(user__profile__role=role)
    if reason in UserPreferences.AbsenceReason.values:
        qs = qs.filter(absence_reason=reason)
    rows = list(qs)
    all_active = UserPreferences.objects.filter(absence_until__gte=today)
    return render(request, "courses/admin/absences.html", {
        "rows": rows, "role": role, "reason": reason, "today": today,
        "reasons": UserPreferences.AbsenceReason.choices,
        "kpi": {
            "total": all_active.count(),
            "students": all_active.filter(user__profile__role=UserProfile.Role.STUDENT).count(),
            "teachers": all_active.filter(user__profile__role=UserProfile.Role.TEACHER).count(),
            "back_week": all_active.filter(absence_until__lte=today + timedelta(days=7)).count(),
        },
        "by_reason": Counter(dict(UserPreferences.AbsenceReason.choices).get(r, r) for r in all_active.values_list("absence_reason", flat=True)).most_common(),
    })


# ═══ 11. Suivi des enseignants ════════════════════════════

TEACHER_PROFILE_FIELDS = (
    ("photo", "photo"), ("department", "département"), ("grade", "grade"),
    ("specialties", "spécialités"), ("office", "bureau"), ("office_hours", "permanences"),
)


def _teacher_rows():
    from .auth_views import invitation_pending

    since = timezone.now() - timedelta(days=30)
    absent = UserPreferences.absent_user_ids()
    rows = []
    for t in get_user_model().objects.filter(profile__role=UserProfile.Role.TEACHER).select_related("profile").order_by("last_name", "first_name"):
        p = t.profile
        missing = [label for field, label in TEACHER_PROFILE_FIELDS if not getattr(p, field)]
        rows.append({
            "user": t, "profile": p,
            "pending": invitation_pending(t),
            "completeness": round(100 * (len(TEACHER_PROFILE_FIELDS) - len(missing)) / len(TEACHER_PROFILE_FIELDS)),
            "missing": missing,
            "students": get_user_model().objects.filter(
                Q(enrollments__course__instructor=t) | Q(student_groups__teachers=t),
                profile__role=UserProfile.Role.STUDENT).distinct().count(),
            "groups": t.taught_groups.count(),
            "followups": StudentFollowUp.objects.filter(teacher=t).count(),
            "sessions_30": AttendanceSession.objects.filter(teacher=t, created_at__gte=since).count(),
            "announcements_30": Announcement.objects.filter(sender=t, created_at__gte=since).count(),
            "absent": t.pk in absent,
        })
    return rows


@login_required
@admin_required
def teachers_overview(request):
    from .auth_views import send_account_invitation

    if request.method == "POST":
        action = request.POST.get("action")
        rows = _teacher_rows()
        if action == "remind":
            targets = [r for r in rows if r["missing"] and not r["pending"] and r["user"].is_active]
            only = request.POST.get("user")
            if only:
                targets = [r for r in targets if str(r["user"].pk) == only]
            for r in targets:
                Notification.objects.create(
                    recipient=r["user"], title="✏️ Complétez votre profil professionnel",
                    message="Vos étudiants voient votre profil : il manque " + ", ".join(r["missing"]) + ".",
                    level=Notification.Level.WARNING, link=reverse("courses:profile_edit"),
                )
            audit(request, A.REMINDER, f"Rappel « profil incomplet » envoyé à {len(targets)} enseignant(s)")
            messages.success(request, f"📩 Rappel envoyé à {len(targets)} enseignant(s).")
        elif action == "invite":
            sent = sum(1 for r in rows if r["pending"] and send_account_invitation(request, r["user"], invited_by=request.user))
            audit(request, A.INVITE, f"Invitations renvoyées à {sent} enseignant(s)")
            messages.success(request, f"📧 {sent} invitation(s) renvoyée(s).")
        return redirect("courses:admin_teachers")
    rows = _teacher_rows()
    return render(request, "courses/admin/teachers.html", {
        "rows": rows,
        "kpi": {
            "total": len(rows),
            "pending": sum(1 for r in rows if r["pending"]),
            "incomplete": sum(1 for r in rows if r["missing"]),
            "active_30": sum(1 for r in rows if r["user"].last_login and r["user"].last_login >= timezone.now() - timedelta(days=30)),
            "avg_completeness": round(sum(r["completeness"] for r in rows) / len(rows)) if rows else 0,
        },
    })


# ═══ 12. Données personnelles ═════════════════════════════


@login_required
@admin_required
def privacy(request):
    try:
        months = max(3, min(60, int(request.GET.get("months") or 12)))
    except ValueError:
        months = 12
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "anonymize":
            if request.POST.get("confirm") != "ANONYMISER":
                messages.error(request, "Tapez ANONYMISER pour confirmer (action irréversible).")
                return redirect(reverse("courses:admin_privacy") + f"?months={months}")
            ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
            done = 0
            for u in get_user_model().objects.filter(pk__in=ids, is_superuser=False):
                if user_is_admin(u) or u.pk == request.user.pk:
                    continue
                old = u.username
                admin_tools.anonymize_user(u)
                audit(request, A.ANONYMIZE, f"Anonymisation du compte inactif @{old}", target=u)
                done += 1
            messages.success(request, f"🧹 {done} compte(s) anonymisé(s).")
        elif action in ("approve", "reject"):
            req = AccountDeletionRequest.objects.filter(pk=request.POST.get("request"), status=AccountDeletionRequest.Status.PENDING).select_related("user").first()
            if req and req.user:
                note = (request.POST.get("note") or "").strip()[:300]
                req.processed_by, req.processed_at, req.admin_note = request.user, timezone.now(), note
                if action == "approve" and not user_is_admin(req.user):
                    user = req.user
                    req.status = AccountDeletionRequest.Status.APPROVED
                    req.save()
                    admin_tools.anonymize_user(user)
                    audit(request, A.DELETION_REQUEST, f"Demande de suppression acceptée : {req.user_label} anonymisé", target=user)
                    messages.success(request, f"Compte de {req.user_label} anonymisé.")
                else:
                    req.status = AccountDeletionRequest.Status.REJECTED
                    req.save()
                    Notification.objects.create(
                        recipient=req.user, title="Demande de suppression de compte refusée",
                        message=note or "Contactez l’administration pour en savoir plus.",
                        level=Notification.Level.WARNING, link=reverse("courses:settings") + "#data",
                    )
                    audit(request, A.DELETION_REQUEST, f"Demande de suppression refusée : {req.user_label}", target=req.user,
                          changes={"Réponse": [None, note]})
                    messages.info(request, "Demande refusée, la personne a été prévenue.")
        return redirect(reverse("courses:admin_privacy") + f"?months={months}")

    limit = timezone.now() - timedelta(days=30 * months)
    inactive = get_user_model().objects.filter(
        Q(last_login__lt=limit) | Q(last_login__isnull=True, date_joined__lt=limit),
        is_superuser=False,
    ).exclude(profile__role=UserProfile.Role.ADMIN).exclude(username__startswith="anonyme-").select_related("profile").order_by("last_login")
    return render(request, "courses/admin/privacy.html", {
        "months": months,
        "inactive": inactive[:300],
        "inactive_count": inactive.count(),
        "requests": AccountDeletionRequest.objects.select_related("user", "processed_by")[:50],
        "pending": AccountDeletionRequest.objects.filter(status=AccountDeletionRequest.Status.PENDING).count(),
        "anonymized": get_user_model().objects.filter(username__startswith="anonyme-").count(),
    })


@login_required
@require_POST
def account_deletion_request(request):
    """Côté utilisateur (Paramètres → Mes données) : demander / annuler la suppression."""
    pending = AccountDeletionRequest.objects.filter(user=request.user, status=AccountDeletionRequest.Status.PENDING).first()
    if request.POST.get("action") == "cancel":
        if pending:
            pending.status = AccountDeletionRequest.Status.CANCELLED
            pending.save(update_fields=["status"])
            messages.success(request, "Demande de suppression annulée.")
    elif user_is_admin(request.user):
        messages.error(request, "Un compte administrateur ne peut pas être supprimé de cette façon.")
    elif not pending:
        AccountDeletionRequest.objects.create(
            user=request.user, user_label=f"{_name(request.user)} (@{request.user.username})",
            reason=(request.POST.get("reason") or "").strip()[:1000],
        )
        audit(request, A.DELETION_REQUEST, "Demande de suppression de compte envoyée", target=request.user)
        for admin in get_user_model().objects.filter(Q(is_superuser=True) | Q(profile__role=UserProfile.Role.ADMIN), is_active=True).exclude(preferences__admin_notify_deletion=False).distinct():
            Notification.objects.create(
                recipient=admin, title="🗑️ Nouvelle demande de suppression de compte",
                message=f"{_name(request.user)} (@{request.user.username}) demande la suppression de son compte.",
                level=Notification.Level.WARNING, link=reverse("courses:admin_privacy"),
            )
        messages.success(request, "📨 Demande envoyée à l’administration. Vous serez prévenu(e) de sa décision.")
    return redirect(reverse("courses:settings") + "#data")
