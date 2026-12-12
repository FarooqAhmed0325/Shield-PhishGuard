import getpass,uuid
from django.core.management.base import BaseCommand,CommandError
from django.core.validators import validate_email
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from guard.models import User
class Command(BaseCommand):
    help='Interactively create the initial DPO platform owner without a default password.'
    def handle(self,*args,**options):
        email=input('Platform owner email: ').strip().lower()
        try:validate_email(email)
        except ValidationError as e:raise CommandError('; '.join(e.messages))
        if User.objects.filter(email=email).exists():raise CommandError('An account with this email already exists. No changes made.')
        name=input('Full name: ').strip();password=getpass.getpass('Password (at least 12 characters): ')
        if password!=getpass.getpass('Confirm password: '):raise CommandError('Passwords do not match.')
        user=User(username='owner_'+uuid.uuid4().hex,email=email,first_name=name,is_staff=True,is_superuser=True)
        try:validate_password(password,user)
        except ValidationError as e:raise CommandError('; '.join(e.messages))
        user.set_password(password);user.save();self.stdout.write(self.style.SUCCESS('Platform owner created. Sign in at http://localhost:8000/login/ for local testing.'))
