from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction

class Command(BaseCommand):
    help='Bootstrap fictional public-demo content, organizations, and the configured demo manager.'

    @transaction.atomic
    def handle(self,*args,**options):
        if not settings.PUBLIC_DEMO_MODE:
            raise CommandError('bootstrap_public_demo requires PUBLIC_DEMO_MODE=true.')
        if settings.EXTERNAL_EMAIL_ENABLED or settings.EMAIL_TRANSPORT!='disabled':
            raise CommandError('External email must remain disabled in public demo mode.')
        call_command('seed_public_demo',verbosity=options.get('verbosity',1))
        self.stdout.write(self.style.SUCCESS('Public demo bootstrap completed without creating campaign jobs or email records.'))