"""
Export « Mes données » au format PDF (ReportLab).

Le rapport contient le compte, le profil, les paramètres, l'empreinte
d'activité, l'historique des connexions et les binômes. La signature
faciale n'est jamais incluse : seul le fait que Face ID soit activé l'est.
"""

from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .models import LoginHistory, StudyPair, UserActivity, UserPreferences
from .roles import get_profile

PRIMARY = colors.HexColor("#5b5ce2")
INK = colors.HexColor("#1e293b")
MUTED = colors.HexColor("#64748b")
SOFT = colors.HexColor("#eef2ff")
LINE = colors.HexColor("#e2e8f0")


def _txt(value):
    """Texte sûr pour Paragraph : échappé, et limité aux caractères des polices PDF standard."""
    if value is None or value == "":
        return "—"
    s = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.encode("cp1252", "replace").decode("cp1252")


def _local(dt, fmt="%d/%m/%Y %H:%M"):
    return timezone.localtime(dt).strftime(fmt) if dt else "—"


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20,
                                textColor=INK, alignment=0, spaceAfter=2, leading=24),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=9.5, textColor=MUTED, leading=13),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=13,
                             textColor=PRIMARY, spaceBefore=12, spaceAfter=6),
        "cell": ParagraphStyle("c", parent=base["Normal"], fontSize=9, textColor=INK, leading=12),
        "key": ParagraphStyle("k", parent=base["Normal"], fontSize=9, textColor=MUTED, leading=12),
        "stat": ParagraphStyle("st", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=16,
                               textColor=PRIMARY, alignment=TA_CENTER, leading=19),
        "statl": ParagraphStyle("sl", parent=base["Normal"], fontSize=8, textColor=MUTED,
                                alignment=TA_CENTER, leading=10),
        "note": ParagraphStyle("n", parent=base["Normal"], fontSize=8.5, textColor=MUTED, leading=11),
    }


def _kv_table(rows, st, width):
    data = [[Paragraph(_txt(k), st["key"]), Paragraph(_txt(v), st["cell"])] for k, v in rows]
    t = Table(data, colWidths=[width * 0.34, width * 0.66])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _grid(header, rows, st, widths):
    data = [[Paragraph(f"<b>{_txt(h)}</b>", st["cell"]) for h in header]]
    data += [[Paragraph(_txt(c), st["cell"]) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def build_user_data_pdf(user):
    profile = get_profile(user)
    prefs = UserPreferences.for_user(user)
    st = _styles()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=18 * mm,
        title=f"UniSphere — Données de {user.username}", author="UniSphere",
    )
    width = doc.width
    now = timezone.now()
    story = []

    # ─── En-tête ───
    logo = Path(settings.BASE_DIR) / "static" / "img" / "logo-unisphere.png"
    head_text = [
        Paragraph("Mes données personnelles", st["title"]),
        Paragraph(
            f"UniSphere · {_txt(user.get_full_name() or user.username)} ({_txt(user.username)})"
            f"<br/>Rapport généré le {_local(now)}", st["sub"]),
    ]
    if logo.exists():
        head = Table([[Image(str(logo), width=16 * mm, height=16 * mm), head_text]],
                     colWidths=[20 * mm, width - 20 * mm])
    else:
        head = Table([[head_text]], colWidths=[width])
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, PRIMARY),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story += [head, Spacer(1, 8)]

    # ─── Empreinte ───
    activity_30 = UserActivity.objects.filter(user=user, created_at__gte=now - timedelta(days=30))
    stats = [
        (LoginHistory.objects.filter(user=user, event=LoginHistory.Event.LOGIN).count(), "connexions"),
        (activity_30.dates("created_at", "day").count(), "jours actifs (30 j)"),
        (activity_30.count(), "pages consultées (30 j)"),
        ((now - user.date_joined).days, "jours d’ancienneté"),
    ]
    if profile.is_student:
        stats.append((StudyPair.for_user(user).count(), "binômes"))
    cells = [[Paragraph(str(v), st["stat"]), Paragraph(_txt(l), st["statl"])] for v, l in stats]
    stat_table = Table([[c for c in cells]], colWidths=[width / len(cells)] * len(cells))
    stat_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SOFT),
        ("BOX", (0, 0), (-1, -1), 0, colors.white),
        ("INNERGRID", (0, 0), (-1, -1), 3, colors.white),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story += [Paragraph("Mon empreinte sur UniSphere", st["h2"]), stat_table]

    # ─── Compte & profil ───
    story += [KeepTogether([Paragraph("Compte", st["h2"]), _kv_table([
        ("Identifiant", user.username),
        ("Prénom", user.first_name),
        ("Nom", user.last_name),
        ("Email", user.email),
        ("Inscrit le", _local(user.date_joined)),
        ("Dernière connexion", _local(user.last_login)),
        ("Statut", "Actif" if user.is_active else "Désactivé"),
    ], st, width)])]

    profile_rows = [
        ("Rôle", profile.get_role_display()),
        ("Email vérifié", "Oui" if profile.email_verified else "Non"),
        ("Face ID", f"Activé le {_local(profile.face_enabled_at, '%d/%m/%Y')}"
         if profile.face_login_enabled else "Non activé"),
    ]
    is_teacher = profile.role == profile.Role.TEACHER
    if profile.academic_level and not is_teacher:
        profile_rows.append(("Parcours", profile.get_academic_level_display()))
    if profile.gender:
        profile_rows.append(("Sexe", profile.get_gender_display()))
    if is_teacher:
        profile_rows += [
            ("Téléphone", profile.phone),
            ("Département", profile.get_department_display()),
            ("Grade", profile.get_grade_display()),
            ("Spécialités", ", ".join(profile.specialty_list)),
            ("Bureau", profile.office),
            ("Permanences", profile.office_hours),
            ("Bio", profile.bio),
        ]
    else:
        profile_rows += [
            ("Téléphone", profile.phone),
            ("Compétences", ", ".join(profile.skill_list)),
            ("Centres d’intérêt", ", ".join(profile.interest_list)),
            ("Bio", profile.bio),
        ]
    story += [KeepTogether([Paragraph("Profil", st["h2"]), _kv_table(profile_rows, st, width)])]

    # ─── Paramètres ───
    pref_rows = [
        ("Thème", prefs.get_theme_display()),
        ("Couleur principale", prefs.get_accent_display()),
        ("Taille du texte", prefs.get_text_size_display()),
        ("Animations réduites", "Oui" if prefs.reduce_motion else "Non"),
    ]
    if profile.is_student:
        pref_rows += [
            ("Visible dans le matching", "Oui" if prefs.matching_visible else "Non"),
            ("Accepte les invitations", "Oui" if prefs.accept_pair_invites else "Non"),
            ("Présence visible", "Oui" if prefs.show_presence else "Non"),
            ("Disponibilités", ", ".join(UserPreferences.slot_label(s) for s in prefs.availability)
             or "Aucune"),
        ]
    if is_teacher:
        pref_rows += [
            ("Permanences dans mes messages", "Oui" if prefs.sign_with_office_hours else "Non"),
            ("Signature", prefs.message_signature),
            ("Clôture auto. des séances", f"{prefs.attendance_autoclose_hours} h"),
        ]
    story += [KeepTogether([Paragraph("Paramètres", st["h2"]), _kv_table(pref_rows, st, width)])]

    # ─── Activité d'enseignant (résumé : jamais le contenu des notes privées) ───
    if is_teacher:
        from .models import Announcement, AttendanceSession, FollowUpNote, StudentFollowUp

        story += [KeepTogether([Paragraph("Mon activité d’enseignant", st["h2"]), _kv_table([
            ("Étudiants suivis", str(StudentFollowUp.objects.filter(teacher=user).count())),
            ("Notes privées", f"{FollowUpNote.objects.filter(teacher=user, kind='note').count()} (contenu non exporté)"),
            ("Messages d’encouragement", str(FollowUpNote.objects.filter(teacher=user, kind='message').count())),
            ("Séances de présence", str(AttendanceSession.objects.filter(teacher=user).count())),
            ("Annonces envoyées", str(Announcement.objects.filter(sender=user).count())),
        ], st, width)])]

    # ─── Historique des connexions ───
    history = LoginHistory.objects.filter(user=user).order_by("-created_at")[:40]
    story.append(Paragraph("Historique des connexions (40 dernières)", st["h2"]))
    if history:
        story.append(_grid(
            ["Date", "Événement", "Navigateur", "Adresse IP"],
            [(_local(h.created_at), h.get_event_display(), h.browser_label, h.ip_address or "—")
             for h in history],
            st, [width * 0.28, width * 0.24, width * 0.22, width * 0.26],
        ))
    else:
        story.append(Paragraph("Aucune connexion enregistrée.", st["note"]))

    # ─── Binômes ───
    if profile.is_student:
        pairs = StudyPair.for_user(user).select_related("inviter", "invitee")
        story.append(Paragraph("Mes binômes", st["h2"]))
        if pairs:
            rows = []
            for p in pairs:
                partner = p.partner_of(user)
                rows.append((
                    partner.get_full_name() or partner.username,
                    p.get_status_display(),
                    _local(p.created_at, "%d/%m/%Y"),
                    str(p.chat.filter(author=user).count()),
                    f"{p.tasks.filter(done=True).count()}/{p.tasks.count()}",
                ))
            story.append(_grid(
                ["Binôme", "Statut", "Créé le", "Mes messages", "Tâches faites"], rows, st,
                [width * 0.32, width * 0.16, width * 0.18, width * 0.17, width * 0.17],
            ))
        else:
            story.append(Paragraph("Aucun binôme.", st["note"]))

    story += [
        Spacer(1, 14),
        Paragraph(
            "Confidentialité : votre signature faciale (Face ID) et votre mot de passe ne figurent "
            "jamais dans ce document. Ce rapport est personnel : ne le partagez pas.", st["note"]),
    ]

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc_.leftMargin, 10 * mm, "UniSphere — document personnel et confidentiel")
        canvas.drawRightString(A4[0] - doc_.rightMargin, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ─── Documents de l'espace enseignant ─────────────────────


def _teacher_doc(title, subtitle, landscape_mode=False):
    from reportlab.lib.pagesizes import landscape

    st = _styles()
    buf = BytesIO()
    size = landscape(A4) if landscape_mode else A4
    doc = SimpleDocTemplate(
        buf, pagesize=size, leftMargin=14 * mm, rightMargin=14 * mm,
        topMargin=14 * mm, bottomMargin=16 * mm, title=f"UniSphere — {title}", author="UniSphere",
    )
    logo = Path(settings.BASE_DIR) / "static" / "img" / "logo-unisphere.png"
    head_text = [Paragraph(_txt(title), st["title"]), Paragraph(subtitle, st["sub"])]
    if logo.exists():
        head = Table([[Image(str(logo), width=14 * mm, height=14 * mm), head_text]],
                     colWidths=[18 * mm, doc.width - 18 * mm])
    else:
        head = Table([[head_text]], colWidths=[doc.width])
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, PRIMARY),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc_.leftMargin, 9 * mm, "UniSphere — document interne, données personnelles d’étudiants")
        canvas.drawRightString(size[0] - doc_.rightMargin, 9 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    return st, buf, doc, [head, Spacer(1, 8)], footer


def build_students_pdf(teacher, rows, filters_label):
    now = timezone.now()
    st, buf, doc, story, footer = _teacher_doc(
        "Mes étudiants",
        f"{_txt(teacher.get_full_name() or teacher.username)} · {len(rows)} étudiant(s) · "
        f"filtre : {_txt(filters_label)}<br/>Généré le {_local(now)}",
        landscape_mode=True,
    )
    w = doc.width
    data = []
    for r in rows:
        u, p = r["user"], r["profile"]
        data.append((
            u.get_full_name() or u.username,
            u.username,
            p.get_academic_level_display(),
            ", ".join(r["courses"]) or "—",
            _local(r["last_seen"], "%d/%m/%Y") if r["last_seen"] else "Jamais",
            r["state"][1] + (" · absent" if r["absent"] else ""),
            f"{r['support']['level']} ({r['support']['score']})",
            r["followup"].get_status_display() if r["followup"] else "—",
        ))
    if data:
        story.append(_grid(
            ["Nom", "Identifiant", "Parcours", "Modules", "Dernière activité", "Statut", "Accompagnement", "Suivi"],
            data, st,
            [w * 0.17, w * 0.12, w * 0.15, w * 0.14, w * 0.11, w * 0.1, w * 0.11, w * 0.1],
        ))
    else:
        story.append(Paragraph("Aucun étudiant ne correspond à ce filtre.", st["note"]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def build_attendance_pdf(session, records):
    teacher = session.teacher
    records = list(records)
    st, buf, doc, story, footer = _teacher_doc(
        f"Feuille de présence — {session.title}",
        f"{_txt(session.get_kind_display())}{' · salle ' + _txt(session.room) if session.room else ''} · "
        f"{_local(session.created_at)}{' → ' + _local(session.closed_at, '%H:%M') if session.closed_at else ' (en cours)'}"
        f"<br/>Enseignant : {_txt(teacher.get_full_name() or teacher.username)} · "
        f"<b>{len(records)} présent(s)</b>",
    )
    w = doc.width
    if records:
        story.append(_grid(
            ["#", "Nom", "Identifiant", "Parcours", "Heure", "Méthode"],
            [(
                str(i), r.student.get_full_name() or r.student.username, r.student.username,
                r.student.profile.get_academic_level_display(), _local(r.checked_at, "%H:%M:%S"),
                r.get_method_display(),
            ) for i, r in enumerate(records, 1)],
            st, [w * 0.06, w * 0.28, w * 0.18, w * 0.2, w * 0.12, w * 0.16],
        ))
    else:
        story.append(Paragraph("Aucun étudiant enregistré.", st["note"]))
    story += [
        Spacer(1, 22),
        Table([[Paragraph("Signature de l’enseignant :", st["key"]), ""]],
              colWidths=[w * 0.35, w * 0.65], rowHeights=[22 * mm],
              style=TableStyle([("LINEBELOW", (1, 0), (1, 0), 0.6, MUTED), ("VALIGN", (0, 0), (-1, -1), "TOP")])),
    ]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def build_users_pdf(header, rows, label, admin):
    """Liste d'utilisateurs exportée par l'administration (paysage)."""
    st, buf, doc, story, footer = _teacher_doc(
        "Utilisateurs UniSphere",
        f"{len(rows)} compte(s) · filtre : {_txt(label)} · exporté par "
        f"{_txt(admin.get_full_name() or admin.username)} le {_local(timezone.now())}",
        landscape_mode=True,
    )
    keep = [0, 1, 2, 3, 4, 5, 6, 9, 12]  # colonnes lisibles sur une page A4 paysage
    w = doc.width
    widths = [0.11, 0.11, 0.1, 0.2, 0.08, 0.13, 0.09, 0.07, 0.11]
    if rows:
        story.append(_grid([header[i] for i in keep], [[r[i] for i in keep] for r in rows], st, [w * x for x in widths]))
    else:
        story.append(Paragraph("Aucun utilisateur.", st["note"]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
