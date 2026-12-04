"""Create (or complete) the company, currencies, roles, chart of accounts and tax classes. Idempotent; safe in production.

It creates NO users, NO demo data and does not enable any tax rule (Kuwait VAT stays disabled)."""
from django.core.management.base import BaseCommand

from apps.core.bootstrap import bootstrap


class Command(BaseCommand):
    help = "Create the company master data required before first use (idempotent)"

    def add_arguments(self, parser):
        parser.add_argument("--code", default="DAC")

    def handle(self, *args, **opts):
        company = bootstrap(opts["code"])
        self.stdout.write(f"company {company.code} ready (legal data approved: {company.legal_data_approved})")
