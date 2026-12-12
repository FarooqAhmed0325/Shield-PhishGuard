import json,secrets,time
from datetime import timedelta
import pyotp
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate,login,logout,update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm,PasswordChangeForm,PasswordResetForm
from django.contrib.auth.hashers import make_password,check_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_bytes,force_str
from django.utils.http import urlsafe_base64_encode,urlsafe_base64_decode
from django.views.decorators.http import require_POST
from .forms import LoginForm
from .models import User,Membership,Invitation
from .services import throttle,audit,encrypt,decrypt,digest,queue_notice
from .access import require_mfa

def login_view(request):
    if request.user.is_authenticated: return redirect('workspaces')
    form=LoginForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        key='login:'+request.META.get('REMOTE_ADDR','')+':'+form.cleaned_data['email'].lower()
        if not throttle(key,8,300):
            form.add_error(None,'Too many attempts. Try again in five minutes.')
        else:
            user=authenticate(request,username=form.cleaned_data['email'],password=form.cleaned_data['password'])
            if user:
                login(request,user);request.session['mfa_verified']=False
                return redirect('mfa_verify' if user.mfa_secret else 'workspaces')
            form.add_error(None,'Email or password is incorrect.')
    return render(request,'registration/login.html',{'form':form,'title':'Welcome back'})

@require_POST
def logout_view(request):
    logout(request);return redirect('home')

@login_required
def workspaces(request):
    memberships=request.user.memberships.filter(active=True,pending=False).select_related('organization')
    response=require_mfa(request,request.user.is_superuser or memberships.filter(role='admin').exists())
    if response:return response
    return render(request,'guard/workspaces.html',{'memberships':memberships,'title':'Your workspaces'})

@login_required
def account(request):
    response=require_mfa(request,False)
    if response:return response
    form=PasswordChangeForm(request.user,request.POST or None)
    if request.method=='POST' and form.is_valid():
        form.save();update_session_auth_hash(request,form.user);audit(None,request.user,'account.password_changed');messages.success(request,'Password updated.');return redirect('account')
    return render(request,'guard/account.html',{'form':form,'title':'Account security'})

@login_required
def mfa_setup(request):
    if request.user.mfa_secret:return redirect('account')
    if 'mfa_pending' not in request.session:request.session['mfa_pending']=encrypt(pyotp.random_base32())
    secret=decrypt(request.session['mfa_pending']);error='';codes=None
    if request.method=='POST':
        if not throttle('mfasetup:'+str(request.user.pk),8,300):error='Too many attempts. Try again later.'
        elif not request.user.check_password(request.POST.get('password','')):error='Current password is incorrect.'
        elif not pyotp.TOTP(secret).verify(request.POST.get('code','').strip(),valid_window=1):error='The authenticator code is incorrect.'
        else:
            codes=[secrets.token_hex(8) for _ in range(8)]
            request.user.mfa_secret=encrypt(secret);request.user.mfa_last_step=int(time.time()/30);request.user.recovery_hashes=[make_password(c) for c in codes];request.user.save(update_fields=['mfa_secret','mfa_last_step','recovery_hashes'])
            del request.session['mfa_pending'];request.session['mfa_verified']=True;audit(None,request.user,'account.mfa_enabled')
    return render(request,'guard/mfa.html',{'title':'Set up two-factor authentication','setup':True,'secret':secret,'error':error,'codes':codes})

@login_required
def mfa_verify(request):
    if not request.user.mfa_secret:return redirect('workspaces')
    error=''
    if request.method=='POST':
        code=request.POST.get('code','').strip()
        if not throttle('mfa:'+str(request.user.pk),8,300):error='Too many attempts. Try again later.'
        else:
            with transaction.atomic():
                user=User.objects.select_for_update().get(pk=request.user.pk);valid=False
                for offset in (-1,0,1):
                    step=int(time.time()/30)+offset
                    if step>user.mfa_last_step and secrets.compare_digest(pyotp.TOTP(decrypt(user.mfa_secret)).at(step*30),code):
                        user.mfa_last_step=step;valid=True;break
                if not valid:
                    for hashed in user.recovery_hashes:
                        if check_password(code,hashed):user.recovery_hashes.remove(hashed);valid=True;break
                if valid:
                    user.save(update_fields=['mfa_last_step','recovery_hashes']);request.session['mfa_verified']=True;audit(None,user,'account.mfa_verified');return redirect('workspaces')
                error='Invalid or already used authentication code.'
    return render(request,'guard/mfa.html',{'title':'Verify your sign-in','error':error})

def password_reset(request):
    form=PasswordResetForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        email=form.cleaned_data['email'].strip().lower()
        if throttle('reset:'+request.META.get('REMOTE_ADDR',''),8,600) and throttle('reset-email:'+email,3,600):
            user=User.objects.filter(email=email,is_active=True).first()
            if user and user.has_usable_password():
                token=default_token_generator.make_token(user);uid=urlsafe_base64_encode(force_bytes(user.pk))
                text=f'Reset your password: {settings.APP_BASE_URL}/reset/{uid}/{token}/\nThis link expires in one hour.'
                member=user.memberships.filter(active=True).select_related('organization').first()
                if member:queue_notice(member.organization,email,'Reset your PhishGuard password',text,'reset:'+secrets.token_hex(20))
                elif user.is_superuser:
                    from django.core.mail import send_mail
                    try:send_mail('Reset your PhishGuard password',text,settings.DEFAULT_FROM_EMAIL,[email])
                    except Exception:audit(None,None,'reset.mail_unavailable')
        return render(request,'guard/message.html',{'title':'Check your inbox','text':'If an eligible account exists, password-reset instructions will be sent. For local testing, check Mailpit and make sure the worker is running.'})
    return render(request,'guard/form.html',{'title':'Reset your password','form':form,'button':'Send reset instructions'})

def reset_confirm(request,uid,token):
    try:user=User.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (ValueError,TypeError,OverflowError,User.DoesNotExist):user=None
    if not user or not default_token_generator.check_token(user,token):return render(request,'guard/message.html',{'title':'Link unavailable','text':'This password-reset link is invalid or expired.'},status=400)
    if not throttle('reset-confirm:'+request.META.get('REMOTE_ADDR',''),50,300):return HttpResponse('Too many requests',status=429)
    form=SetPasswordForm(user,request.POST or None)
    if request.method=='POST' and form.is_valid():
        form.save();audit(None,user,'account.password_reset');messages.success(request,'Password reset. Sign in with your new password.');return redirect('login')
    return render(request,'guard/form.html',{'title':'Choose a new password','form':form,'button':'Save password'})

def invite_accept(request,token):
    if not throttle('invite:'+request.META.get('REMOTE_ADDR',''),40,300):return HttpResponse('Too many requests',status=429)
    inv=get_object_or_404(Invitation.objects.select_related('membership__user','organization'),token_hash=digest(token),accepted_at__isnull=True,expires_at__gt=timezone.now())
    user=inv.membership.user
    existing=user.has_usable_password()
    if existing and (not request.user.is_authenticated or request.user.pk!=user.pk):
        return render(request,'guard/message.html',{'title':'Sign in to accept','text':'This invitation belongs to an existing account. Sign in with that email address, then reopen the invitation link.','login_link':True})
    if existing:
        response=require_mfa(request,False)
        if response:return response
    form=None if existing else SetPasswordForm(user,request.POST or None)
    if request.method=='POST' and (existing or form.is_valid()):
        with transaction.atomic():
            locked=Invitation.objects.select_for_update().get(pk=inv.pk)
            if locked.accepted_at or locked.expires_at<=timezone.now():return HttpResponse('Invitation unavailable',status=400)
            member=Membership.objects.select_for_update().get(pk=inv.membership_id)
            if not member.active or inv.organization.status!='active':return HttpResponse('Invitation inactive',status=403)
            locked_user=User.objects.select_for_update().get(pk=user.pk)
            if not existing and locked_user.has_usable_password():return HttpResponse('An account was already activated. Sign in and reopen this invitation.',status=409)
            if not existing:form.save()
            member.pending=False;member.save(update_fields=['pending']);locked.accepted_at=timezone.now();locked.save(update_fields=['accepted_at'])
        audit(inv.organization,user,'invitation.accepted');messages.success(request,'Invitation accepted. Sign in to continue.');return redirect('login' if not request.user.is_authenticated else 'workspaces')
    return render(request,'guard/form.html',{'title':f'Join {inv.organization.name}','form':form,'button':'Accept invitation','intro':'This invitation grants access only to the company named above.'})
