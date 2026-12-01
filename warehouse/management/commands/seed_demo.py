"""python manage.py seed_demo

Safe to run any number of times:
- creates or updates the three demo accounts from the EVAL_* environment variables;
- makes sure the 5x5 layout and the shuttle exist;
- writes sample stock and 7 days of history only into a warehouse with no stock
  activity yet. Existing data is never deleted or duplicated.
"""
import os

from django.core.management.base import BaseCommand

from accounts.demo import ensure_demo_users
from accounts.models import User
from warehouse.seed import ensure_layout, seed_sample_stock


class Command(BaseCommand):
    help = "Create/update demo accounts (EVAL_* env vars) and seed sample warehouse data once."

    def handle(self, *args, **options):
        self.stdout.write("Demo accounts:")
        users = ensure_demo_users(os.environ, log=self.stdout.write)

        ensure_layout()
        stats = seed_sample_stock(actor=users.get(User.Role.TECHNICIAN))
        if stats is None:
            self.stdout.write("Warehouse: existing stock activity found; sample data left unchanged.")
        else:
            self.stdout.write(
                "Warehouse: seeded {pallets_in_stock} pallets in stock "
                "({loads} loads, {unloads} unloads of sample history).".format(**stats)
            )
        self.stdout.write(self.style.SUCCESS("seed_demo complete."))
