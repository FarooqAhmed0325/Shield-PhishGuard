import secrets,uuid,os
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from guard.models import *
from guard.services import audit,assign_training,grade_assignment,campaign_action
from guard.seed_content import LESSONS,SCENARIOS
class Command(BaseCommand):
    help='Create isolated fictional workspaces and offline learning content. Development only.'
    @transaction.atomic
    def handle(self,*args,**options):
        if not settings.PUBLIC_DEMO_MODE and (settings.APP_ENV!='development' or settings.EMAIL_TRANSPORT!='mailpit'):
            raise CommandError('Demo seeding is allowed only in development with Mailpit or public demo mode.')
        plan,_=Plan.objects.get_or_create(name='Standard demonstration limits')
        lessons=[];templates=[]
        for index,(category,title,body,questions) in enumerate(LESSONS):
            qlist=[]
            for i,(question,answers) in enumerate(questions):
                offset=i%len(answers);rotated=answers[offset:]+answers[:offset]
                qlist.append({'question':question,'options':rotated,'correct':rotated.index(answers[0]),'explanation':answers[0]+'. This follows the practical habits taught in the lesson.'})
            lesson,_=Content.objects.get_or_create(organization=None,kind='lesson',title=title,version=1,defaults={'category':category,'body':body,'explanation':category+' awareness with practical examples and a five-question knowledge check.','questions':qlist,'status':'published'})
            lessons.append(lesson)
        for title,category,subject,explanation in SCENARIOS:
            body='<p>Hello {{ first_name }},</p><p>A '+title.lower()+' for {{ company_name }} is ready to review.</p><p><a href="{{ simulation_link }}">Review the notice</a></p><p>If this message looks unexpected, <a href="{{ report_link }}">report it for review</a>.</p><p>{{ company_name }} staff notice</p>'
            template,_=Content.objects.get_or_create(organization=None,kind='template',title=title,version=1,defaults={'category':category,'subject':subject,'body':body,'explanation':explanation,'status':'published'})
            templates.append(template)
        credentials=[]
        for slug,name,industry,domain in [('demo-bank','Demo Bank','Banking','bank.example'),('demo-hospital','Demo Hospital','Healthcare','hospital.example')]:
            existing=Organization.objects.filter(slug=slug).first()
            if existing:
                if not existing.demo:raise CommandError('A non-demo workspace uses a reserved demo slug. No changes made.')
                self.stdout.write(name+' already exists; its data and passwords were not changed.');continue
            org=Organization.objects.create(name=name,slug=slug,industry=industry,demo=True)
            Subscription.objects.create(organization=org,plan=plan,valid_until=timezone.now()+timedelta(days=30))
            Domain.objects.create(organization=org,name=domain,challenge='development-only',expires_at=timezone.now()+timedelta(days=7))
            depts=[Department.objects.create(organization=org,name=n) for n in ['Administration','Finance','Operations']]
            members=[]
            for idx,(prefix,role) in enumerate([('admin','admin'),('security','manager')]+[(f'employee{i}','employee') for i in range(1,6)]):
                email=prefix+'@'+domain
                if User.objects.filter(email=email).exists():raise CommandError('A demo email already exists outside this seed. No account overwritten.')
                password=secrets.token_urlsafe(16)
                user=User(username='demo_'+uuid.uuid4().hex,email=email,first_name=prefix.title().replace('Employee','Employee '));user.set_password(password);user.save()
                m=Membership.objects.create(organization=org,user=user,role=role,department=depts[idx%3]);members.append(m)
                credentials.append(f'{name} | {role} | {email} | {password}')
            for member in members[2:]:assign_training(org,member,lessons[0])
            c=Campaign.objects.create(organization=org,name='Demo · Account notice exercise',objective='Practice recognizing an unexpected notice.',template=templates[0],lesson=lessons[0],created_by=members[0].user,authorized=True,authorization_note='Fictional development staff only; local Mailpit capture.',starts_at=timezone.now()+timedelta(days=1),ends_at=timezone.now()+timedelta(days=8))
            for m in members[2:]:Participant.objects.create(organization=org,campaign=c,membership=m,email=m.user.email,display_name=m.user.get_full_name(),department_name=m.department.name)
            campaign_action(c,members[0].user,'submit');campaign_action(c,members[0].user,'approve')
            if not settings.PUBLIC_DEMO_MODE:campaign_action(c,members[0].user,'schedule')
            draft=Campaign.objects.create(organization=org,name='Demo draft · Document share',objective='Edit and approve this local practice campaign.',template=templates[1],lesson=lessons[1],created_by=members[0].user,authorized=True,authorization_note='Fictional development participants only.',starts_at=timezone.now()+timedelta(hours=1),ends_at=timezone.now()+timedelta(days=3))
            for m in members[2:]:Participant.objects.create(organization=org,campaign=draft,membership=m,email=m.user.email,display_name=m.user.get_full_name(),department_name=m.department.name)
            history=Campaign.objects.create(organization=org,name='Demo fixture · Reporting practice',objective='Illustrative historical fixture, not a live test result.',template=templates[5],lesson=lessons[5],created_by=members[0].user,authorized=True,authorization_note='Fictional historical seed fixture.',starts_at=timezone.now()-timedelta(days=9),ends_at=timezone.now()-timedelta(days=2),status='completed',scheduled_at=timezone.now()-timedelta(days=9))
            for idx,m in enumerate(members[2:]):
                p=Participant.objects.create(organization=org,campaign=history,membership=m,email=m.user.email,display_name=m.user.get_full_name(),department_name=m.department.name,fetched_at=timezone.now()-timedelta(days=8) if idx<3 else None,interacted_at=timezone.now()-timedelta(days=8) if idx==0 else None,reported_at=timezone.now()-timedelta(days=8) if idx==1 else None)
                if not settings.PUBLIC_DEMO_MODE:
                    Outbox.objects.create(organization=org,participant=p,recipient=m.user.email,subject='Demo fixture',text='Historical demonstration record. No message was sent.',message_id=f'<fixture-{p.pk}@phishguard.local>',state='accepted',is_campaign=True,accepted_at=timezone.now()-timedelta(days=9),detail='Demo fixture, not an observed SMTP outcome.')
            a=assign_training(org,members[2],lessons[5],history);a.read_at=timezone.now();a.save();grade_assignment(a,members[2],{str(i):q['correct'] for i,q in enumerate(a.lesson.questions)})
            audit(org,None,'demo.created','All historical values are labeled fictional fixtures.')
        if credentials and not settings.PUBLIC_DEMO_MODE:
            path=Path(settings.BASE_DIR)/'.demo-credentials.txt'
            with path.open('a',encoding='utf-8') as f:f.write('\n'.join(credentials)+'\n')
            try:os.chmod(path,0o600)
            except OSError:pass
            self.stdout.write(self.style.SUCCESS('Demo ready. Generated credentials are in .demo-credentials.txt in the project folder. Keep that file private.'))
        elif not settings.PUBLIC_DEMO_MODE:self.stdout.write('No new demo credentials were generated.')
