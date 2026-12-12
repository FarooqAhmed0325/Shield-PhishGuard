import uuid
from decimal import Decimal
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone

class User(AbstractUser):
    email=models.EmailField(unique=True)
    mfa_secret=models.TextField(blank=True)
    mfa_last_step=models.BigIntegerField(default=-1)
    recovery_hashes=models.JSONField(default=list)
    def save(self,*args,**kwargs):
        self.email=self.email.strip().lower()
        super().save(*args,**kwargs)

class Record(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    created_at=models.DateTimeField(default=timezone.now,db_index=True)
    class Meta: abstract=True

class Plan(Record):
    name=models.CharField(max_length=80,unique=True)
    seats=models.PositiveIntegerField(default=100,validators=[MinValueValidator(1)])
    campaigns_per_month=models.PositiveIntegerField(default=10)
    sends_per_month=models.PositiveIntegerField(default=1000)
    monthly_price=models.DecimalField(max_digits=12,decimal_places=2,default=Decimal('7499'),validators=[MinValueValidator(0)])
    def __str__(self): return self.name

class Organization(Record):
    name=models.CharField(max_length=150)
    slug=models.SlugField(unique=True)
    industry=models.CharField(max_length=60,default='Corporate')
    contact=models.EmailField(blank=True)
    timezone=models.CharField(max_length=80,default='Asia/Karachi')
    status=models.CharField(max_length=15,choices=[('active','Active'),('suspended','Suspended'),('archived','Archived')],default='active')
    logo=models.ImageField(upload_to='logos/',blank=True)
    accent=models.CharField(max_length=7,default='#087F5B')
    approval_required=models.BooleanField(default=True)
    training_days=models.PositiveIntegerField(default=7,validators=[MinValueValidator(1),MaxValueValidator(365)])
    reminder_days=models.PositiveIntegerField(default=2,validators=[MinValueValidator(1),MaxValueValidator(90)])
    pass_score=models.PositiveIntegerField(default=80,validators=[MinValueValidator(1),MaxValueValidator(100)])
    quiz_attempts=models.PositiveIntegerField(default=3,validators=[MinValueValidator(1),MaxValueValidator(20)])
    retention_days=models.PositiveIntegerField(default=90,validators=[MinValueValidator(7),MaxValueValidator(730)])
    demo=models.BooleanField(default=False)
    def __str__(self): return self.name

class Subscription(Record):
    organization=models.OneToOneField(Organization,on_delete=models.CASCADE,related_name='subscription')
    plan=models.ForeignKey(Plan,on_delete=models.PROTECT)
    state=models.CharField(max_length=15,choices=[(x,x.replace('_',' ').title()) for x in ['trial','active','past_due','suspended','cancelled']],default='trial')
    valid_until=models.DateTimeField()
    grace_days=models.PositiveIntegerField(default=7)
    billing_day=models.PositiveIntegerField(default=1,validators=[MinValueValidator(1),MaxValueValidator(28)])
    last_state=models.CharField(max_length=15,blank=True)
    def can_send(self):
        return self.organization.status=='active' and self.state in ('active','trial') and self.valid_until>timezone.now()
    def permits_learning(self):
        from datetime import timedelta
        return self.organization.status=='active' and self.state not in ('suspended','cancelled') and timezone.now() < self.valid_until+timedelta(days=self.grace_days)

class TenantRecord(Record):
    organization=models.ForeignKey(Organization,on_delete=models.CASCADE)
    class Meta: abstract=True

class Department(TenantRecord):
    name=models.CharField(max_length=80)
    class Meta: constraints=[models.UniqueConstraint(fields=['organization','name'],name='department_org_name')]
    def __str__(self): return self.name

class Membership(TenantRecord):
    user=models.ForeignKey(User,on_delete=models.PROTECT,related_name='memberships')
    department=models.ForeignKey(Department,on_delete=models.SET_NULL,null=True,blank=True)
    role=models.CharField(max_length=15,choices=[('admin','Company administrator'),('manager','Security manager'),('employee','Employee')],default='employee')
    active=models.BooleanField(default=True)
    pending=models.BooleanField(default=False)
    deactivated_at=models.DateTimeField(null=True,blank=True)
    anonymized_at=models.DateTimeField(null=True,blank=True)
    custom=models.JSONField(default=dict)
    class Meta: constraints=[models.UniqueConstraint(fields=['organization','user'],name='membership_org_user')]
    def __str__(self): return f'{self.user.get_full_name() or self.user.email}'

class CustomField(TenantRecord):
    key=models.SlugField(max_length=40)
    label=models.CharField(max_length=80)
    kind=models.CharField(max_length=10,choices=[('text','Text'),('choice','Choice'),('date','Date'),('boolean','Boolean')])
    required=models.BooleanField(default=False)
    options=models.JSONField(default=list,blank=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['organization','key'],name='custom_org_key')]
    def __str__(self): return self.label

class Domain(TenantRecord):
    name=models.CharField(max_length=253)
    challenge=models.CharField(max_length=100)
    expires_at=models.DateTimeField()
    verified_at=models.DateTimeField(null=True,blank=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['organization','name'],name='domain_org_name')]

class Invitation(TenantRecord):
    membership=models.ForeignKey(Membership,on_delete=models.CASCADE)
    token_hash=models.CharField(max_length=64,unique=True)
    expires_at=models.DateTimeField()
    accepted_at=models.DateTimeField(null=True,blank=True)

class Content(Record):
    organization=models.ForeignKey(Organization,on_delete=models.CASCADE,null=True,blank=True)
    kind=models.CharField(max_length=12,choices=[('template','Simulation email'),('lesson','Training module')])
    title=models.CharField(max_length=150)
    group_id=models.UUIDField(default=uuid.uuid4)
    version=models.PositiveIntegerField(default=1)
    status=models.CharField(max_length=12,choices=[('draft','Draft'),('published','Published'),('archived','Archived')],default='draft')
    category=models.CharField(max_length=80,blank=True)
    difficulty=models.CharField(max_length=20,choices=[('introductory','Introductory'),('intermediate','Intermediate'),('advanced','Advanced')],default='introductory')
    subject=models.CharField(max_length=160,blank=True)
    body=models.TextField()
    explanation=models.TextField(blank=True)
    questions=models.JSONField(default=list,blank=True)
    rtl=models.BooleanField(default=False)
    class Meta: constraints=[models.UniqueConstraint(fields=['group_id','version'],name='content_group_version')]
    def __str__(self): return f'{self.title} · v{self.version}'

class Campaign(TenantRecord):
    name=models.CharField(max_length=150)
    objective=models.TextField(blank=True)
    template=models.ForeignKey(Content,on_delete=models.PROTECT,related_name='campaign_templates')
    lesson=models.ForeignKey(Content,on_delete=models.PROTECT,related_name='campaign_lessons')
    created_by=models.ForeignKey(User,on_delete=models.PROTECT,related_name='created_campaigns')
    approved_by=models.ForeignKey(User,on_delete=models.PROTECT,null=True,blank=True,related_name='approved_campaigns')
    status=models.CharField(max_length=20,default='draft',db_index=True)
    authorized=models.BooleanField(default=False)
    authorization_note=models.TextField()
    starts_at=models.DateTimeField()
    ends_at=models.DateTimeField()
    window_start=models.TimeField(default='09:00')
    window_end=models.TimeField(default='18:00')
    all_day=models.BooleanField(default=True)
    approved_at=models.DateTimeField(null=True,blank=True)
    approved_digest=models.CharField(max_length=64,blank=True)
    scheduled_at=models.DateTimeField(null=True,blank=True)
    resume_state=models.CharField(max_length=20,default='scheduled')
    class Meta: indexes=[models.Index(fields=['organization','status','starts_at'])]
    def __str__(self): return self.name

class Participant(TenantRecord):
    campaign=models.ForeignKey(Campaign,on_delete=models.CASCADE,related_name='participants')
    membership=models.ForeignKey(Membership,on_delete=models.PROTECT)
    email=models.EmailField()
    display_name=models.CharField(max_length=150)
    department_name=models.CharField(max_length=80,blank=True)
    token_hash=models.CharField(max_length=64,blank=True,db_index=True)
    fetched_at=models.DateTimeField(null=True,blank=True)
    interacted_at=models.DateTimeField(null=True,blank=True)
    reported_at=models.DateTimeField(null=True,blank=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['campaign','membership'],name='participant_campaign_member')]

class Outbox(TenantRecord):
    participant=models.OneToOneField(Participant,on_delete=models.CASCADE,null=True,blank=True,related_name='outbox')
    recipient=models.EmailField()
    subject=models.CharField(max_length=180)
    text=models.TextField()
    html=models.TextField(blank=True)
    message_id=models.CharField(max_length=150,unique=True)
    state=models.CharField(max_length=20,default='pending',db_index=True)
    detail=models.CharField(max_length=300,blank=True)
    attempts=models.PositiveIntegerField(default=0)
    accepted_at=models.DateTimeField(null=True,blank=True)
    is_campaign=models.BooleanField(default=False)

class Event(TenantRecord):
    participant=models.ForeignKey(Participant,on_delete=models.CASCADE)
    kind=models.CharField(max_length=20)
    class Meta: indexes=[models.Index(fields=['organization','kind','created_at'])]

class Assignment(TenantRecord):
    membership=models.ForeignKey(Membership,on_delete=models.PROTECT)
    lesson=models.ForeignKey(Content,on_delete=models.PROTECT)
    campaign=models.ForeignKey(Campaign,on_delete=models.SET_NULL,null=True,blank=True)
    idempotency_key=models.CharField(max_length=180,unique=True)
    department_name=models.CharField(max_length=80,blank=True)
    pass_score=models.PositiveIntegerField(default=80)
    max_attempts=models.PositiveIntegerField(default=3)
    due_at=models.DateTimeField()
    started_at=models.DateTimeField(null=True,blank=True)
    read_at=models.DateTimeField(null=True,blank=True)
    completed_at=models.DateTimeField(null=True,blank=True)
    certificate_id=models.UUIDField(default=uuid.uuid4,unique=True)
    consent_public=models.BooleanField(default=False)
    class Meta: indexes=[models.Index(fields=['organization','due_at','completed_at'])]

class Attempt(TenantRecord):
    assignment=models.ForeignKey(Assignment,on_delete=models.CASCADE,related_name='attempts')
    answers=models.JSONField(default=dict)
    score=models.PositiveIntegerField()
    passed=models.BooleanField()

class Report(TenantRecord):
    submitted_by=models.ForeignKey(Membership,on_delete=models.PROTECT)
    subject=models.CharField(max_length=160)
    reason=models.CharField(max_length=200)
    message=models.TextField()
    status=models.CharField(max_length=15,choices=[(x,x.title()) for x in ['new','reviewing','resolved','closed']],default='new')
    classification=models.CharField(max_length=30,choices=[('unreviewed','Unreviewed'),('suspicious','Suspicious'),('legitimate','Legitimate'),('simulation','Simulation')],default='unreviewed')

class ReportComment(TenantRecord):
    report=models.ForeignKey(Report,on_delete=models.CASCADE,related_name='comments')
    author=models.ForeignKey(User,on_delete=models.PROTECT)
    body=models.TextField()

class Invoice(TenantRecord):
    number=models.CharField(max_length=80,unique=True)
    kind=models.CharField(max_length=20,default='monthly')
    period=models.CharField(max_length=40)
    due_date=models.DateField()
    lines=models.JSONField(default=list)
    total=models.DecimalField(max_digits=12,decimal_places=2)
    tax_note=models.CharField(max_length=200,default='Tax information not configured. Not a tax invoice.')
    class Meta: constraints=[models.UniqueConstraint(fields=['organization','kind','period'],name='invoice_org_kind_period')]
    @property
    def paid(self):
        return self.payments.aggregate(total=models.Sum('amount'))['total'] or Decimal('0')
    @property
    def balance(self): return self.total-self.paid

class Payment(TenantRecord):
    invoice=models.ForeignKey(Invoice,on_delete=models.PROTECT,related_name='payments')
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    reference=models.CharField(max_length=120)
    note=models.CharField(max_length=300)
    created_by=models.ForeignKey(User,on_delete=models.PROTECT)
    reversal_of=models.OneToOneField('self',on_delete=models.PROTECT,null=True,blank=True,related_name='reversal')

class SavedReport(TenantRecord):
    name=models.CharField(max_length=80)
    filters=models.JSONField(default=dict)
    columns=models.JSONField(default=list)

class Job(TenantRecord):
    kind=models.CharField(max_length=30)
    payload=models.JSONField(default=dict)
    key=models.CharField(max_length=190,unique=True)
    status=models.CharField(max_length=15,default='pending',db_index=True)
    due_at=models.DateTimeField(default=timezone.now,db_index=True)
    lease_until=models.DateTimeField(null=True,blank=True)
    lease_token=models.UUIDField(null=True,blank=True)
    attempts=models.PositiveIntegerField(default=0)
    error=models.CharField(max_length=300,blank=True)
    class Meta: indexes=[models.Index(fields=['status','due_at'])]

class Notification(TenantRecord):
    membership=models.ForeignKey(Membership,on_delete=models.CASCADE)
    text=models.CharField(max_length=250)
    read=models.BooleanField(default=False)

class Audit(Record):
    organization=models.ForeignKey(Organization,on_delete=models.SET_NULL,null=True,blank=True)
    actor=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    action=models.CharField(max_length=80)
    detail=models.CharField(max_length=500,blank=True)
    class Meta: ordering=['-created_at']

class RateBucket(models.Model):
    key=models.CharField(max_length=64,primary_key=True)
    count=models.PositiveIntegerField(default=0)
    expires_at=models.DateTimeField()

class Heartbeat(models.Model):
    name=models.CharField(max_length=40,primary_key=True)
    updated_at=models.DateTimeField(default=timezone.now)
