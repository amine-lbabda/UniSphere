"""Vérifie que les comptes (gestion des utilisateurs) et les cours sont alignés."""

from django.core.management.base import BaseCommand

from courses.sync import sync_report


class Command(BaseCommand):
    help = "Vérifie la synchronisation comptes ↔ cours (classes, inscriptions, affectations). --fix répare."

    def add_arguments(self, parser):
        parser.add_argument("--fix", action="store_true", help="Répare ce qui peut l'être automatiquement.")

    def handle(self, *args, fix=False, **options):
        report = sync_report(fix=fix)
        problems = 0
        for entry in report:
            n = len(entry["items"])
            problems += n
            style = self.style.SUCCESS if not n else self.style.WARNING
            self.stdout.write(style(f"{'✓' if not n else '!'} {entry['label']} : {n}"))
            for item in entry["items"][:15]:
                self.stdout.write(f"    · {item}")
            if n > 15:
                self.stdout.write(f"    … et {n - 15} autre(s)")
        if fix and problems:
            self.stdout.write(self.style.SUCCESS("Réparations appliquées. Relancez sans --fix pour vérifier."))
        elif not problems:
            self.stdout.write(self.style.SUCCESS("Tout est synchronisé."))
