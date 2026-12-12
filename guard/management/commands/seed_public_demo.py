import uuid
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from guard.models import Department,Membership,Organization,User

class Command(BaseCommand):
    help='Install fictional public-demo fixtures and the environment-configured read-only manager.'

    @transaction.atomic
    def handle(self,*args,**options):
        if not settings.PUBLIC_DEMO_MODE:
            raise CommandError('seed_public_demo requires PUBLIC_DEMO_MODE=true.')
        email=settings.DEMO_LOGIN_EMAIL.strip().lower()
        password=settings.DEMO_LOGIN_PASSWORD
        if not email or not password:
            raise CommandError('Set DEMO_LOGIN_EMAIL and DEMO_LOGIN_PASSWORD before seeding the public demo.')
        try:
            validate_email(email)
            validate_password(password,User(email=email))
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from exc

        call_command('seed_content',verbosity=options.get('verbosity',1))
        call_command('seed_demo',verbosity=options.get('verbosity',1))
        organization=Organization.objects.get(slug='demo-bank',demo=True)
        department,_=Department.objects.get_or_create(organization=organization,name='Administration')
        user=User.objects.filter(email=email).first()
        membership=None
        if user:
            membership=user.memberships.filter(organization=organization).first()
            if user.is_superuser or user.is_staff or not membership:
                raise CommandError('The configured demo email is already used by an unrelated or privileged account.')
            if not user.is_active or membership.role!='manager' or not membership.active or membership.pending:
                raise CommandError('The configured demo manager account is inactive or has unexpected permissions.')
        else:
            user=User(username='public_demo_'+uuid.uuid4().hex,email=email,first_name='Demo Manager')
            user.set_password(password)
            user.save()
            Membership.objects.create(organization=organization,user=user,department=department,role='manager')
        self.stdout.write(self.style.SUCCESS('Public demo fixtures and manager login are ready.'))