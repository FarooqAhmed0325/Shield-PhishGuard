from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from .access import tenant
from .models import *
from .forms import AssignmentForm,ReportForm,ReportReviewForm
from .services import assign_training,grade_assignment,audit

@tenant()
def learning(request,slug):
    qs=Assignment.objects.filter(organization=request.org).select_related('lesson','membership__user').order_by('-created_at')
    if request.tenant_role=='employee':qs=qs.filter(membership=request.member)
    if request.GET.get('state')=='pending':qs=qs.filter(completed_at__isnull=True)
    if request.GET.get('state')=='complete':qs=qs.filter(completed_at__isnull=False)
    return render(request,'guard/learning.html',{'title':'My learning' if request.tenant_role=='employee' else 'Learning & assignments','page':Paginator(qs,20).get_page(request.GET.get('page')),'notifications':Notification.objects.filter(membership=request.member,read=False)[:5] if request.member else []})

@tenant(['admin','manager'])
def assign(request,slug):
    form=AssignmentForm(request.POST or None,org=request.org)
    if request.method=='POST' and form.is_valid():
        for member in form.cleaned_data['members']:assign_training(request.org,member,form.cleaned_data['lesson'])
        audit(request.org,request.user,'training.assigned',form.cleaned_data['lesson'].title);messages.success(request,'Training assigned. Duplicate assignments were kept unchanged.');return redirect('learning',slug=slug)
    return render(request,'guard/form.html',{'title':'Assign awareness training','form':form,'button':'Assign training'})

@tenant()
def lesson(request,slug,pk):
    a=get_object_or_404(Assignment.objects.select_related('lesson','membership__user'),pk=pk,organization=request.org)
    owner=request.member and a.membership_id==request.member.pk
    if not owner and request.tenant_role not in ('admin','manager','support'):return HttpResponse(status=403)
    result=None
    if request.method=='POST':
        if not owner:return HttpResponse('Only the assigned employee can complete this lesson.',status=403)
        if request.POST.get('action')=='read':
            a.read_at=timezone.now();a.started_at=a.started_at or timezone.now();a.save(update_fields=['read_at','started_at']);messages.success(request,'Lesson read. You can now take the quiz.');return redirect('lesson',slug=slug,pk=pk)
        if request.POST.get('action')=='quiz':
            try:result=grade_assignment(a,request.member,{str(i):request.POST.get('q'+str(i)) for i in range(len(a.lesson.questions))});a.refresh_from_db()
            except ValidationError as e:messages.error(request,'; '.join(e.messages))
    questions=[{'question':q['question'],'options':q['options']} for q in a.lesson.questions]
    feedback=[]
    if result:
        for i,q in enumerate(a.lesson.questions):feedback.append({'question':q['question'],'correct':result.answers[str(i)]==q['correct'],'explanation':q['explanation']})
    return render(request,'guard/lesson.html',{'title':a.lesson.title,'assignment':a,'questions':questions,'owner':owner,'result':result,'feedback':feedback,'attempts':a.attempts.order_by('-created_at')})

@tenant()
def certificate(request,slug,pk):
    a=get_object_or_404(Assignment.objects.select_related('membership__user','lesson'),pk=pk,organization=request.org,completed_at__isnull=False)
    if request.tenant_role=='employee' and a.membership_id!=request.member.pk:return HttpResponse(status=403)
    from .pdf import certificate_document
    response=certificate_document(request.org.name,a.membership.user.get_full_name() or a.membership.user.email,a.lesson.title,a.completed_at.strftime('%Y-%m-%d'),a.certificate_id)
    audit(request.org,request.user,'certificate.downloaded',str(a.pk));return response

@tenant()
def reports_inbox(request,slug):
    qs=Report.objects.filter(organization=request.org).select_related('submitted_by__user').order_by('-created_at')
    if request.tenant_role=='employee':qs=qs.filter(submitted_by=request.member)
    return render(request,'guard/inbox.html',{'title':'Reported messages','page':Paginator(qs,25).get_page(request.GET.get('page'))})

@tenant()
def report_create(request,slug):
    if not request.member:return HttpResponse('Use a company account to submit a report.',status=403)
    form=ReportForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        from .services import throttle
        if not throttle('report:'+str(request.member.pk),10,600):form.add_error(None,'Report limit reached. Try again in ten minutes.')
        else:
            r=form.save(commit=False);r.organization=request.org;r.submitted_by=request.member;r.save();audit(request.org,request.user,'message.reported',str(r.pk));return redirect('report_detail',slug=slug,pk=r.pk)
    return render(request,'guard/form.html',{'title':'Report a suspicious message','form':form,'button':'Submit for review','intro':'Paste message text or headers. Do not paste passwords, OTPs or payment details. Links are kept as text and are not opened.'})

@tenant()
def report_detail(request,slug,pk):
    r=get_object_or_404(Report.objects.select_related('submitted_by__user'),pk=pk,organization=request.org)
    if request.tenant_role=='employee' and r.submitted_by_id!=request.member.pk:return HttpResponse(status=403)
    manager=request.tenant_role in ('admin','manager')
    form=ReportReviewForm(request.POST or None,instance=r) if manager else None
    if request.method=='POST':
        if not manager:return HttpResponse(status=403)
        if form.is_valid():
            form.save();ReportComment.objects.create(organization=request.org,report=r,author=request.user,body=form.cleaned_data['comment']);audit(request.org,request.user,'message.reviewed',str(r.pk));return redirect('report_detail',slug=slug,pk=pk)
    return render(request,'guard/report_detail.html',{'title':r.subject,'report':r,'form':form,'comments':r.comments.select_related('author').order_by('created_at')})

@tenant()
@require_POST
def notification_read(request,slug,pk):
    n=get_object_or_404(Notification,pk=pk,organization=request.org,membership=request.member);n.read=True;n.save(update_fields=['read']);return redirect('learning',slug=slug)
