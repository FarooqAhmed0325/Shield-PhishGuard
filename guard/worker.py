"""Durable jobs, bounded retries, and conservative SMTP ambiguity handling."""
import json, secrets, smtplib, socket, time, uuid
from datetime import timedelta
from zoneinfo import ZoneInfo
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction, close_old_connections
from django.db.models import Q
from django.utils import timezone
from django.utils.html import strip_tags
from .models import *
from .services import audit, digest, encrypt, domain_allowed, issue_invoice, campaign_digest

class Deferred(Exception): pass

def render_email(body,values):
    import re,html
    return re.sub(r'{{\s*(\w+)\s*}}',lambda m:html.escape(str(values[m.group(1)]),quote=True),body)

@transaction.atomic
def prepare_campaign(job):
    c=Campaign.objects.select_for_update().select_related('organization','template').get(pk=job.payload['campaign'],organization=job.organization)
    if c.status in ('paused','approved'): raise Deferred('Campaign paused.')
    if c.status not in ('scheduled','running') or c.ends_at<=timezone.now(): return
    if not c.organization.subscription.can_send():
        c.resume_state=c.status;c.status='paused';c.save();return
    c.status='running';c.save(update_fields=['status'])
    for p in c.participants.select_related('membership').iterator():
        if Outbox.objects.filter(participant=p).exists(): continue
        nonce=secrets.token_urlsafe(32);p.token_hash=digest(nonce);p.save(update_fields=['token_hash'])
        def link(purpose):
            token=encrypt(json.dumps({'p':str(p.pk),'purpose':purpose,'nonce':nonce,'exp':c.ends_at.timestamp()}))
            return f'{settings.APP_BASE_URL}/s/{token}/'
        values={'first_name':p.display_name,'company_name':c.organization.name,'department':p.department_name,'simulation_link':link('interact'),'report_link':link('report')}
        body=render_email(c.template.body,values)
        msg=Outbox.objects.create(organization=c.organization,participant=p,recipient=p.email,subject=c.template.subject,text=strip_tags(body),html=body,message_id=f'<{p.pk}@phishguard.local>',is_campaign=True)
        Job.objects.get_or_create(key=f'send:{p.pk}',defaults={'organization':c.organization,'kind':'mail','payload':{'outbox':str(msg.pk)},'due_at':max(timezone.now(),c.starts_at)})

def deliver(job):
    with transaction.atomic():
        msg=Outbox.objects.select_for_update().select_related('participant__campaign','organization').get(pk=job.payload['outbox'],organization=job.organization)
        if msg.state in ('accepted','unknown','skipped','failed'): return
        if msg.state=='sending':
            msg.state='unknown';msg.detail='Previous send outcome was not recorded. Manual review required.';msg.save();return
        if msg.is_campaign:
            p=msg.participant;c=Campaign.objects.select_related('organization').get(pk=p.campaign_id)
            if c.status=='paused': raise Deferred('Campaign paused.')
            if c.status not in ('running','scheduled') or c.ends_at<=timezone.now():
                msg.state='skipped';msg.detail='Campaign cancelled, completed or expired.';msg.save();return
            if not c.organization.subscription.can_send():
                raise Deferred('Subscription does not permit sending. Maintenance will pause the campaign.')
            if not c.authorized or c.approved_digest!=campaign_digest(c):
                msg.state='skipped';msg.detail='Approved configuration no longer matches.';msg.save();return
            if timezone.now()<c.starts_at:raise Deferred('Campaign has not started.')
            member=Membership.objects.get(pk=p.membership_id,organization=msg.organization)
            if not member.active or member.pending or not domain_allowed(msg.organization,msg.recipient):
                msg.state='skipped';msg.detail='Recipient inactive, pending or outside verified scope.';msg.save();return
            local=timezone.now().astimezone(ZoneInfo(msg.organization.timezone)).time().replace(tzinfo=None)
            if not c.all_day and not c.window_start<=local<=c.window_end: raise Deferred('Outside the approved sending window.')
        if settings.EMAIL_TRANSPORT=='smtp':
            member_ok=Membership.objects.filter(organization=msg.organization,user__email=msg.recipient,active=True).exists()
            if not member_ok or not domain_allowed(msg.organization,msg.recipient):
                msg.state='skipped';msg.detail='Recipient no longer in approved organization scope.';msg.save();return
        msg.state='sending';msg.attempts+=1;msg.save(update_fields=['state','attempts'])
    # An exception before open() succeeds is known not to have transmitted DATA.
    from django.core.mail import get_connection
    conn=get_connection()
    try: conn.open()
    except (OSError,smtplib.SMTPException) as exc:
        Outbox.objects.filter(pk=msg.pk).update(state='pending',detail='Connection could not be established.')
        raise ConnectionError('SMTP connection unavailable before message submission.') from exc
    try:
        message=EmailMultiAlternatives(msg.subject,msg.text,settings.DEFAULT_FROM_EMAIL,[msg.recipient],connection=conn,headers={'Message-ID':msg.message_id,'X-PhishGuard-Training':'authorized-simulation' if msg.is_campaign else 'notification'})
        if msg.html: message.attach_alternative(msg.html,'text/html')
        if message.send()!=1: raise RuntimeError('SMTP transport did not confirm acceptance.')
    except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError) as exc:
        Outbox.objects.filter(pk=msg.pk).update(state='failed',detail=f'SMTP explicitly refused this message ({type(exc).__name__}).')
    except Exception:
        Outbox.objects.filter(pk=msg.pk).update(state='unknown',detail='Connection interrupted or outcome uncertain. Review before retrying.')
    else:
        Outbox.objects.filter(pk=msg.pk).update(state='accepted',accepted_at=timezone.now(),detail='SMTP accepted; inbox delivery is not confirmed.')
    finally:
        try: conn.close()
        except Exception: pass

@transaction.atomic
def recover_leases():
    for job in Job.objects.select_for_update(skip_locked=True).filter(status='running',lease_until__lt=timezone.now())[:100]:
        if job.kind=='mail':
            msg=Outbox.objects.filter(pk=job.payload.get('outbox'),organization=job.organization).first()
            if msg and msg.state=='sending':
                msg.state='unknown';msg.detail='Worker lease expired during send. Manual review required.';msg.save()
                job.status='done'
            else: job.status='pending'
        else: job.status='pending'
        job.lease_token=None;job.lease_until=None;job.save()

@transaction.atomic
def claim_job():
    job=Job.objects.select_for_update(skip_locked=True).filter(status='pending',due_at__lte=timezone.now()).order_by('due_at','pk').first()
    if not job: return None
    job.status='running';job.attempts+=1;job.lease_token=uuid.uuid4();job.lease_until=timezone.now()+timedelta(minutes=5);job.save()
    return job

def run_one():
    recover_leases();job=claim_job()
    if not job: return False
    state='done';error='';due=timezone.now()
    try:
        if job.kind=='prepare_campaign': prepare_campaign(job)
        elif job.kind=='mail': deliver(job)
        else: raise ValueError('Unknown job type')
    except Deferred as exc:
        state='pending';error=str(exc);due+=timedelta(seconds=60)
        # Waiting on policy is not a failed transport attempt.
        job.attempts=max(0,job.attempts-1)
    except ConnectionError:
        state='failed' if job.attempts>=5 else 'pending';error='SMTP unavailable before send.';due+=timedelta(seconds=min(300,15*2**job.attempts))
        if state=='failed': Outbox.objects.filter(pk=job.payload.get('outbox'),organization=job.organization,state='pending').update(state='failed',detail='Connection failed after five attempts. Review and retry.')
    except Exception as exc:
        state='failed';error=f'{type(exc).__name__}: job requires review'
        audit(job.organization,None,'worker.error',f'{job.pk}: {type(exc).__name__}')
    Job.objects.filter(pk=job.pk,lease_token=job.lease_token,status='running').update(status=state,error=error,due_at=due,lease_token=None,lease_until=None,attempts=job.attempts)
    return True

def maintenance():
    now=timezone.now()
    Heartbeat.objects.update_or_create(name='worker',defaults={'updated_at':now})
    RateBucket.objects.filter(expires_at__lt=now-timedelta(days=1)).delete()
    for org in Organization.objects.select_related('subscription__plan').all().iterator():
        sub=org.subscription
        if not sub.can_send():
            for c in Campaign.objects.filter(organization=org,status__in=['running','scheduled']):
                c.resume_state=c.status;c.status='paused';c.save(update_fields=['resume_state','status'])
        Campaign.objects.filter(organization=org,status__in=['running','scheduled','paused'],ends_at__lte=now).update(status='completed')
        Event.objects.filter(organization=org,created_at__lt=now-timedelta(days=org.retention_days)).delete()
        Participant.objects.filter(organization=org,campaign__ends_at__lte=now).exclude(token_hash='').update(token_hash='')
        Outbox.objects.filter(organization=org,participant__campaign__ends_at__lte=now).exclude(text='[Expired simulation content removed]').update(text='[Expired simulation content removed]',html='')
        local=now.astimezone(ZoneInfo(org.timezone))
        if sub.state in ('active','past_due') and org.status=='active' and local.day>=sub.billing_day:
            issue_invoice(org,None,'monthly',local.strftime('%Y-%m'),local.date()+timedelta(days=sub.grace_days),[{'description':'Monthly hosting and support','amount':str(sub.plan.monthly_price)}])
        if sub.permits_learning():
            for a in Assignment.objects.filter(organization=org,completed_at__isnull=True,membership__active=True,due_at__gt=now).select_related('membership__user','lesson')[:500]:
                days=(now-a.created_at).days
                if days>0 and days%org.reminder_days==0:
                    from .services import queue_notice
                    queue_notice(org,a.membership.user.email,'Security training reminder',f'Please complete {a.lesson.title}. Sign in: {settings.APP_BASE_URL}/o/{org.slug}/learning/{a.pk}/',f'reminder:{a.pk}:{local.date()}')
