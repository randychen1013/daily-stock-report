"""Create a regular member without command-line or output password exposure."""

from getpass import getpass
from django.contrib.auth.forms import UserCreationForm
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a regular member; passwords are prompted privately and validated."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        password1 = getpass("Password: ")
        password2 = getpass("Password again: ")
        form = UserCreationForm({"username": options["username"], "password1": password1, "password2": password2})
        if not form.is_valid():
            raise CommandError("Member was not created. " + " ".join(message for errors in form.errors.values() for message in errors))
        form.save()
        self.stdout.write("Member created.")
