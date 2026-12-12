from datetime import timedelta
from decimal import Decimal
from django.contrib import messages
from django.db import transaction,IntegrityError
from django.db.models import Sum
from django.core.exceptions import ValidationError
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from .access import platform_only
from .forms import OrganizationForm,SubscriptionForm,PlanForm,InstallmentForm,PaymentForm,ContentForm
from .models import *
from .services import audit,issue_invoice,record_payment

def error_message(exc):return '; '.join(exc.messages) if isinstance(exc,ValidationError) else str(exc)

@platform_only
def overview(request):
    return render(request,'guard/platform.html',{'title':'Platform overview','organizations':Organization.objects.select_related('subscription__plan').order_by('-created_at'),'plans':Plan.objects.all(),'jobs':Job.objects.filter(status='failed').count(),'invoices':Invoice.objects.count(),'users':User.objects.count()})

@platform_only
def org_create(request):
    form=OrganizationForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            org=form.save();plan=Plan.objects.first()
            if not plan:plan=Plan.objects.create(name='Standard demo limits')
            Subscription.objects.create(organization=org,plan=plan,valid_until=timezone.now()+timedelta(days=14))
            audit(org,request.user,'organization.created',org.name)
        return redirect('platform_org',pk=org.pk)
    return render(request,'guard/form.html',{'title':'Create organization','form':form,'button':'Create workspace','intro':'New workspaces begin with a 14-day demonstration trial. Configure their contracted plan and domains before inviting staff.'})

@platform_only
def org_detail(request,pk):
    org=get_object_or_404(Organization.objects.select_related('subscription__plan'),pk=pk)
    form=OrganizationForm(instance=org);subform=SubscriptionForm(instance=org.subscription)
    if request.method=='POST':
        if request.POST.get('action')=='company':
            form=OrganizationForm(request.POST,instance=org)
            if form.is_valid():form.save();audit(org,request.user,'organization.updated');messages.success(request,'Company updated.');return redirect('platform_org',pk=pk)
        elif request.POST.get('action')=='subscription':
            subform=SubscriptionForm(request.POST,instance=org.subscription)
            if subform.is_valid():
                subform.save();audit(org,request.user,'subscription.updated',org.subscription.state)
                # Stop already-queued work immediately. Restoring a plan never auto-resumes it.
                if not org.subscription.can_send():
                    for c in Campaign.objects.filter(organization=org,status__in=['running','scheduled']):c.resume_state=c.status;c.status='paused';c.save()
                messages.success(request,'Subscription updated. Paused campaigns require explicit resumption.');return redirect('platform_org',pk=pk)
        elif request.POST.get('action')=='support':
            reason=request.POST.get('reason','').strip()
            if len(reason)>=10:
                request.session['support_org']=str(org.pk);request.session['support_reason']=reason[:300];audit(org,request.user,'support.entered',reason);return redirect('dashboard',slug=org.slug)
            messages.error(request,'Give a support reason of at least 10 characters.')
    return render(request,'guard/platform_org.html',{'title':org.name,'company':org,'form':form,'subform':subform,'members':Membership.objects.filter(organization=org).select_related('user'),'invoices':Invoice.objects.filter(organization=org).order_by('-created_at')})

@platform_only
def first_admin(request,pk):
    from .forms import MemberForm
    from .services import invite_member
    org=get_object_or_404(Organization,pk=pk);form=MemberForm(request.POST or None,org=org)
    if request.method=='POST' and form.is_valid():
        try:
            d=form.cleaned_data;invite_member(org,request.user,d['email'],d['name'],'admin',d['department'],d.get('custom'))
            messages.success(request,'Administrator invitation queued.');return redirect('platform_org',pk=pk)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/form.html',{'title':'Invite company administrator','form':form,'intro':'This flow creates a company administrator. First add and verify the recipient domain using Manage domains on the company page.','button':'Invite administrator'})

@platform_only
@require_POST
def support_exit(request):
    audit(None,request.user,'support.exited',request.session.get('support_org',''))
    request.session.pop('support_org',None);request.session.pop('support_reason',None);return redirect('platform')

@platform_only
def plan_edit(request,pk=None):
    plan=get_object_or_404(Plan,pk=pk) if pk else None
    form=PlanForm(request.POST or None,instance=plan)
    if request.method=='POST' and form.is_valid():form.save();audit(None,request.user,'plan.saved');return redirect('platform')
    return render(request,'guard/form.html',{'title':'Plan configuration','form':form,'button':'Save plan','intro':'Limits shown here are configuration values; confirm commercial commitments separately.'})

@platform_only
def invoice_setup(request,pk):
    org=get_object_or_404(Organization,pk=pk);form=InstallmentForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        d=form.cleaned_data
        with transaction.atomic():
            for i,amount,date in [(1,Decimal('100000'),d['first_date']),(2,d['second_amount'],d['second_date']),(3,d['third_amount'],d['third_date'])]:
                issue_invoice(org,request.user,'setup',f'launch-{i}',date,[{'description':f'Launch setup installment {i} of 3','amount':str(amount)}],d['tax_note'])
        messages.success(request,'Installment invoices issued. Existing issued invoices remain unchanged.');return redirect('platform_org',pk=pk)
    return render(request,'guard/form.html',{'title':'Issue setup installments','form':form,'button':'Issue invoices','intro':'First installment: PKR 100,000. Configure the remaining PKR 149,999 and all due dates. Total setup fee: PKR 249,999.'})

@platform_only
def invoice_detail(request,pk):
    invoice=get_object_or_404(Invoice.objects.select_related('organization'),pk=pk);form=PaymentForm(request.POST or None)
    if request.method=='POST':
        try:
            if request.POST.get('action')=='reverse':
                p=get_object_or_404(Payment,pk=request.POST.get('payment'),invoice=invoice)
                record_payment(invoice,request.user,Decimal('0'),'Reversal',request.POST.get('reason',''),p)
                messages.success(request,'Payment reversed with an audit entry.');return redirect('platform_invoice',pk=pk)
            elif form.is_valid():
                record_payment(invoice,request.user,**form.cleaned_data);messages.success(request,'Reconciled payment recorded.');return redirect('platform_invoice',pk=pk)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/invoice.html',{'title':invoice.number,'invoice':invoice,'form':form,'payments':invoice.payments.select_related('created_by'),'platform_mode':True})

@platform_only
def jobs(request):
    if request.method=='POST':
        job=get_object_or_404(Job,pk=request.POST.get('job'))
        reason=request.POST.get('reason','').strip()
        if not reason:messages.error(request,'A review reason is required.')
        elif job.status=='failed':
            msg=Outbox.objects.filter(pk=job.payload.get('outbox'),organization=job.organization).first() if job.kind=='mail' else None
            if msg and msg.state=='unknown':messages.error(request,'Unknown delivery cannot be automatically retried. Review the SMTP provider before resolving it.')
            else:
                if msg and msg.state=='failed':msg.state='pending';msg.save(update_fields=['state'])
                job.status='pending';job.attempts=0;job.due_at=timezone.now();job.error='';job.save();audit(job.organization,request.user,'job.retried',reason)
        return redirect('platform_jobs')
    from django.core.paginator import Paginator
    qs=Job.objects.select_related('organization').order_by('-created_at')
    if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
    return render(request,'guard/jobs.html',{'title':'System jobs','page':Paginator(qs,30).get_page(request.GET.get('page')),'heartbeat':Heartbeat.objects.filter(name='worker').first(),'unknown':Outbox.objects.filter(state='unknown').select_related('organization')[:100]})

@platform_only
@require_POST
def resolve_unknown(request,pk):
    msg=get_object_or_404(Outbox,pk=pk,state='unknown');decision=request.POST.get('decision');reason=request.POST.get('reason','').strip()
    if decision not in ('accepted','failed') or len(reason)<10:messages.error(request,'Confirm the provider outcome and enter a reason of at least 10 characters.')
    else:
        msg.state=decision;msg.detail='Manually reconciled: '+reason[:250]
        if decision=='accepted':msg.accepted_at=timezone.now()
        msg.save();audit(msg.organization,request.user,'delivery.reconciled',reason)
        if decision=='failed':Job.objects.filter(kind='mail',payload__outbox=str(msg.pk),organization=msg.organization).update(status='failed',error='Confirmed not accepted; eligible for reviewed retry.')
    return redirect('platform_jobs')

@platform_only
def audit_list(request):
    from django.core.paginator import Paginator
    return render(request,'guard/audit.html',{'title':'Platform audit trail','page':Paginator(Audit.objects.select_related('actor','organization'),40).get_page(request.GET.get('page'))})
