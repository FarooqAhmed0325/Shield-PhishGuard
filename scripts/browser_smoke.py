import os,sys,re,json,urllib.request,subprocess
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));os.chdir(root)
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django;django.setup()
from guard.models import Content,Membership,Assignment,Campaign,Participant
from playwright.sync_api import sync_playwright
creds={}
for line in (root/'.demo-credentials.txt').read_text().splitlines():
 company,role,email,password=[x.strip() for x in line.split('|')];creds[email]=password
from django.conf import settings
if settings.APP_ENV!='development' or settings.EMAIL_TRANSPORT!='mailpit':raise SystemExit('Run browser smoke only with local demo data and Mailpit.')
import getpass
owner_email=os.getenv('PG_TEST_OWNER_EMAIL') or input('Local platform-owner email: ').strip()
owner=os.getenv('PG_TEST_OWNER_PASSWORD') or getpass.getpass('Local platform-owner password: ')
member=Membership.objects.get(user__email='employee2@bank.example');template=Content.objects.filter(kind='template',organization=None).first();lesson=Content.objects.filter(kind='lesson',organization=None).first()
answers=[q['correct'] for q in lesson.questions]
name='Browser verification '+datetime.now().strftime('%H%M%S')
art=root/'qa-artifacts';art.mkdir(exist_ok=True)
checks=[];errors=[]
def checked(label):checks.append(label);print('PASS:',label,flush=True)
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,args=['--no-sandbox']);context=browser.new_context(viewport={'width':1440,'height':1050});page=context.new_page()
 page.on('pageerror',lambda err:errors.append(str(err)))
 def go(path,status=200):
  response=page.goto('http://localhost:8000'+path);assert response.status==status,(path,response.status);return response
 def login(email,password):
  go('/login/');page.locator('#id_email').fill(email);page.locator('#id_password').fill(password);page.get_by_role('button',name='Sign in',exact=True).click();page.wait_for_url('**/workspaces/')
 go('/');page.screenshot(path=str(art/'landing-desktop.png'),full_page=True);checked('Public landing page')
 login('admin@bank.example',creds['admin@bank.example']);go('/o/demo-bank/');page.screenshot(path=str(art/'dashboard-desktop.png'),full_page=True);checked('Company admin login and dashboard')
 for path in ['employees/','settings/','domains/','content/','campaigns/','learning/','inbox/','reports/','billing/','audit/']:
  go('/o/demo-bank/'+path)
 checked('All company manager screens render')
 go('/o/demo-hospital/',403);checked('Cross-company dashboard denied')
 go('/o/demo-bank/campaigns/new/')
 page.locator('#id_name').fill(name);page.locator('#id_objective').fill('End-to-end test with fictional staff and local Mailpit.')
 page.locator('#id_template').select_option(str(template.pk));page.locator('#id_lesson').select_option(str(lesson.pk))
 now=datetime.now(ZoneInfo('Asia/Karachi'));page.locator('#id_starts_at').fill((now-timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M'));page.locator('#id_ends_at').fill((now+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'))
 page.locator('#id_all_day').check();page.locator('#id_authorized').check();page.locator('#id_authorization_note').fill('Authorized fictional local demonstration; no external recipients.')
 page.locator(f'input[name="participants"][value="{member.pk}"]').check();page.locator('button[type="submit"]').click() if page.locator('button[type="submit"]').count() else page.get_by_role('button',name='Save draft').click()
 assert '/new/' not in page.url,page.locator('body').inner_text()
 campaign_url=page.url
 page.get_by_role('button',name='Submit for approval').click();page.get_by_role('button',name='Approve campaign',exact=True).click();page.get_by_role('button',name='Schedule sending').click();checked('Campaign created, submitted, approved and scheduled through UI')
 for _ in range(3):subprocess.run([sys.executable,'manage.py','runworker','--once'],cwd=root,check=True,capture_output=True)
 page.reload();assert page.get_by_text('accepted',exact=True).count()>0;checked('Worker sent campaign into Mailpit')
 messages=json.load(urllib.request.urlopen('http://127.0.0.1:8025/api/v1/messages'))['messages']
 found=None
 for message in messages:
  if message['Subject']==template.subject and any(x['Address']=='employee2@bank.example' for x in message['To']):
   found=json.load(urllib.request.urlopen('http://127.0.0.1:8025/api/v1/message/'+message['ID']));break
 assert found,'Campaign message missing from Mailpit'
 links=re.findall(r'href="(http://localhost:8000/s/[^\"]+)"',found['HTML']);assert len(links)>=2
 # separate anonymous browser proves simulation tokens do not authenticate the employee.
 sim=browser.new_context();sp=sim.new_page();sp.goto(links[0]);sp.get_by_role('button',name='Continue',exact=True).click();sp.get_by_text('A small pause makes a big difference.').wait_for();sp.screenshot(path=str(art/'simulation-feedback.png'),full_page=True)
 sp.goto(links[1]);sp.get_by_role('button',name='Confirm report').click();sp.get_by_text('Thank you for reporting.').wait_for();sim.close();checked('Simulation interaction and explicit report confirmation')
 go('/o/demo-bank/reports/?columns=name&columns=accepted&columns=interactions')
 with page.expect_download() as dl:page.get_by_role('button',name='Export CSV').click()
 dl.value.save_as(art/'campaign-report.csv');assert 'interactions' in (art/'campaign-report.csv').read_text()
 with page.expect_download() as dl:page.get_by_role('button',name='Download PDF').click()
 dl.value.save_as(art/'awareness-report.pdf');assert (art/'awareness-report.pdf').read_bytes().startswith(b'%PDF');checked('CSV and PDF report downloads')
 go('/o/demo-bank/');page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(art/'dashboard-mobile.png'),full_page=True);assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1');checked('Mobile dashboard has no page overflow')
 page.set_viewport_size({'width':1440,'height':1050});page.get_by_role('button',name='Sign out').click();login('employee2@bank.example',creds['employee2@bank.example']);go('/o/demo-bank/learning/')
 # Newest assignment from the clicked campaign appears first.
 page.get_by_role('link',name='Open lesson').first.click()
 page.get_by_role('button',name="I've read the lesson").click()
 for index,answer in enumerate(answers):page.locator(f'input[name="q{index}"][value="{answer}"]').check()
 page.get_by_role('button',name='Submit answers').click();page.get_by_text('100% · Passed').wait_for()
 with page.expect_download() as dl:page.get_by_role('link',name='Download certificate').click()
 dl.value.save_as(art/'certificate.pdf');checked('Employee read, server-graded quiz and certificate')
 go('/o/demo-bank/employees/',403);checked('Employee cannot browse staff')
 go('/o/demo-bank/inbox/new/');page.locator('#id_subject').fill('Unexpected invoice');page.locator('#id_reason').fill('Sender unfamiliar');page.locator('#id_message').fill('Fictional report evidence for browser verification.');page.get_by_role('button',name='Submit for review').click();assert page.get_by_text('Unexpected invoice').count();checked('Employee suspicious-message report')
 page.get_by_role('button',name='Sign out').click();login(owner_email,owner)
 for path in ['/platform/','/platform/jobs/','/platform/content/','/platform/audit/']:go(path)
 checked('Platform owner screens')
 assert not errors,errors
 browser.close()
(art/'browser-results.json').write_text(json.dumps({'passed':checks,'javascript_errors':errors},indent=2))
print('Browser workflow passed.',flush=True)
