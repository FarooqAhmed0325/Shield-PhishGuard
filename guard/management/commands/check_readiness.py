import socket
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from guard.models import Heartbeat
class Command(BaseCommand):
    help='Check configuration, MySQL, migrations, SMTP reachability and worker heartbeat.'
    def handle(self,*args,**options):
        failures=[]
        try:
            with connection.cursor() as c:c.execute('SELECT VERSION()');version=c.fetchone()[0]
            self.stdout.write('Database reachable: MySQL '+version)
            if MigrationExecutor(connection).migration_plan(MigrationExecutor(connection).loader.graph.leaf_nodes()):failures.append('Pending migrations. Run python manage.py migrate.')
        except Exception as e:raise CommandError('Database unavailable. Check service, host, credentials and privileges. '+type(e).__name__)
        self.stdout.write(f'Application URL: {settings.APP_BASE_URL}; mail mode: {settings.EMAIL_TRANSPORT}')
        try:
            with socket.create_connection((settings.EMAIL_HOST,settings.EMAIL_PORT),timeout=3):pass
            self.stdout.write('SMTP port reachable. No email was sent.')
        except OSError:failures.append('Mail service unavailable. Start Mailpit or check approved SMTP settings.')
        beat=Heartbeat.objects.filter(name='worker').first()
        if not beat or (timezone.now()-beat.updated_at).total_seconds()>120:failures.append('Worker heartbeat missing or stale. Start python manage.py runworker.')
        else:self.stdout.write('Worker heartbeat is recent.')
        if failures:raise CommandError('\n'.join(failures))
        self.stdout.write(self.style.SUCCESS('All readiness checks passed.'))
