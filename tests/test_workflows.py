import json,secrets,time,uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import pyotp
from django.conf import settings
from django.core.exceptions import ValidationError,PermissionDenied,ImproperlyConfigured
from django.db import transaction,close_old_connections
from django.test import TestCase,TransactionTestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from guard.models import *
from guard.services import *
from guard.worker import prepare_campaign,run_one,claim_job,recover_leases,deliver,maintenance

FAST=['django.contrib.auth.hashers.MD5PasswordHasher']

def fixtures():
    plan=Plan.objects.create(name='Test plan',seats=10)
    orgs=[];members=[]
    for suffix in ('a','b'):
        org=Organization.objects.create(name='Company '+suffix,slug='company-'+suffix,demo=True)
        Subscription.objects.create(organization=org,plan=plan,valid_until=timezone.now()+timedelta(days=30))
        Domain.objects.create(organization=org,name=suffix+'.example',challenge='test',expires_at=timezone.now()+timedelta(days=7))
        dd=Department.objects.create(organization=org,name='Finance')
        team=[]
        for role in ('admin','manager','employee'):
            u=User.objects.create_user(username=suffix+'-'+role,email=role+'@'+suffix+'.example',password='LongTestPassword!42')
            team.append(Membership.objects.create(organization=org,user=u,department=dd,role=role))
        orgs.append(org);members.append(team)
    lesson=Content.objects.create(kind='lesson',title='Example training',status='published',body='<p>Safe training.</p>',questions=[{'question':f'Question {i}','options':['Safe','Unsafe'],'correct':0,'explanation':'Choose the safe action.'} for i in range(5)])
    template=Content.objects.create(kind='template',title='Test notice',subject='Notice',body='<p>Hello {{ first_name }}</p><a href="{{ simulation_link }}">Review</a><a href="{{ report_link }}">Report</a>',status='published',explanation='Verify through an independent channel.')
    return orgs,members,lesson,template

@override_settings(PASSWORD_HASHERS=FAST)
class Workflows(TestCase):
    def setUp(self):
        self.orgs,self.members,self.lesson,self.template=fixtures()
        self.org=self.orgs[0];self.admin,self.manager,self.employee=self.members[0]
        self.client.force_login(self.admin.user)
    def campaign(self):
        c=Campaign.objects.create(organization=self.org,name='Test',template=self.template,lesson=self.lesson,created_by=self.admin.user,authorized=True,authorization_note='Authorized fictional test participants',starts_at=timezone.now()-timedelta(minutes=1),ends_at=timezone.now()+timedelta(days=2))
        Participant.objects.create(organization=self.org,campaign=c,membership=self.employee,email=self.employee.user.email,display_name='Employee',department_name='Finance')
        return c
    def launch(self):
        c=self.campaign()
        for action in ('submit','approve','schedule'):campaign_action(c,self.admin.user,action)
        prepare_campaign(Job.objects.get(key=f'campaign:{c.pk}'))
        c.refresh_from_db();return c
    def test_csv_preserves_zero(self):
        self.assertEqual(csv_safe(0),'0')
    def test_approval_workflow_setting(self):
        self.org.approval_required=False;self.org.save()
        c=campaign_action(self.campaign(),self.manager.user,'submit')
        self.assertEqual(c.status,'approved');self.assertEqual(c.approved_by,self.manager.user)
    def test_send_rechecks_configuration(self):
        c=self.launch();c.name='Changed after approval';c.save()
        msg=c.participants.first().outbox;job=Job.objects.get(key=f'send:{msg.participant_id}')
        deliver(job);msg.refresh_from_db();self.assertEqual(msg.state,'skipped')
    def test_saved_report_restores_columns(self):
        saved=SavedReport.objects.create(organization=self.org,name='Short',columns=['name','accepted'])
        response=self.client.get(reverse('reports',args=[self.org.slug]),{'saved':str(saved.pk),'format':'csv'})
        self.assertTrue(response.content.decode().startswith('name,accepted'))
    def test_anonymization_preserves_other_company_identity(self):
        from django.core.management import call_command
        Membership.objects.create(organization=self.orgs[1],user=self.employee.user)
        email=self.employee.user.email
        self.employee.active=False;self.employee.deactivated_at=timezone.now()-timedelta(days=100);self.employee.save()
        call_command('anonymize_inactive',self.org.slug,apply=True,reason='Verified retention policy request')
        self.employee.refresh_from_db();self.assertIsNotNone(self.employee.anonymized_at)
        self.assertEqual(User.objects.get(email=email).memberships.count(),1)
    def test_token_privacy_header_retains_csrf_origin(self):
        c=self.launch();response=self.client.get(self.token(c))
        self.assertEqual(response['Referrer-Policy'],'strict-origin')
    def test_log_redaction(self):
        import logging
        from guard.middleware import RedactTokens
        record=logging.LogRecord('test',20,'',0,'GET /s/secret-value/ and /invite/secret-token/',(),None)
        RedactTokens().filter(record)
        self.assertNotIn('secret',record.getMessage());self.assertIn('[redacted]',record.getMessage())
    def test_invalid_filter_is_not_server_error(self):
        self.assertEqual(self.client.get(reverse('employees',args=[self.org.slug]),{'department':'invalid'}).status_code,404)
    def test_staff_import_rolls_back_at_seat_limit(self):
        plan=self.org.subscription.plan;plan.seats=4;plan.save()
        session=self.client.session;session['import_preview']={'org':str(self.org.pk),'rows':[{'name':'One','email':'one@a.example','department':'Finance'},{'name':'Two','email':'two@a.example','department':'Finance'}]};session.save()
        response=self.client.post(reverse('employee_import',args=[self.org.slug]),{'confirm':'1'})
        self.assertEqual(response.status_code,200);self.assertEqual(Membership.objects.filter(organization=self.org).count(),3)
        self.assertFalse(User.objects.filter(email='one@a.example').exists())
    def test_member_form_rejects_foreign_department(self):
        response=self.client.post(reverse('employee_invite',args=[self.org.slug]),{'name':'Injected','email':'new@a.example','role':'employee','department':str(self.members[1][0].department_id),'custom':'{}'})
        self.assertEqual(response.status_code,200);self.assertFalse(User.objects.filter(email='new@a.example').exists())
    def test_invitation_acceptance_single_use(self):
        member=invite_member(self.org,self.admin.user,'new@a.example','New')
        msg=Outbox.objects.get(recipient='new@a.example');import re
        url=re.search(r'/invite/[^/]+/',msg.text).group(0);self.client.logout()
        response=self.client.post(url,{'new_password1':'A-new-password-4821!','new_password2':'A-new-password-4821!'})
        self.assertEqual(response.status_code,302);member.refresh_from_db();self.assertFalse(member.pending)
        self.assertEqual(self.client.get(url).status_code,404)
    def test_last_company_admin_cannot_be_removed(self):
        response=self.client.post(reverse('employee_edit',args=[self.org.slug,self.admin.pk]),{'role':'employee','custom':'{}'})
        self.assertEqual(response.status_code,200);self.admin.refresh_from_db();self.assertTrue(self.admin.active);self.assertEqual(self.admin.role,'admin')
    def test_report_review_is_scoped_and_visible_to_owner(self):
        report=Report.objects.create(organization=self.org,submitted_by=self.employee,subject='Suspicious',reason='Unexpected',message='Evidence')
        self.client.force_login(self.manager.user)
        response=self.client.post(reverse('report_detail',args=[self.org.slug,report.pk]),{'status':'resolved','classification':'suspicious','comment':'Reviewed. Please delete it.'})
        self.assertEqual(response.status_code,302);report.refresh_from_db();self.assertEqual(report.status,'resolved')
        self.client.force_login(self.employee.user);self.assertContains(self.client.get(reverse('report_detail',args=[self.org.slug,report.pk])),'Please delete it.')
        self.client.force_login(self.members[1][2].user);self.assertEqual(self.client.get(reverse('report_detail',args=[self.orgs[1].slug,report.pk])).status_code,404)
    def test_invoice_download_cannot_cross_company(self):
        item=issue_invoice(self.orgs[1],None,'monthly','2026-09',timezone.now().date(),[{'description':'Support','amount':'7499'}])
        self.assertEqual(self.client.get(reverse('invoice',args=[self.org.slug,item.pk]),{'format':'pdf'}).status_code,404)
    def test_expired_trial_grace_allows_learning_not_sends(self):
        sub=self.org.subscription;sub.valid_until=timezone.now()-timedelta(days=1);sub.save()
        self.assertFalse(sub.can_send());self.assertTrue(sub.permits_learning())
        self.assertEqual(self.client.get(reverse('learning',args=[self.org.slug])).status_code,200)
        with self.assertRaises(ValidationError):invite_member(self.org,self.admin.user,'new@a.example','New')
    def test_content_update_preserves_assigned_version(self):
        original=Content.objects.create(organization=self.org,kind='lesson',title='Original',body='<p>Original</p>',questions=self.lesson.questions,status='published')
        assignment=assign_training(self.org,self.employee,original)
        response=self.client.post(reverse('content_edit',args=[self.org.slug,original.pk]),{'kind':'lesson','title':'Changed','body':'<p>Changed</p>','questions':json.dumps(self.lesson.questions),'difficulty':'introductory','status':'published'})
        self.assertEqual(response.status_code,302);assignment.lesson.refresh_from_db();self.assertEqual(assignment.lesson.title,'Original')
        self.assertTrue(Content.objects.filter(group_id=original.group_id,version=2,title='Changed').exists())
    def test_member_can_be_edited_without_custom_fields(self):
        response=self.client.post(reverse('employee_edit',args=[self.org.slug,self.employee.pk]),{'role':'employee','active':'on','custom':'{}','department':str(self.admin.department_id)})
        self.assertEqual(response.status_code,302)
    def test_tenant_list_and_detail_denied(self):
        for name in ['dashboard','employees','campaigns','learning','reports','billing','settings','inbox','tenant_audit']:
            self.assertEqual(self.client.get(reverse(name,args=[self.orgs[1].slug])).status_code,403,name)
    def test_cross_tenant_member_edit_denied(self):
        foreign=self.members[1][2]
        url=reverse('employee_edit',args=[self.org.slug,foreign.pk])
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(url,{'role':'admin','active':'on','custom':'{}'}).status_code,404)
    def test_employee_role_boundaries(self):
        self.client.force_login(self.employee.user)
        for name in ['employees','campaigns','reports','billing','settings']:
            self.assertEqual(self.client.get(reverse(name,args=[self.org.slug])).status_code,403)
        self.assertEqual(self.client.get(reverse('platform')).status_code,403)
    def test_inactive_membership_denied(self):
        self.admin.active=False;self.admin.save()
        self.assertEqual(self.client.get(reverse('dashboard',args=[self.org.slug])).status_code,403)
    def test_manager_cannot_approve(self):
        c=self.campaign();campaign_action(c,self.manager.user,'submit')
        with self.assertRaises(PermissionDenied):campaign_action(c,self.manager.user,'approve')
    def test_approval_digest_prevents_mutation(self):
        c=self.campaign();campaign_action(c,self.admin.user,'submit');campaign_action(c,self.admin.user,'approve')
        c.refresh_from_db();c.name='Altered';c.save()
        with self.assertRaises(ValidationError):campaign_action(c,self.admin.user,'schedule')
    def test_unapproved_campaign_cannot_schedule(self):
        with self.assertRaises(ValidationError):campaign_action(self.campaign(),self.admin.user,'schedule')
    def test_campaign_worker_preparation_idempotent(self):
        c=self.launch();job=Job.objects.get(key=f'campaign:{c.pk}');prepare_campaign(job)
        self.assertEqual(Outbox.objects.filter(participant__campaign=c).count(),1)
        self.assertEqual(Job.objects.filter(key__startswith='send:').count(),1)
    def token(self,c,purpose='interact'):
        msg=c.participants.first().outbox
        import re,html
        links=re.findall(r'href="([^"]+)"',msg.html)
        return links[0 if purpose=='interact' else 1].replace(settings.APP_BASE_URL,'')
    def test_simulation_get_post_and_duplicate_counts(self):
        c=self.launch();url=self.token(c);self.client.logout()
        self.assertEqual(self.client.get(url).status_code,200)
        p=c.participants.first();p.refresh_from_db();self.assertIsNotNone(p.fetched_at);self.assertIsNone(p.interacted_at)
        self.assertEqual(self.client.post(url,{'action':'interact'}).status_code,200)
        self.client.post(url,{'action':'interact'})
        self.assertEqual(Assignment.objects.filter(campaign=c).count(),1)
        self.assertEqual(Event.objects.filter(participant=p,kind='interact').count(),1)
    def test_simulation_report_requires_post(self):
        c=self.launch();url=self.token(c,'report');self.client.logout();self.client.get(url)
        p=c.participants.first();p.refresh_from_db();self.assertIsNone(p.reported_at)
        self.client.post(url,{'action':'report'});p.refresh_from_db();self.assertIsNotNone(p.reported_at)
    def test_simulation_csrf_required(self):
        c=self.launch();url=self.token(c);client=Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(url,{'action':'interact'}).status_code,403)
    def test_cancel_revokes_tokens(self):
        c=self.launch();url=self.token(c);campaign_action(c,self.admin.user,'cancel')
        self.assertEqual(self.client.get(url).status_code,404)
    def test_invalid_token_does_not_authenticate(self):
        self.client.logout();self.assertEqual(self.client.get('/s/not-a-token/').status_code,404)
        self.assertNotIn('_auth_user_id',self.client.session)
    def test_token_wrong_purpose_rejected(self):
        c=self.launch();self.assertEqual(self.client.post(self.token(c,'report'),{'action':'interact'}).status_code,400)
    def test_training_grade_uses_server_answers(self):
        a=assign_training(self.org,self.employee,self.lesson);a.read_at=timezone.now();a.save()
        attempt=grade_assignment(a,self.employee,{str(i):1 for i in range(5)})
        self.assertEqual(attempt.score,0);self.assertFalse(attempt.passed)
        attempt=grade_assignment(a,self.employee,{str(i):0 for i in range(5)})
        self.assertTrue(attempt.passed);a.refresh_from_db();self.assertIsNotNone(a.completed_at)
    def test_assignment_idempotency(self):
        a=assign_training(self.org,self.employee,self.lesson)
        self.assertEqual(a.pk,assign_training(self.org,self.employee,self.lesson).pk)
    def test_foreign_training_relationship_rejected(self):
        with self.assertRaises(ValidationError):assign_training(self.org,self.members[1][2],self.lesson)
    def test_certificate_restricted_and_requires_completion(self):
        a=assign_training(self.org,self.employee,self.lesson)
        self.assertEqual(self.client.get(reverse('certificate',args=[self.org.slug,a.pk])).status_code,404)
        a.read_at=timezone.now();a.save();grade_assignment(a,self.employee,{str(i):0 for i in range(5)})
        response=self.client.get(reverse('certificate',args=[self.org.slug,a.pk]));self.assertTrue(response.content.startswith(b'%PDF'))
        self.client.force_login(self.members[1][0].user)
        self.assertEqual(self.client.get(reverse('certificate',args=[self.orgs[1].slug,a.pk])).status_code,404)
    def test_private_content_is_not_visible(self):
        private=Content.objects.create(organization=self.orgs[1],kind='lesson',title='Secret',body='Private',status='published')
        self.assertFalse(visible_content(self.org).filter(pk=private.pk).exists())
        self.assertEqual(self.client.get(reverse('content_preview',args=[self.org.slug,private.pk])).status_code,404)
    def test_safe_template_validation(self):
        for body in ['<script>alert(1)</script>{{ simulation_link }}','<a href="https://elsewhere.example">{{ simulation_link }}</a>','{% debug %}{{ simulation_link }}','{{ password }} {{ simulation_link }}']:
            with self.assertRaises(ValidationError):validate_template(body)
    def test_csv_formula_protection(self):
        for value in ['=1+1','+CMD','-1','@SUM(A1)','\t=1','  =1']:
            self.assertTrue(csv_safe(value).startswith("'"))
    def test_metrics_exclude_unknown_and_zero_denominator(self):
        c=self.launch();p=c.participants.first();p.interacted_at=timezone.now();p.save();msg=p.outbox;msg.state='unknown';msg.save()
        row=report_rows(self.org,{})[0];self.assertEqual(row['interaction_rate'],'N/A');self.assertEqual(row['interactions'],0);self.assertEqual(row['unknown'],1)
        msg.state='accepted';msg.save();self.assertEqual(report_rows(self.org,{})[0]['interaction_rate'],'100.0%')
    def test_invoice_idempotency_and_reversal(self):
        invoice=issue_invoice(self.org,self.admin.user,'monthly','2026-09',timezone.now().date(),[{'description':'Monthly','amount':'7499'}])
        self.assertEqual(invoice.pk,issue_invoice(self.org,self.admin.user,'monthly','2026-09',timezone.now().date(),[{'description':'Changed','amount':'1'}]).pk)
        p=record_payment(invoice,self.admin.user,Decimal('7499'),'TEST','Reconciled locally')
        self.assertEqual(invoice.balance,0)
        record_payment(invoice,self.admin.user,Decimal('0'),'REV','Correct test error',p)
        self.assertEqual(invoice.balance,Decimal('7499'))
        with self.assertRaises(ValidationError):record_payment(invoice,self.admin.user,Decimal('0'),'REV','Duplicate',p)
    def test_installment_total_validation(self):
        from guard.forms import InstallmentForm
        f=InstallmentForm({'first_date':'2026-09-26','second_amount':'75000','second_date':'2026-10-01','third_amount':'75000','third_date':'2026-10-10','tax_note':'Unconfigured'})
        self.assertFalse(f.is_valid())
    def test_suspended_sending_pauses(self):
        c=self.launch();self.org.subscription.state='suspended';self.org.subscription.save()
        job=Job.objects.get(key='send:'+str(c.participants.first().pk))
        from guard.worker import Deferred
        with self.assertRaises(Deferred):deliver(job)
        self.assertEqual(c.participants.first().outbox.state,'pending')
    def test_seat_limit(self):
        plan=self.org.subscription.plan;plan.seats=3;plan.save()
        with self.assertRaises(ValidationError):invite_member(self.org,self.admin.user,'new@a.example','New Person')
    def test_invite_does_not_overwrite_existing_user_password(self):
        user=User.objects.create_user(username='existing',email='new@a.example',password='AnExistingPassword!')
        invite_member(self.org,self.admin.user,user.email,'Existing');user.refresh_from_db()
        self.assertTrue(user.check_password('AnExistingPassword!'))
    def test_custom_fields_typed_validation(self):
        CustomField.objects.create(organization=self.org,key='join-date',label='Join date',kind='date',required=True)
        with self.assertRaises(ValidationError):validate_custom(self.org,{'join-date':'not a date'})
        self.assertEqual(validate_custom(self.org,{'join-date':'2026-09-26'})['join-date'],'2026-09-26')
    def test_login_rate_limit(self):
        self.client.logout()
        for i in range(9):response=self.client.post('/login/',{'email':'admin@a.example','password':'wrong'})
        self.assertContains(response,'Too many attempts')
    def test_mfa_replay_rejected(self):
        secret=pyotp.random_base32();u=self.admin.user;u.mfa_secret=encrypt(secret);u.save()
        code=pyotp.TOTP(secret).now();response=self.client.post('/account/mfa/verify/',{'code':code});self.assertEqual(response.status_code,302)
        self.assertContains(self.client.post('/account/mfa/verify/',{'code':code}),'already used')
    def test_recovery_code_single_use(self):
        user=self.admin.user;user.mfa_secret=encrypt(pyotp.random_base32());user.recovery_hashes=[make_password('recovery-test')];user.save()
        self.assertEqual(self.client.post('/account/mfa/verify/',{'code':'recovery-test'}).status_code,302)
        self.assertContains(self.client.post('/account/mfa/verify/',{'code':'recovery-test'}),'already used')
    def test_reports_no_cross_tenant_export(self):
        c=self.launch();response=self.client.get(reverse('reports',args=[self.orgs[1].slug])+'?format=csv');self.assertEqual(response.status_code,403)
    def test_state_changing_login_csrf(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post('/login/',{'email':'admin@a.example','password':'anything'}).status_code,403)
    def test_local_mail_backend_refuses_remote_host(self):
        from guard.mail import SafeEmailBackend
        from django.core.mail import EmailMessage
        with self.assertRaises(ImproperlyConfigured):SafeEmailBackend(host='remote.example',port=587).send_messages([EmailMessage('Test','Test',to=['a@example.test'])])
    def test_failed_connection_is_retryable(self):
        c=self.launch();job=Job.objects.get(key='send:'+str(c.participants.first().pk))
        with patch('django.core.mail.get_connection') as getter:
            getter.return_value.open.side_effect=ConnectionRefusedError()
            with self.assertRaises(ConnectionError):deliver(job)
        self.assertEqual(c.participants.first().outbox.state,'pending')
    def test_post_send_uncertainty_not_retried(self):
        c=self.launch();job=Job.objects.get(key='send:'+str(c.participants.first().pk))
        with patch('django.core.mail.get_connection') as getter:
            getter.return_value.send_messages.side_effect=OSError('Disconnected')
            deliver(job)
        self.assertEqual(c.participants.first().outbox.state,'unknown')
    def test_lease_recovery_marks_inflight_unknown(self):
        c=self.launch();job=Job.objects.get(key='send:'+str(c.participants.first().pk));job.status='running';job.lease_until=timezone.now()-timedelta(seconds=1);job.save()
        msg=c.participants.first().outbox;msg.state='sending';msg.save();recover_leases();msg.refresh_from_db();job.refresh_from_db();self.assertEqual(msg.state,'unknown');self.assertEqual(job.status,'done')

@override_settings(PASSWORD_HASHERS=FAST)
class WorkerConcurrency(TransactionTestCase):
    reset_sequences=True
    def test_two_workers_claim_distinct_jobs(self):
        from concurrent.futures import ThreadPoolExecutor
        orgs,members,lesson,template=fixtures()
        for i in range(2):Job.objects.create(organization=orgs[0],kind='mail',key='concurrent'+str(i))
        def claim():
            close_old_connections()
            try:return str(claim_job().pk)
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:ids=list(pool.map(lambda _:claim(),range(2)))
        self.assertEqual(len(set(ids)),2)
