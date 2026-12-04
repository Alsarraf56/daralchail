"""Create the FIRST owner account of a company. Refuses if the company already has an active owner: further owners and all
other staff are invited from the admin panel by an existing owner (audited, maker/checker on roles).

The password is never taken from the command line (it would land in shell history and process lists): it is read
interactively, or from standard input with --password-stdin for automated provisioning from a secret manager.
The owner must enrol TOTP MFA at first sign-in."""
import getpass
import sys

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import Company
from apps.core.services import audit
from apps.iam.models import Role, User, UserRole


class Command(BaseCommand):
    help = "Create the first owner account (interactive password)"

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", default="")
        parser.add_argument("--company", default="DAC")
        parser.add_argument("--password-stdin", action="store_true", help="read the password from standard input")

    def handle(self, *args, **opts):
        company = Company.objects.filter(code=opts["company"]).first()
        if company is None:
            raise CommandError("company not found: run `python manage.py bootstrap_company` first")
        if UserRole.objects.filter(company=company, role__code="owner", active=True, user__is_active=True).exists():
            raise CommandError("this company already has an owner; invite further users from the admin panel")
        if User.objects.filter(username=opts["username"]).exists():
            raise CommandError("username already exists")
        if opts["password_stdin"]:
            password = sys.stdin.readline().rstrip("\n")
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Password (again): "):
                raise CommandError("passwords do not match")
        user = User(username=opts["username"], email=opts["email"], company=company, is_staff=True)
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError("; ".join(exc.messages)) from None
        with transaction.atomic():
            user.set_password(password)
            user.save()
            UserRole.objects.create(user=user, role=Role.objects.get(code="owner"), company=company)
            audit("iam.owner.bootstrap", "User", user.pk, company=company, after={"username": user.username},
                  reason="first owner created from the command line")
        self.stdout.write(f"owner '{user.username}' created; sign in at /admin-panel/ and enrol MFA")
