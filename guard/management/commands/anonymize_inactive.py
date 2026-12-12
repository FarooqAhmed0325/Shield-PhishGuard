"""Explicit retention operation; preserve aggregate campaign/training evidence."""
import uuid
from datetime import timedelta
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from guard.models import *
from guard.services import audit
class Command(BaseCommand):
    help='Preview eligible inactive memberships. --apply removes their tenant profile identifiers after retention.'
    def add_arguments(self,p):p.add_argument('slug');p.add_argument('--apply',action='store_true');p.add_argument('--reason',default='')
    def handle(self,*args,**opts):
        try:org=Organization.objects.get(slug=opts['slug'])
        except Organization.DoesNotExist:raise CommandError('Company not found.')
        cutoff=timezone.now()-timedelta(days=org.retention_days)
        qs=Membership.objects.filter(organization=org,active=False,deactivated_at__lt=cutoff,anonymized_at__isnull=True)
        self.stdout.write(f'{qs.count()} inactive memberships eligible after {org.retention_days} days.')
        if not opts['apply']:self.stdout.write('Preview only. See docs/SECURITY.md for scope and retained records.');return
        if len(opts['reason'].strip())<15:raise CommandError('An audit reason of at least 15 characters is required.')
        for pk in list(qs.values_list('pk',flat=True)):
            with transaction.atomic():
                member=Membership.objects.select_for_update().get(pk=pk)
                if member.active or member.anonymized_at:continue
                original=member.user;email=original.email
                replacement=User(username='anon_'+uuid.uuid4().hex,email=f'{uuid.uuid4().hex}@removed.invalid',first_name='Former employee',is_active=False)
                replacement.set_unusable_password();replacement.save()
                member.user=replacement;member.custom={};member.department=None;member.anonymized_at=timezone.now();member.save()
                Invitation.objects.filter(membership=member).delete()
                Participant.objects.filter(organization=org,membership=member).update(email='',display_name='Former employee',token_hash='')
                Outbox.objects.filter(organization=org,recipient=email,state__in=['pending','sending']).update(state='skipped')
                Outbox.objects.filter(organization=org,recipient=email).update(recipient='removed@removed.invalid',text='[Removed under retention policy]',html='')
                Report.objects.filter(organization=org,submitted_by=member).update(subject='Former employee report',reason='[Removed]',message='[Removed under retention policy]')
                ReportComment.objects.filter(organization=org,author=original).update(author=replacement,body='[Removed under retention policy]')
                Notification.objects.filter(membership=member).delete()
                if not original.is_superuser and not original.memberships.exists():
                    original.is_active=False;original.first_name='Former employee';original.last_name='';original.email=f'{uuid.uuid4().hex}@removed.invalid';original.username='removed_'+uuid.uuid4().hex;original.mfa_secret='';original.recovery_hashes=[];original.set_unusable_password();original.save()
                audit(org,None,'retention.member_anonymized',f'membership={pk}; {opts["reason"]}')
        self.stdout.write('Eligible profile identifiers removed. Audit/billing records and backup retention are managed separately.')
