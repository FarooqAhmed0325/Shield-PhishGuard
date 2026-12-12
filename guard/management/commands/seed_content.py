from django.core.management.base import BaseCommand
from django.db import transaction
from guard.models import Content
from guard.seed_content import LESSONS,SCENARIOS
class Command(BaseCommand):
    help="Install original global learning and simulation content without demo identities."
    @transaction.atomic
    def handle(self,*args,**options):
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
        self.stdout.write("Original global content is ready; existing versions were left unchanged.")
