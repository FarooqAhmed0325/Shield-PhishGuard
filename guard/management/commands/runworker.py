import time
from django.core.management.base import BaseCommand,CommandError
from django.db import close_old_connections
from django.conf import settings
from guard.worker import run_one,maintenance
class Command(BaseCommand):
    help='Run durable MySQL jobs. --once processes one bounded batch and exits.'
    def add_arguments(self,parser): parser.add_argument('--once',action='store_true')
    def handle(self,*args,**options):
        if settings.PUBLIC_DEMO_MODE:
            raise CommandError('The background worker is disabled in public demo mode.')
        last=0
        try:
            while True:
                close_old_connections()
                if time.monotonic()-last>30:
                    maintenance();last=time.monotonic()
                count=0
                while count<settings.WORKER_BATCH_SIZE and run_one():
                    count+=1
                    time.sleep(settings.SEND_INTERVAL_SECONDS)
                if options['once']:
                    self.stdout.write(f'Processed {count} jobs.');return
                time.sleep(2)
        except KeyboardInterrupt: self.stdout.write('Worker stopped.')
