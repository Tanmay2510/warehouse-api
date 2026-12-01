"""python manage.py reset_demo --database-path <sqlite file> --yes

DESTRUCTIVE and kept separate from seed_demo. It deletes all pallets and movements (user
accounts are kept), then runs seed_demo again. It refuses to run unless:
  - the database is SQLite (it never touches the hosted Postgres database);
  - --database-path names the same file as the configured database (SQLITE_PATH),
    so the target is chosen explicitly;
  - --yes is given.
"""
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from warehouse.models import Pallet, StockMovement


class Command(BaseCommand):
    help = "DESTRUCTIVE: wipe warehouse stock/history in an explicitly named SQLite DB and reseed."

    def add_arguments(self, parser):
        parser.add_argument("--database-path", required=True,
                            help="Path of the SQLite file to reset; must match SQLITE_PATH.")
        parser.add_argument("--yes", action="store_true", help="Confirm the deletion.")

    def handle(self, *args, database_path, yes, **options):
        if connection.vendor != "sqlite":
            raise CommandError("reset_demo only runs against a local SQLite evaluation database.")
        configured = Path(connection.settings_dict["NAME"]).resolve()
        if Path(database_path).resolve() != configured:
            raise CommandError(
                f"--database-path does not match the configured database ({configured}); nothing deleted."
            )
        if not yes:
            raise CommandError("This deletes all pallets and movements. Re-run with --yes to confirm.")

        with transaction.atomic():
            movements, _ = StockMovement.objects.all().delete()
            pallets, _ = Pallet.objects.all().delete()
        self.stdout.write(f"Deleted {pallets} pallet rows and {movements} movements from {configured}.")
        call_command("seed_demo", stdout=self.stdout)
