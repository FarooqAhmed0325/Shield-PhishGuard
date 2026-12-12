from functools import wraps
from zoneinfo import ZoneInfo
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from .models import Organization,Membership

def require_mfa(request,privileged=True):
    if request.user.mfa_secret and not request.session.get('mfa_verified'):
        return redirect('mfa_verify')
    if privileged and settings.MFA_REQUIRED and not request.user.mfa_secret:
        return redirect('mfa_setup')

def platform_only(view):
    @login_required
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        if not request.user.is_superuser: raise PermissionDenied
        response=require_mfa(request)
        return response or view(request,*args,**kwargs)
    return wrapped

def tenant(roles=None,billing=False):
    def decorate(view):
        @login_required
        @wraps(view)
        def wrapped(request,slug,*args,**kwargs):
            org=get_object_or_404(Organization.objects.select_related('subscription__plan'),slug=slug)
            member=Membership.objects.select_related('user','department').filter(organization=org,user=request.user,active=True,pending=False).first()
            support=request.session.get('support_org')==str(org.pk) and request.user.is_superuser and request.session.get('support_reason')
            if not member and not support: raise PermissionDenied('You do not have access to this workspace.')
            role=member.role if member else 'support'
            if roles and role not in roles and not support: raise PermissionDenied
            if support and request.method!='GET': raise PermissionDenied('Support access is read-only. Use a company account to change tenant records.')
            response=require_mfa(request,role in ('admin','support'))
            if response: return response
            if not org.subscription.permits_learning() and not (billing and role in ('admin','support')):
                return redirect('billing',slug=slug) if role in ('admin','support') else (_ for _ in ()).throw(PermissionDenied('This workspace is currently suspended. Contact your administrator.'))
            request.org=org;request.member=member;request.tenant_role=role
            timezone.activate(ZoneInfo(org.timezone))
            return view(request,slug,*args,**kwargs)
        return wrapped
    return decorate
