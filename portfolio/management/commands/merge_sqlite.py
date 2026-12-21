"""
Fusionne une ou plusieurs bases SQLite dans la base courante (ex. MySQL).

  python manage.py merge_sqlite --vps db_vps.sqlite3 --local db.sqlite3

--vps   : import complet (contenu, utilisateurs, liens courts...). Les ID sont conservés.
--local : seuls les modèles "append" (messages de contact, visites par défaut) sont
          ajoutés, avec de NOUVEAUX ID pour éviter toute collision avec ceux du VPS.

La base cible doit avoir été migrée (`python manage.py migrate`) et être vide.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

DEFAULT_APPEND_MODELS = 'portfolio.contactmessage,portfolio.visitorlog'

# Tables recréées par `migrate` (ou sans intérêt) : on ne les importe pas.
EXCLUDED = ['contenttypes', 'auth.permission', 'sessions']


class Command(BaseCommand):
    help = "Fusionne des bases SQLite (VPS + locale) dans la base configurée (MySQL)."

    def add_arguments(self, parser):
        parser.add_argument('--vps', help="Chemin du db.sqlite3 du VPS (import complet, ID conservés).")
        parser.add_argument('--local', help="Chemin du db.sqlite3 local (ajout des modèles 'append' uniquement).")
        parser.add_argument('--append-models', default=DEFAULT_APPEND_MODELS,
                            help=f"Modèles ajoutés depuis --local (défaut : {DEFAULT_APPEND_MODELS}).")
        parser.add_argument('--force', action='store_true',
                            help="Ne pas vérifier que la base cible est vide.")

    # ------------------------------------------------------------------ utils
    def _dump(self, sqlite_path, args):
        """Lance `dumpdata` sur un fichier SQLite (sous-processus) et renvoie les objets JSON."""
        path = Path(sqlite_path).resolve()
        if not path.exists():
            raise CommandError(f"Fichier introuvable : {path}")
        env = {**os.environ, 'DB_ENGINE': 'sqlite', 'SQLITE_PATH': str(path)}
        cmd = [sys.executable, str(Path(settings.BASE_DIR) / 'manage.py'), 'dumpdata',
               '--natural-foreign', *args]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            raise CommandError(f"dumpdata a échoué sur {path} :\n{result.stderr}")
        return json.loads(result.stdout or '[]')

    def _sanitize(self, objects):
        """Corrige les valeurs acceptées par SQLite mais refusées par Django/MySQL :
        IP invalides -> NULL, textes plus longs que max_length -> tronqués."""
        from django.core.exceptions import ValidationError
        from django.db import models as djm

        fixes = {}
        cache = {}
        for obj in objects:
            label = obj['model']
            if label not in cache:
                model = apps.get_model(label)
                cache[label] = {f.name: f for f in model._meta.concrete_fields}
            fields = cache[label]
            for name, value in obj['fields'].items():
                field = fields.get(name)
                if field is None or not isinstance(value, str):
                    continue
                if isinstance(field, djm.GenericIPAddressField):
                    try:
                        field.run_validators(value)
                    except ValidationError:
                        obj['fields'][name] = None if field.null else ''
                        key = f"{label}.{name} (IP invalide -> vide)"
                        fixes[key] = fixes.get(key, 0) + 1
                elif isinstance(field, djm.CharField) and field.max_length and len(value) > field.max_length:
                    obj['fields'][name] = value[:field.max_length]
                    key = f"{label}.{name} (tronqué à {field.max_length} car.)"
                    fixes[key] = fixes.get(key, 0) + 1
        for key, n in sorted(fixes.items()):
            self.stdout.write(self.style.WARNING(f"  Corrigé : {key} x{n}"))
        return objects

    def _load(self, objects, label):
        objects = self._sanitize(objects)
        if not objects:
            self.stdout.write(f"  {label} : rien à importer.")
            return
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
            json.dump(objects, fh, ensure_ascii=False)
            fixture = fh.name
        try:
            call_command('loaddata', fixture, verbosity=0)
        finally:
            os.unlink(fixture)
        counts = {}
        for obj in objects:
            counts[obj['model']] = counts.get(obj['model'], 0) + 1
        self.stdout.write(f"  {label} : {len(objects)} objets importés")
        for model, n in sorted(counts.items()):
            self.stdout.write(f"    - {model}: {n}")

    def _check_target_empty(self):
        non_empty = []
        for model in [*apps.get_app_config('portfolio').get_models(),
                      *apps.get_app_config('shortener').get_models(),
                      apps.get_model('auth', 'User')]:
            n = model.objects.count()
            if n:
                non_empty.append(f"{model._meta.label_lower} ({n})")
        if non_empty:
            raise CommandError(
                "La base cible contient déjà des données : " + ', '.join(non_empty)
                + "\nUtilise une base vide (ou --force si tu sais ce que tu fais).")

    # ---------------------------------------------------------------- handle
    def handle(self, *args, **opts):
        if not opts['vps'] and not opts['local']:
            raise CommandError("Indique au moins --vps et/ou --local.")

        self.stdout.write(f"Base cible : {connection.vendor} / {connection.settings_dict['NAME']}")
        if not opts['force']:
            self._check_target_empty()

        append_models = [m.strip().lower() for m in opts['append_models'].split(',') if m.strip()]

        with transaction.atomic():
            if opts['vps']:
                excludes = [x for e in EXCLUDED for x in ('-e', e)]
                self._load(self._dump(opts['vps'], excludes), f"VPS ({opts['vps']})")

            if opts['local']:
                objects = self._dump(opts['local'], append_models)
                for obj in objects:
                    obj.pop('pk', None)  # nouvel ID attribué par la base cible
                self._load(objects, f"Local ({opts['local']})")

        self.stdout.write(self.style.SUCCESS("Fusion terminée."))
