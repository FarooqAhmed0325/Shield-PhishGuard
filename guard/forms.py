import json,re
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import *
from .services import validate_template,sanitize_content,validate_questions,visible_content

class LoginForm(forms.Form):
    email=forms.EmailField(widget=forms.EmailInput(attrs={'autocomplete':'username'}))
    password=forms.CharField(widget=forms.PasswordInput(attrs={'autocomplete':'current-password'}))

class OrganizationForm(forms.ModelForm):
    class Meta:
        model=Organization
        fields=['name','slug','industry','contact','timezone','status']
    def clean_timezone(self):
        value=self.cleaned_data['timezone']
        try: ZoneInfo(value)
        except (ZoneInfoNotFoundError,ValueError): raise ValidationError('Enter a valid IANA timezone, such as Asia/Karachi.')
        return value

class SettingsForm(forms.ModelForm):
    class Meta:
        model=Organization
        fields=['name','contact','timezone','accent','logo','approval_required','training_days','reminder_days','pass_score','quiz_attempts','retention_days']
    clean_timezone=OrganizationForm.clean_timezone
    def clean_accent(self):
        value=self.cleaned_data['accent']
        if not re.fullmatch(r'#[0-9a-fA-F]{6}',value): raise ValidationError('Use a six-digit hex color, e.g. #087F5B.')
        return value
    def clean_logo(self):
        image=self.cleaned_data.get('logo')
        if image and hasattr(image,'content_type'):
            if image.size>2*1024*1024: raise ValidationError('Logo must be at most 2 MB.')
            if image.content_type not in ('image/png','image/jpeg','image/webp'): raise ValidationError('Choose a PNG, JPEG or WebP image.')
            from PIL import Image
            img=Image.open(image)
            if img.width>4000 or img.height>4000: raise ValidationError('Image dimensions must be at most 4000 × 4000.')
            import io,uuid
            from django.core.files.uploadedfile import SimpleUploadedFile
            output=io.BytesIO();img.convert('RGBA').save(output,format='PNG')
            return SimpleUploadedFile(uuid.uuid4().hex+'.png',output.getvalue(),content_type='image/png')
        return image

class SubscriptionForm(forms.ModelForm):
    class Meta:
        model=Subscription
        fields=['plan','state','valid_until','grace_days','billing_day']
        widgets={'valid_until':forms.DateTimeInput(attrs={'type':'datetime-local'},format='%Y-%m-%dT%H:%M')}

class PlanForm(forms.ModelForm):
    class Meta: model=Plan;fields=['name','seats','campaigns_per_month','sends_per_month','monthly_price']

class MemberForm(forms.Form):
    name=forms.CharField(max_length=150)
    email=forms.EmailField()
    role=forms.ChoiceField(choices=Membership._meta.get_field('role').choices)
    department=forms.ModelChoiceField(queryset=Department.objects.none(),required=False)
    custom=forms.JSONField(required=False,initial={},help_text='Custom field values as JSON, using the keys shown in Settings.')
    def __init__(self,*args,org,manager=False,**kwargs):
        super().__init__(*args,**kwargs);self.fields['department'].queryset=Department.objects.filter(organization=org)
        if manager: self.fields['role'].choices=[('employee','Employee')]

class MemberEditForm(forms.ModelForm):
    class Meta: model=Membership;fields=['department','role','active','custom']
    def __init__(self,*args,org,**kwargs):
        super().__init__(*args,**kwargs);self.org=org;self.fields['department'].queryset=Department.objects.filter(organization=org);self.fields['custom'].required=False
    def clean_custom(self):
        from .services import validate_custom
        return validate_custom(self.org,self.cleaned_data['custom'] or {})

class DepartmentForm(forms.ModelForm):
    class Meta: model=Department;fields=['name']

class FieldForm(forms.ModelForm):
    class Meta: model=CustomField;fields=['key','label','kind','required','options']
    def clean(self):
        data=super().clean();options=data.get('options') or []
        if data.get('kind')=='choice' and (not isinstance(options,list) or not options or any(not isinstance(x,str) for x in options)):
            self.add_error('options','Provide a JSON list of text choices.')
        return data

class DomainForm(forms.Form):
    name=forms.CharField(max_length=253,help_text='Domain only, e.g. company.example. Verification uses a DNS TXT record.')
    def clean_name(self):
        name=self.cleaned_data['name'].lower().strip().rstrip('.')
        if not re.fullmatch(r'(?=.{3,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',name): raise ValidationError('Enter a valid public domain name.')
        return name

class ContentForm(forms.ModelForm):
    class Meta:
        model=Content
        fields=['title','kind','category','difficulty','subject','body','explanation','questions','rtl','status']
        widgets={'body':forms.Textarea(attrs={'rows':14}),'questions':forms.Textarea(attrs={'rows':12})}
    def clean(self):
        data=super().clean()
        if data.get('kind')=='template':
            if not data.get('subject'): self.add_error('subject','An email subject is required.')
            try: data['body']=validate_template(data.get('body',''))
            except ValidationError as e: self.add_error('body',e)
        elif data.get('kind')=='lesson':
            data['body']=sanitize_content(data.get('body',''))
            try: data['questions']=validate_questions(data.get('questions',[]))
            except ValidationError as e: self.add_error('questions',e)
        return data

class CampaignForm(forms.ModelForm):
    participants=forms.ModelMultipleChoiceField(queryset=Membership.objects.none(),widget=forms.CheckboxSelectMultiple)
    class Meta:
        model=Campaign
        fields=['name','objective','template','lesson','starts_at','ends_at','all_day','window_start','window_end','authorized','authorization_note']
        widgets={'starts_at':forms.DateTimeInput(attrs={'type':'datetime-local'},format='%Y-%m-%dT%H:%M'),'ends_at':forms.DateTimeInput(attrs={'type':'datetime-local'},format='%Y-%m-%dT%H:%M'),'window_start':forms.TimeInput(attrs={'type':'time'}),'window_end':forms.TimeInput(attrs={'type':'time'}),'authorization_note':forms.Textarea(attrs={'rows':3})}
    def __init__(self,*args,org,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['template'].queryset=visible_content(org,'template').filter(status='published')
        self.fields['lesson'].queryset=visible_content(org,'lesson').filter(status='published')
        self.fields['participants'].queryset=Membership.objects.filter(organization=org,active=True,pending=False).select_related('user','department')
    def clean(self):
        data=super().clean()
        if data.get('ends_at') and data.get('starts_at') and (data['ends_at']<=data['starts_at'] or data['ends_at']<=timezone.now()): self.add_error('ends_at','End time must follow the start time and be in the future.')
        if data.get('ends_at') and data.get('starts_at') and (data['ends_at']-data['starts_at']).days>30: self.add_error('ends_at','Campaigns may run for at most 30 days.')
        if not data.get('all_day') and data.get('window_start') and data.get('window_end') and data['window_start']>=data['window_end']: self.add_error('window_end','End must follow start. Overnight windows are not supported.')
        if not data.get('authorized'): self.add_error('authorized','Confirm recorded company authorization.')
        return data

class AssignmentForm(forms.Form):
    lesson=forms.ModelChoiceField(queryset=Content.objects.none())
    members=forms.ModelMultipleChoiceField(queryset=Membership.objects.none(),widget=forms.CheckboxSelectMultiple)
    def __init__(self,*args,org,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['lesson'].queryset=visible_content(org,'lesson').filter(status='published')
        self.fields['members'].queryset=Membership.objects.filter(organization=org,active=True,pending=False).select_related('user')

class ReportForm(forms.ModelForm):
    class Meta: model=Report;fields=['subject','reason','message'];widgets={'message':forms.Textarea(attrs={'rows':8})}
    def clean_message(self):
        text=self.cleaned_data['message']
        if len(text)>20000: raise ValidationError('Limit message evidence to 20,000 characters.')
        return text

class ReportReviewForm(forms.ModelForm):
    comment=forms.CharField(widget=forms.Textarea(attrs={'rows':3}),max_length=3000)
    class Meta: model=Report;fields=['status','classification']

class PaymentForm(forms.Form):
    amount=forms.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0.01'))
    reference=forms.CharField(max_length=120)
    note=forms.CharField(max_length=300,widget=forms.Textarea(attrs={'rows':3}))

class InstallmentForm(forms.Form):
    first_date=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    second_amount=forms.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0.01'))
    second_date=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    third_amount=forms.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0.01'))
    third_date=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    tax_note=forms.CharField(max_length=200,initial='Tax information not configured. Not a tax invoice.')
    def clean(self):
        d=super().clean()
        if d.get('second_amount') is not None and d.get('third_amount') is not None and d['second_amount']+d['third_amount']!=Decimal('149999'): raise ValidationError('The final two installments must total PKR 149,999.')
        if all(d.get(x) for x in ['first_date','second_date','third_date']) and not d['first_date']<=d['second_date']<=d['third_date']: raise ValidationError('Due dates must be in chronological order.')
        return d

class ReportFilter(forms.Form):
    campaign=forms.UUIDField(required=False)
    department=forms.CharField(max_length=80,required=False)
    from_date=forms.DateField(required=False,widget=forms.DateInput(attrs={'type':'date'}))
    to_date=forms.DateField(required=False,widget=forms.DateInput(attrs={'type':'date'}))
    status=forms.ChoiceField(required=False,choices=[('','All learning'),('complete','Complete'),('pending','Pending'),('overdue','Overdue')])
