"""Tenant-aware application services. Keep transaction boundaries explicit."""
import csv, hashlib, html, io, json, re, secrets, uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import bleach
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.html import strip_tags
from .models import *

def audit(org, actor, action, detail=''):
    return Audit.objects.create(organization=org,actor=actor if getattr(actor,'is_authenticated',False) else None,action=action,detail=str(detail)[:500])

def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def encrypt(value): return Fernet(settings.ENCRYPTION_KEY.encode()).encrypt(value.encode()).decode()
def decrypt(value): return Fernet(settings.ENCRYPTION_KEY.encode()).decrypt(value.encode()).decode()

def throttle(key, limit=10, seconds=300):
    key=digest(key)
    with transaction.atomic():
        row,_=RateBucket.objects.get_or_create(key=key,defaults={'expires_at':timezone.now()+timedelta(seconds=seconds)})
        row=RateBucket.objects.select_for_update().get(pk=key)
        if row.expires_at<=timezone.now(): row.count=0;row.expires_at=timezone.now()+timedelta(seconds=seconds)
        row.count+=1;row.save()
        return row.count<=limit

def visible_content(org,kind=None):
    qs=Content.objects.filter(Q(organization=org)|Q(organization__isnull=True,status='published'))
    return qs.filter(kind=kind) if kind else qs

def validate_custom(org, values):
    cleaned={}
    for f in CustomField.objects.filter(organization=org):
        value=values.get(f.key,'')
        if value in ('',None):
            if f.required: raise ValidationError(f'{f.label} is required.')
            continue
        if f.kind=='boolean':
            if str(value).lower() not in ('true','false','yes','no','1','0'): raise ValidationError(f'{f.label} must be true or false.')
            value=str(value).lower() in ('true','yes','1')
        elif f.kind=='date':
            try: value=datetime.strptime(str(value),'%Y-%m-%d').date().isoformat()
            except ValueError: raise ValidationError(f'{f.label} must use YYYY-MM-DD.')
        elif f.kind=='choice' and value not in f.options: raise ValidationError(f'{f.label} is not an allowed choice.')
        elif len(str(value))>500: raise ValidationError(f'{f.label} is too long.')
        cleaned[f.key]=value
    return cleaned

def domain_allowed(org,email):
    name=email.rsplit('@',1)[-1].lower()
    d=Domain.objects.filter(organization=org,name=name).first()
    return bool(d and (d.verified_at or (settings.APP_ENV=='development' and settings.EMAIL_TRANSPORT=='mailpit' and org.demo and name.endswith('.example'))))

def queue_notice(org,email,subject,text,key):
    if settings.PUBLIC_DEMO_MODE:return None
    with transaction.atomic():
        msg,created=Outbox.objects.get_or_create(message_id=f'<{digest(key)}@phishguard.local>',defaults={'organization':org,'recipient':email,'subject':subject,'text':text})
        if created: Job.objects.create(organization=org,kind='mail',key=key,payload={'outbox':str(msg.pk)})
    return msg

@transaction.atomic
def invite_member(org, actor, email, name, role='employee', department=None, custom=None):
    org=Organization.objects.select_for_update().get(pk=org.pk)
    email=email.strip().lower();validate_email(email)
    if role not in ('employee','manager','admin'): raise ValidationError('Invalid role.')
    if department and department.organization_id!=org.pk: raise ValidationError('Invalid department.')
    if not org.subscription.can_send(): raise ValidationError('An active subscription is required for invitations.')
    if not domain_allowed(org,email): raise ValidationError('Add and verify the employee email domain in Settings first.')
    user=User.objects.filter(email=email).first()
    if user and Membership.objects.filter(organization=org,user=user).exists(): raise ValidationError('This employee already belongs to this workspace. Edit their record instead.')
    if Membership.objects.filter(organization=org,active=True).count()>=org.subscription.plan.seats: raise ValidationError('The plan seat limit has been reached.')
    if not user:
        user=User(username='u_'+uuid.uuid4().hex,email=email,first_name=name[:150]);user.set_unusable_password();user.save()
    membership=Membership.objects.create(organization=org,user=user,role=role,department=department,pending=True,custom=validate_custom(org,custom or {}))
    token=secrets.token_urlsafe(32)
    Invitation.objects.create(organization=org,membership=membership,token_hash=digest(token),expires_at=timezone.now()+timedelta(days=3))
    link=f'{settings.APP_BASE_URL}/invite/{token}/'
    queue_notice(org,email,f'Join {org.name} on PhishGuard',f'You have been invited to {org.name}. Accept within 3 days: {link}\nIf this was unexpected, ignore this email.',f'invite:{membership.pk}:{digest(token)}')
    audit(org,actor,'employee.invited',email)
    return membership

def sanitize_content(value):
    if len(value)>40000: raise ValidationError('Content must be below 40,000 characters.')
    cleaned=bleach.clean(value,tags=['p','br','strong','em','ul','ol','li','h2','h3','blockquote','a'],attributes={'a':['href']},protocols=['https','http'],strip=True)
    # Only the application's purpose-limited placeholders can create email links.
    return cleaned

def validate_template(body):
    for token in re.findall(r'{{\s*(.*?)\s*}}',body):
        if token not in ('first_name','company_name','department','simulation_link','report_link'): raise ValidationError(f'Unsupported placeholder: {token}')
    if '{%' in body or '{#' in body: raise ValidationError('Template code is not supported.')
    for url in re.findall(r'href\s*=\s*[\"\']([^\"\']+)',body,flags=re.I):
        if url.strip() not in ('{{ simulation_link }}','{{ report_link }}'): raise ValidationError('Email links must use {{ simulation_link }} or {{ report_link }}.')
    if '{{ simulation_link }}' not in body: raise ValidationError('Add {{ simulation_link }} to the email.')
    if re.search(r'<\s*(script|form|iframe|img)|\bon\w+\s*=',body,re.I): raise ValidationError('Active HTML, forms, trackers and images are not allowed.')
    return sanitize_content(body)

def validate_questions(questions):
    if not isinstance(questions,list) or not 5<=len(questions)<=30: raise ValidationError('Provide 5 to 30 quiz questions.')
    for q in questions:
        if not isinstance(q,dict) or set(q)!={'question','options','correct','explanation'}: raise ValidationError('Each question needs question, options, correct, explanation.')
        if not isinstance(q['options'],list) or not 2<=len(q['options'])<=6: raise ValidationError('Each question requires 2 to 6 options.')
        if type(q['correct']) is not int or not 0<=q['correct']<len(q['options']): raise ValidationError('Correct answer must be a zero-based option index.')
        if any(not isinstance(v,str) or not v.strip() or len(v)>1500 for v in [q['question'],q['explanation'],*q['options']]): raise ValidationError('Question text, options and explanation must be nonempty strings up to 1500 characters.')
    return questions

def campaign_digest(c):
    data=[str(c.template_id),str(c.lesson_id),c.name,c.objective,c.authorization_note,c.authorized,c.starts_at.isoformat(),c.ends_at.isoformat(),str(c.window_start),str(c.window_end),c.all_day,settings.DEFAULT_FROM_EMAIL,list(c.participants.order_by('id').values_list('membership_id','email','display_name','department_name'))]
    return digest(json.dumps(data,default=str))

@transaction.atomic
def campaign_action(c, actor, action):
    c=Campaign.objects.select_for_update().select_related('organization','template','lesson').get(pk=c.pk)
    org=Organization.objects.select_for_update().get(pk=c.organization_id)
    role=Membership.objects.filter(organization=org,user=actor,active=True,pending=False).values_list('role',flat=True).first()
    if role not in ('admin','manager'): raise PermissionDenied
    if action=='submit' and c.status=='draft':
        if not c.authorized or not c.participants.exists(): raise ValidationError('Record authorization and select participants first.')
        if org.approval_required:c.status='awaiting_approval'
        else:c.status='approved';c.approved_by=actor;c.approved_at=timezone.now();c.approved_digest=campaign_digest(c)
    elif action=='approve' and c.status=='awaiting_approval':
        if role!='admin': raise PermissionDenied('A company administrator must approve this campaign.')
        if c.ends_at<=timezone.now(): raise ValidationError('The campaign end time has passed.')
        c.approved_by=actor;c.approved_at=timezone.now();c.approved_digest=campaign_digest(c);c.status='approved'
    elif action=='schedule' and c.status=='approved':
        if not org.subscription.can_send(): raise ValidationError('Subscription does not allow sending.')
        if c.approved_digest!=campaign_digest(c): raise ValidationError('Campaign configuration changed. Return to draft and approve again.')
        if c.ends_at<=timezone.now(): raise ValidationError('Campaign has expired.')
        month=timezone.now().astimezone(ZoneInfo(org.timezone)).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
        if Campaign.objects.filter(organization=org,scheduled_at__gte=month).exclude(pk=c.pk).count()>=org.subscription.plan.campaigns_per_month: raise ValidationError('Monthly campaign limit reached.')
        # Reserve the send allowance before creating work; retries do not consume another slot.
        reserved=Participant.objects.filter(organization=org,campaign__scheduled_at__gte=month).exclude(campaign=c).count()
        if reserved+c.participants.count()>org.subscription.plan.sends_per_month: raise ValidationError('Monthly send reservation limit reached.')
        c.status='scheduled';c.scheduled_at=timezone.now()
        Job.objects.get_or_create(key=f'campaign:{c.pk}',defaults={'organization':org,'kind':'prepare_campaign','payload':{'campaign':str(c.pk)},'due_at':c.starts_at})
    elif action=='pause' and c.status in ('scheduled','running'):
        c.resume_state=c.status;c.status='paused'
    elif action=='resume' and c.status=='paused':
        if not org.subscription.can_send(): raise ValidationError('Restore subscription before resuming.')
        if c.ends_at<=timezone.now(): raise ValidationError('Campaign has expired.')
        c.status=c.resume_state
    elif action=='cancel' and c.status not in ('cancelled','completed'):
        c.status='cancelled';c.participants.update(token_hash='')
    elif action=='draft' and c.status in ('awaiting_approval','approved'):
        c.status='draft';c.approved_by=None;c.approved_at=None;c.approved_digest=''
    else: raise ValidationError('This action is not available in the current campaign state.')
    c.save();audit(org,actor,'campaign.'+action,c.name)
    return c

@transaction.atomic
def assign_training(org, member, lesson, campaign=None):
    if (campaign and campaign.organization_id!=org.pk) or member.organization_id!=org.pk or lesson.kind!='lesson' or lesson.status!='published' or lesson.organization_id not in (None,org.pk): raise ValidationError('Invalid learning assignment.')
    key=f'{org.pk}:{member.pk}:{lesson.pk}:{campaign.pk if campaign else "manual"}'
    item,created=Assignment.objects.get_or_create(idempotency_key=key,defaults={'organization':org,'membership':member,'lesson':lesson,'campaign':campaign,'department_name':member.department.name if member.department else '', 'pass_score':org.pass_score,'max_attempts':org.quiz_attempts,'due_at':timezone.now()+timedelta(days=org.training_days)})
    if created:
        Notification.objects.create(organization=org,membership=member,text=f'New learning assignment: {lesson.title}')
        queue_notice(org,member.user.email,'Your security-awareness lesson',f'Your assignment is ready. Sign in at {settings.APP_BASE_URL}/o/{org.slug}/learning/{item.pk}/',f'assignment:{item.pk}')
    return item

@transaction.atomic
def grade_assignment(item, member, answers):
    item=Assignment.objects.select_for_update().select_related('lesson').get(pk=item.pk,organization=member.organization,membership=member)
    if not item.read_at: raise ValidationError('Mark the lesson as read before taking the quiz.')
    if item.completed_at: raise ValidationError('This assignment is already completed.')
    if item.attempts.count()>=item.max_attempts: raise ValidationError('Attempt limit reached. Ask your administrator for a new assignment.')
    questions=item.lesson.questions
    if not questions: raise ValidationError('This lesson has no published quiz.')
    clean={}
    for i,q in enumerate(questions):
        try: value=int(answers.get(str(i),''))
        except (ValueError,TypeError): raise ValidationError('Answer every question.')
        if not 0<=value<len(q['options']): raise ValidationError('Invalid answer option.')
        clean[str(i)]=value
    score=round(sum(clean[str(i)]==q['correct'] for i,q in enumerate(questions))*100/len(questions))
    attempt=Attempt.objects.create(organization=item.organization,assignment=item,answers=clean,score=score,passed=score>=item.pass_score)
    if attempt.passed:
        item.completed_at=timezone.now();item.save(update_fields=['completed_at'])
    audit(item.organization,member.user,'training.quiz',f'{item.pk}: {score}%')
    return attempt

def csv_safe(value):
    value='' if value is None else str(value)
    return "'"+value if value.startswith(('=','+','-','@','\t','\r','\n')) or value.lstrip().startswith(('=','+','-','@')) else value

def report_rows(org,filters):
    qs=Campaign.objects.filter(organization=org)
    if filters.get('campaign'): qs=qs.filter(pk=filters['campaign'])
    if filters.get('from'): qs=qs.filter(created_at__date__gte=filters['from'])
    if filters.get('to'): qs=qs.filter(created_at__date__lte=filters['to'])
    rows=[]
    for c in qs.order_by('-created_at')[:500]:
        pp=c.participants.all()
        if filters.get('department'): pp=pp.filter(department_name=filters['department'])
        accepted=pp.filter(outbox__state='accepted');n=accepted.count()
        rows.append({'id':str(c.pk),'name':c.name,'status':c.status,'difficulty':c.template.difficulty,'eligible':pp.count(),'accepted':n,'unknown':pp.filter(outbox__state='unknown').count(),'failed':pp.filter(outbox__state='failed').count(),'fetches':accepted.filter(fetched_at__isnull=False).count(),'interactions':accepted.filter(interacted_at__isnull=False).count(),'reported':accepted.filter(reported_at__isnull=False).count(),'fetch_rate':rate(accepted.filter(fetched_at__isnull=False).count(),n),'interaction_rate':rate(accepted.filter(interacted_at__isnull=False).count(),n),'report_rate':rate(accepted.filter(reported_at__isnull=False).count(),n)})
    return rows

def rate(n,d): return f'{n/d*100:.1f}%' if d else 'N/A'

@transaction.atomic
def issue_invoice(org,actor,kind,period,due,lines,tax_note='Tax information not configured. Not a tax invoice.'):
    org=Organization.objects.select_for_update().get(pk=org.pk)
    total=sum((Decimal(str(x['amount'])) for x in lines),Decimal('0'))
    if total<=0 or any(Decimal(str(x['amount']))<=0 for x in lines): raise ValidationError('Invoice amounts must be positive.')
    number=f'PG-{timezone.now():%Y%m}-{uuid.uuid4().hex[:10].upper()}'
    invoice,created=Invoice.objects.get_or_create(organization=org,kind=kind,period=period,defaults={'number':number,'due_date':due,'lines':lines,'total':total,'tax_note':tax_note})
    if created: audit(org,actor,'invoice.issued',number)
    return invoice

@transaction.atomic
def record_payment(invoice,actor,amount,reference,note,reversal=None):
    invoice=Invoice.objects.select_for_update().get(pk=invoice.pk)
    if reversal:
        reversal=Payment.objects.select_for_update().get(pk=reversal.pk,invoice=invoice,organization=invoice.organization)
        if reversal.amount<=0 or Payment.objects.filter(reversal_of=reversal).exists(): raise ValidationError('This payment cannot be reversed.')
        amount=-reversal.amount
    elif amount<=0 or amount>invoice.balance: raise ValidationError('Payment must be positive and cannot exceed the unpaid balance.')
    if not note.strip(): raise ValidationError('Record a reconciliation or reversal reason.')
    p=Payment.objects.create(organization=invoice.organization,invoice=invoice,created_by=actor,amount=amount,reference=reference,note=note,reversal_of=reversal)
    audit(invoice.organization,actor,'payment.reversed' if reversal else 'payment.recorded',f'{invoice.number}: {amount}')
    return p
