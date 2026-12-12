import json,secrets,uuid
from datetime import timedelta
from django.contrib import messages
from django.core.exceptions import ValidationError,PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from .access import tenant,platform_only
from .forms import CampaignForm,ContentForm
from .models import *
from .services import *

@tenant(['admin','manager'])
def campaigns(request,slug):
    qs=Campaign.objects.filter(organization=request.org).select_related('template','created_by').order_by('-created_at')
    if request.GET.get('q'):qs=qs.filter(name__icontains=request.GET['q'])
    if request.GET.get('status'):qs=qs.filter(status=request.GET['status'])
    return render(request,'guard/campaigns.html',{'title':'Simulation campaigns','page':Paginator(qs,20).get_page(request.GET.get('page'))})

@tenant(['admin','manager'])
def campaign_edit(request,slug,pk=None):
    c=get_object_or_404(Campaign,organization=request.org,pk=pk) if pk else None
    if c and c.status!='draft':raise PermissionDenied('Only draft campaigns can be edited. Return an unlaunched campaign to draft first.')
    initial={'participants':list(c.participants.values_list('membership_id',flat=True))} if c else {'starts_at':timezone.now()+timedelta(minutes=2),'ends_at':timezone.now()+timedelta(days=7)}
    form=CampaignForm(request.POST or None,instance=c,org=request.org,initial=initial)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            if pk:
                locked=Campaign.objects.select_for_update().get(pk=pk,organization=request.org)
                if locked.status!='draft':raise PermissionDenied('Campaign approval changed while editing. Reload the page.')
            c=form.save(commit=False);c.organization=request.org
            if not pk:c.created_by=request.user
            c.approved_digest='';c.approved_by=None;c.approved_at=None;c.save()
            c.participants.all().delete()
            for m in form.cleaned_data['participants']:
                Participant.objects.create(organization=request.org,campaign=c,membership=m,email=m.user.email,display_name=m.user.get_full_name() or m.user.email,department_name=m.department.name if m.department else '')
            audit(request.org,request.user,'campaign.saved',c.name)
        return redirect('campaign_detail',slug=slug,pk=c.pk)
    return render(request,'guard/form.html',{'title':'Edit campaign' if pk else 'Create a simulation','form':form,'button':'Save draft','intro':'Times use your company timezone. Saving does not send email. Review the participants and obtain approval before scheduling.'})

@tenant(['admin','manager'])
def campaign_detail(request,slug,pk):
    c=get_object_or_404(Campaign.objects.select_related('template','lesson','approved_by'),pk=pk,organization=request.org)
    if request.method=='POST':
        try:campaign_action(c,request.user,request.POST.get('action'));messages.success(request,'Campaign updated.')
        except ValidationError as e:messages.error(request,'; '.join(e.messages))
        return redirect('campaign_detail',slug=slug,pk=pk)
    participants=c.participants.select_related('outbox','membership__user').order_by('display_name')
    return render(request,'guard/campaign_detail.html',{'title':c.name,'campaign':c,'page':Paginator(participants,30).get_page(request.GET.get('page'))})

def content_page(request,org=None):
    qs=Content.objects.filter(organization__isnull=True) if org is None else visible_content(org)
    if request.GET.get('kind') in ('template','lesson'):qs=qs.filter(kind=request.GET['kind'])
    return render(request,'guard/content.html',{'title':'Content library','items':qs.order_by('kind','title','-version'),'global_mode':org is None})

@tenant(['admin','manager'])
def content_list(request,slug):return content_page(request,request.org)

@platform_only
def global_content(request):return content_page(request)

def edit_content(request,org,pk,global_mode=False):
    source=get_object_or_404(Content,pk=pk,organization=org) if pk else None
    form=ContentForm(request.POST or None,instance=source)
    if request.method=='POST' and form.is_valid():
        # Always create a new version. Already assigned lessons and campaign snapshots stay immutable.
        with transaction.atomic():
            data=form.cleaned_data
            if source:
                locked=Content.objects.select_for_update().filter(group_id=source.group_id).order_by('-version').first()
                version=locked.version+1;group=source.group_id
            else:version=1;group=uuid.uuid4()
            obj=Content.objects.create(organization=org,group_id=group,version=version,**{k:data[k] for k in form._meta.fields})
            audit(org,request.user,'content.version_created',str(obj))
        return redirect('global_content') if global_mode else redirect('content',slug=org.slug)
    example=json.dumps([{'question':'What should you do with an unexpected login link?','options':['Use a known official route','Enter the password immediately'],'correct':0,'explanation':'Navigate independently and verify the request.'}],indent=2)
    return render(request,'guard/form.html',{'title':'Create content version','form':form,'button':'Save new version','intro':'Published versions stay unchanged when used in campaigns or assignments. Use five or more quiz questions for lessons. Email placeholders: {{ first_name }}, {{ company_name }}, {{ department }}, {{ simulation_link }}, {{ report_link }}.','example':example})

@tenant(['admin','manager'])
def content_edit(request,slug,pk=None):return edit_content(request,request.org,pk)

@platform_only
def global_content_edit(request,pk=None):return edit_content(request,None,pk,True)

@tenant(['admin','manager'])
@require_POST
def content_copy(request,slug,pk):
    source=get_object_or_404(visible_content(request.org),pk=pk)
    obj=Content.objects.create(organization=request.org,kind=source.kind,title=source.title+' copy',category=source.category,difficulty=source.difficulty,subject=source.subject,body=source.body,explanation=source.explanation,questions=source.questions,rtl=source.rtl)
    audit(request.org,request.user,'content.copied',str(obj));return redirect('content_edit',slug=slug,pk=obj.pk)

@tenant(['admin','manager'])
def content_preview(request,slug,pk):
    obj=get_object_or_404(visible_content(request.org),pk=pk)
    return render(request,'guard/preview.html',{'title':obj.title,'item':obj})

@tenant(['admin','manager'])
def content_frame(request,slug,pk):
    from .worker import render_email
    obj=get_object_or_404(visible_content(request.org),pk=pk)
    body=render_email(obj.body,{'first_name':'Example Employee','company_name':request.org.name,'department':'Example Department','simulation_link':'#','report_link':'#'}) if obj.kind=='template' else obj.body
    response=HttpResponse('<!doctype html><html lang="en"><meta charset="utf-8"><body>'+body+'</body></html>')
    response['Content-Security-Policy']="default-src 'none'; frame-ancestors 'self'; sandbox"
    response['X-Frame-Options']='SAMEORIGIN';return response

def simulation(request,token):
    if not throttle('simulation:'+request.META.get('REMOTE_ADDR',''),120,60):return HttpResponse('Please try again shortly.',status=429)
    try:
        data=json.loads(decrypt(token));purpose=data['purpose']
        if purpose not in ('interact','report') or data['exp']<=timezone.now().timestamp():raise ValueError
        p=Participant.objects.select_related('campaign__template','campaign__lesson','organization','membership__user','membership__department').get(pk=data['p'],token_hash=digest(data['nonce']))
        if not p.token_hash or p.campaign.status not in ('running','paused','completed') or p.campaign.ends_at<=timezone.now() or not p.membership.active or p.membership.pending:raise ValueError
        if p.organization.status!='active' or not p.organization.subscription.permits_learning():raise ValueError
    except Exception:
        return render(request,'guard/message.html',{'title':'Exercise unavailable','text':'This link has expired, was cancelled, or is invalid.'},status=404)
    done=False
    if request.method=='POST':
        if request.POST.get('action')!=purpose:return HttpResponse('Invalid action',status=400)
        with transaction.atomic():
            locked=Participant.objects.select_for_update().get(pk=p.pk)
            field='interacted_at' if purpose=='interact' else 'reported_at'
            if not getattr(locked,field):
                setattr(locked,field,timezone.now());locked.save(update_fields=[field]);Event.objects.create(organization=p.organization,participant=p,kind=purpose)
                if purpose=='interact':assign_training(p.organization,p.membership,p.campaign.lesson,p.campaign)
            done=True
    else:
        if purpose=='interact':
            changed=Participant.objects.filter(pk=p.pk,fetched_at__isnull=True).update(fetched_at=timezone.now())
            if changed:Event.objects.create(organization=p.organization,participant=p,kind='fetch')
    return render(request,'guard/simulation.html',{'title':'Security-awareness exercise','purpose':purpose,'done':done,'explanation':p.campaign.template.explanation,'company_name':p.organization.name,'workspace_slug':p.organization.slug})
