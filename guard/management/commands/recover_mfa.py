import secrets
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from guard.models import User
from guard.services import audit
class Command(BaseCommand):
    help='Audited operator recovery after independently verifying account ownership; invalidates all sessions.'
    def add_arguments(self,p):p.add_argument('email');p.add_argument('--reason',required=True)
    def handle(self,*args,**opts):
        if len(opts['reason'].strip())<15:raise CommandError('Document the independently verified recovery reason (15+ characters).')
        try:user=User.objects.get(email=opts['email'].strip().lower())
        except User.DoesNotExist:raise CommandError('Account not found.')
        if input(f'Type the exact account email to recover {user.email}: ').strip().lower()!=user.email:raise CommandError('Not confirmed.')
        with transaction.atomic():
            user=User.objects.select_for_update().get(pk=user.pk)
            user.mfa_secret='';user.mfa_last_step=-1;user.recovery_hashes=[]
            # Changing to an unknown random password invalidates existing sessions/reset tokens.
            user.set_password(secrets.token_urlsafe(48));user.save()
            audit(None,None,'operator.mfa_recovered',f'user_id={user.pk}; {opts["reason"]}')
        self.stdout.write('MFA reset and sessions invalidated. The verified account owner must use password recovery and enroll MFA again.')
