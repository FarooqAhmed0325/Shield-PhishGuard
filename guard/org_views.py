import csv,io,json,secrets,uuid
from datetime import timedelta
import dns.resolver
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError,PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction,IntegrityError
from django.db.models import Q
from django.http import HttpResponse,FileResponse,Http404
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from .access import tenant,platform_only
from .forms import *
from .models import *
from .services import *

@tenant()
def dashboard(request,slug):
    if request.tenant_role=='employee':return redirect('learning',slug=slug)
    org=request.org
    assignments=Assignment.objects.filter(organization=org)
    return render(request,'guard/dashboard.html',{'title':'Workspace overview','campaigns':Campaign.objects.filter(organization=org).select_related('template').order_by('-created_at')[:5], 'stats':{'employees':Membership.objects.filter(organization=org,active=True).count(),'campaigns':Campaign.objects.filter(organization=org,status__in=['scheduled','running']).count(),'completion':rate(assignments.filter(completed_at__isnull=False).count(),assignments.count()),'reports':Report.objects.filter(organization=org,status__in=['new','reviewing']).count()},'recent':Audit.objects.filter(organization=org)[:6],'outcomes':report_rows(org,{})[:4]})

@tenant(['admin','manager'])
def employees(request,slug):
    qs=Membership.objects.filter(organization=request.org).select_related('user','department').order_by('user__first_name')
    if request.GET.get('q'):qs=qs.filter(Q(user__email__icontains=request.GET['q'])|Q(user__first_name__icontains=request.GET['q']))
    if request.GET.get('department'):
        try: department_id=uuid.UUID(request.GET['department'])
        except ValueError: raise Http404('Invalid department.')
        qs=qs.filter(department_id=department_id)
    return render(request,'guard/employees.html',{'title':'People & departments','page':Paginator(qs,25).get_page(request.GET.get('page')),'departments':Department.objects.filter(organization=request.org),'seat_count':Membership.objects.filter(organization=request.org,active=True).count()})

@tenant(['admin','manager'])
def employee_invite(request,slug):
    form=MemberForm(request.POST or None,org=request.org,manager=request.tenant_role=='manager')
    if request.method=='POST' and form.is_valid():
        try:
            d=form.cleaned_data;invite_member(request.org,request.user,d['email'],d['name'],d['role'],d['department'],d.get('custom'));messages.success(request,'Invitation queued. Check Mailpit in local mode.');return redirect('employees',slug=slug)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/form.html',{'title':'Invite employee','form':form,'button':'Send invitation'})

@tenant(['admin'])
def employee_edit(request,slug,pk):
    member=get_object_or_404(Membership,pk=pk,organization=request.org)
    form=MemberEditForm(request.POST or None,instance=member,org=request.org)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                org=Organization.objects.select_for_update().get(pk=request.org.pk)
                prior=Membership.objects.get(pk=member.pk)
                if prior.role=='admin' and prior.active and (not form.cleaned_data['active'] or form.cleaned_data['role']!='admin') and not Membership.objects.filter(organization=org,role='admin',active=True,pending=False).exclude(pk=member.pk).exists():raise ValidationError('Keep at least one active company administrator.')
                if not prior.active and form.cleaned_data['active']:
                    if not org.subscription.can_send() or Membership.objects.filter(organization=org,active=True).count()>=org.subscription.plan.seats:raise ValidationError('Plan or seat limit prevents reactivation.')
                if form.cleaned_data['active'] and prior.anonymized_at:raise ValidationError('An anonymized record cannot be reactivated. Invite a new account.')
                member.deactivated_at=None if form.cleaned_data['active'] else (prior.deactivated_at or timezone.now())
                form.save();audit(org,request.user,'employee.updated',member.pk)
            return redirect('employees',slug=slug)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/form.html',{'title':'Manage '+member.user.email,'form':form,'button':'Save employee'})

@tenant(['admin','manager'])
def employee_export(request,slug):
    response=HttpResponse(content_type='text/csv');response['Content-Disposition']='attachment; filename="employees.csv"'
    writer=csv.writer(response);writer.writerow(['name','email','department','role','active'])
    for m in Membership.objects.filter(organization=request.org).select_related('user','department').iterator():writer.writerow([csv_safe(m.user.get_full_name()),csv_safe(m.user.email),csv_safe(m.department.name if m.department else ''),m.role,m.active])
    audit(request.org,request.user,'employees.exported');return response

@tenant(['admin','manager'])
def employee_import(request,slug):
    preview=[];errors=[]
    if request.method=='POST' and request.POST.get('confirm'):
        data=request.session.pop('import_preview',None)
        if not data or data['org']!=str(request.org.pk):messages.error(request,'Preview expired. Upload the CSV again.');return redirect('employee_import',slug=slug)
        try:
            with transaction.atomic():
                for row in data['rows']:
                    if Membership.objects.filter(organization=request.org,user__email=row['email']).exists():continue
                    dept=None
                    if row.get('department'):dept,_=Department.objects.get_or_create(organization=request.org,name=row['department'])
                    invite_member(request.org,request.user,row['email'],row['name'],'employee',dept,row.get('custom',{}))
            messages.success(request,'Import completed. Existing employees were left unchanged. Invitations are queued.');return redirect('employees',slug=slug)
        except (ValidationError,IntegrityError) as e:errors=[str(e)]
    elif request.method=='POST':
        uploaded=request.FILES.get('file')
        if not uploaded or uploaded.size>1024*1024:errors=['Choose a UTF-8 CSV smaller than 1 MB.']
        else:
            try:
                reader=csv.DictReader(io.StringIO(uploaded.read().decode('utf-8-sig')))
                if not {'name','email'}.issubset(reader.fieldnames or []):raise ValueError('Required columns: name,email; optional department and custom field keys.')
                seen=set()
                for i,row in enumerate(reader,2):
                    if i>501:raise ValueError('Import at most 500 employees per file.')
                    email=(row.get('email') or '').strip().lower();name=(row.get('name') or '').strip();department=(row.get('department') or '').strip()
                    try:
                        validate_email(email)
                        if not name or len(name)>150 or len(department)>80:raise ValidationError('Invalid name or department length.')
                        if email in seen:raise ValidationError('Duplicate email in this file.')
                        if not domain_allowed(request.org,email):raise ValidationError('Email domain is not approved.')
                        custom=validate_custom(request.org,row)
                        preview.append({'name':name,'email':email,'department':department,'custom':custom,'existing':Membership.objects.filter(organization=request.org,user__email=email).exists()});seen.add(email)
                    except ValidationError as e:errors.append(f'Row {i}: {"; ".join(e.messages)}')
                if not errors:request.session['import_preview']={'org':str(request.org.pk),'rows':preview}
            except (UnicodeDecodeError,ValueError,csv.Error) as e:errors.append(str(e))
    return render(request,'guard/import.html',{'title':'Import employees','preview':preview,'errors':errors})

@tenant(['admin','manager'])
def employee_sample(request,slug):
    return HttpResponse('name,email,department\nExample Person,person@your-company.example,Finance\n',content_type='text/csv',headers={'Content-Disposition':'attachment; filename="employees_sample.csv"'})

@tenant(['admin'])
def company_settings(request,slug):
    form=SettingsForm(request.POST or None,request.FILES or None,instance=request.org)
    if request.method=='POST' and form.is_valid():form.save();audit(request.org,request.user,'settings.updated');messages.success(request,'Settings saved.');return redirect('settings',slug=slug)
    return render(request,'guard/settings.html',{'title':'Workspace settings','form':form,'domains':Domain.objects.filter(organization=request.org),'fields':CustomField.objects.filter(organization=request.org),'departments':Department.objects.filter(organization=request.org)})

@tenant(['admin'])
def simple_create(request,slug,kind):
    if kind not in ('department','field'): raise Http404
    model,form_class={'department':(Department,DepartmentForm),'field':(CustomField,FieldForm)}[kind]
    form=form_class(request.POST or None)
    if request.method=='POST' and form.is_valid():
        try:
            obj=form.save(commit=False);obj.organization=request.org;obj.full_clean();obj.save();audit(request.org,request.user,kind+'.created');return redirect('settings',slug=slug)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/form.html',{'title':'Add '+kind,'form':form,'button':'Save'})

def domain_page(request,org,return_name,return_kwargs):
    form=DomainForm(request.POST or None)
    if request.method=='POST' and request.POST.get('verify'):
        d=get_object_or_404(Domain,pk=request.POST.get('verify'),organization=org)
        if d.expires_at<timezone.now():messages.error(request,'Challenge expired. Remove and recreate the pending domain.')
        else:
            try:
                records=dns.resolver.resolve('_phishguard.'+d.name,'TXT',lifetime=5)
                if any(b''.join(x.strings).decode()==d.challenge for x in records):d.verified_at=timezone.now();d.save();audit(org,request.user,'domain.verified',d.name);messages.success(request,'Domain verified.')
                else:messages.error(request,'TXT value does not match.')
            except dns.exception.DNSException:messages.error(request,'TXT record not found. Check DNS and try again.')
        return redirect(return_name,**return_kwargs)
    if request.method=='POST' and request.POST.get('remove'):
        d=get_object_or_404(Domain,pk=request.POST.get('remove'),organization=org);audit(org,request.user,'domain.removed',d.name);d.delete();return redirect(return_name,**return_kwargs)
    if request.method=='POST' and form.is_valid():
        d,created=Domain.objects.get_or_create(organization=org,name=form.cleaned_data['name'],defaults={'challenge':'phishguard='+secrets.token_urlsafe(24),'expires_at':timezone.now()+timedelta(days=7)})
        if not created and d.expires_at<timezone.now() and not d.verified_at:d.challenge='phishguard='+secrets.token_urlsafe(24);d.expires_at=timezone.now()+timedelta(days=7);d.save()
        audit(org,request.user,'domain.challenge',d.name);return redirect(return_name,**return_kwargs)
    return render(request,'guard/domains.html',{'title':org.name+' · approved domains','form':form,'domains':Domain.objects.filter(organization=org)})

@tenant(['admin'])
def domains(request,slug):return domain_page(request,request.org,'domains',{'slug':slug})

@platform_only
def platform_domains(request,pk):return domain_page(request,get_object_or_404(Organization,pk=pk),'platform_domains',{'pk':pk})

@tenant(billing=True)
def logo(request,slug):
    if not request.org.logo: return HttpResponse(status=404)
    return FileResponse(request.org.logo.open('rb'))

@tenant(billing=True)
def brand_css(request,slug):
    color=request.org.accent
    import re
    if not re.fullmatch(r'#[0-9a-fA-F]{6}',color):color='#087F5B'
    return HttpResponse(':root { --brand: '+color+'; }',content_type='text/css')

@tenant(['admin','manager'])
def tenant_audit(request,slug):
    return render(request,'guard/audit.html',{'title':'Workspace audit trail','page':Paginator(Audit.objects.filter(organization=request.org).select_related('actor'),40).get_page(request.GET.get('page'))})


@tenant(['admin','manager'])
def invitation_resend(request,slug,pk):
    from django.views.decorators.http import require_POST
    if request.method!='POST':return HttpResponse(status=405)
    member=get_object_or_404(Membership,pk=pk,organization=request.org,active=True,pending=True)
    if request.tenant_role=='manager' and member.role!='employee':raise PermissionDenied
    if not request.org.subscription.can_send() or not domain_allowed(request.org,member.user.email):raise PermissionDenied
    if not throttle('resend:'+str(member.pk),3,3600):return HttpResponse('Wait before resending another invitation.',status=429)
    with transaction.atomic():
        Membership.objects.select_for_update().get(pk=member.pk)
        Invitation.objects.filter(membership=member,accepted_at__isnull=True).update(expires_at=timezone.now())
        token=secrets.token_urlsafe(32)
        Invitation.objects.create(organization=request.org,membership=member,token_hash=digest(token),expires_at=timezone.now()+timedelta(days=3))
        queue_notice(request.org,member.user.email,'Your new PhishGuard invitation',f'Join {request.org.name}: {settings.APP_BASE_URL}/invite/{token}/ (expires in 3 days).',f'invite:{member.pk}:{digest(token)}')
        audit(request.org,request.user,'invitation.resent',member.pk)
    messages.success(request,'A replacement invitation is queued. Earlier links are expired.');return redirect('employees',slug=slug)

@tenant(['admin'])
def simple_edit(request,slug,kind,pk):
    if kind not in ('department','field'):raise Http404
    model,form_class={'department':(Department,DepartmentForm),'field':(CustomField,FieldForm)}[kind]
    obj=get_object_or_404(model,pk=pk,organization=request.org)
    form=form_class(request.POST or None,instance=obj)
    if kind=='field':form.fields['key'].disabled=True
    if request.method=='POST' and form.is_valid():
        try:
            obj=form.save(commit=False);obj.full_clean();obj.save();audit(request.org,request.user,kind+'.updated',obj.pk);return redirect('settings',slug=slug)
        except ValidationError as e:form.add_error(None,e)
    return render(request,'guard/form.html',{'title':'Edit '+kind,'form':form,'button':'Save','intro':'Existing campaign and assignment department snapshots remain unchanged.'})
