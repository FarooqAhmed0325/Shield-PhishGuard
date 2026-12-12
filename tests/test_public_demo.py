from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command, CommandError
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import get_connection, send_mail
from django.db import OperationalError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from unittest.mock import patch

from guard.models import Heartbeat, Job, Membership, Organization, Outbox, User


DEMO_EMAIL = 'manager@demo.invalid'
DEMO_PASSWORD = 'LimitedDemoPassphrase!2026'


@override_settings(
    PUBLIC_DEMO_MODE=True,
    DEMO_LOGIN_EMAIL=DEMO_EMAIL,
    DEMO_LOGIN_PASSWORD=DEMO_PASSWORD,
    EMAIL_TRANSPORT='disabled',
    EXTERNAL_EMAIL_ENABLED=False,
)
class PublicDemoTests(TestCase):
    def test_public_mode_uses_sqlite_whiteNoise_and_secure_cookies(self):
        self.assertEqual(settings.DATABASES['default']['ENGINE'], 'django.db.backends.sqlite3')
        self.assertIn('whitenoise.middleware.WhiteNoiseMiddleware', settings.MIDDLEWARE)
        self.assertEqual(settings.STORAGES['staticfiles']['BACKEND'], 'whitenoise.storage.CompressedManifestStaticFilesStorage')
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)

    def test_collected_static_asset_is_served(self):
        client = Client(HTTP_HOST='demo.onrender.com')
        for path, mime in (('/static/guard/app.css', 'text/css'), ('/static/guard/app.js', 'text/javascript')):
            response = client.get(path, secure=True)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn(mime, response['Content-Type'], path)

    def test_bootstrap_creates_manager_and_is_idempotent_without_jobs_or_email_records(self):
        call_command('bootstrap_public_demo', verbosity=0)
        user = User.objects.get(email=DEMO_EMAIL)
        membership = Membership.objects.get(user=user, organization__slug='demo-bank')
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)
        self.assertEqual(membership.role, 'manager')
        self.assertTrue(membership.organization.demo)
        self.assertTrue(membership.organization.campaign_set.filter(name__startswith='Demo fixture').exists())
        self.assertEqual(User.objects.filter(is_superuser=True).count(), 0)
        self.assertTrue(user.check_password(DEMO_PASSWORD))
        campaign_count = membership.organization.campaign_set.count()
        self.assertEqual(Job.objects.count(), 0)
        self.assertEqual(Outbox.objects.count(), 0)
        user.set_password('ChangedOutsideTheDemo!2026')
        user.save(update_fields=['password'])
        call_command('bootstrap_public_demo', verbosity=0)
        user.refresh_from_db()
        self.assertTrue(user.check_password('ChangedOutsideTheDemo!2026'))
        self.assertFalse(user.check_password(DEMO_PASSWORD))
        self.assertEqual(Organization.objects.filter(demo=True).count(), 2)
        self.assertEqual(membership.organization.campaign_set.count(), campaign_count)

    def test_manager_can_log_in_and_out(self):
        call_command('bootstrap_public_demo', verbosity=0)
        client = Client(HTTP_HOST='demo.onrender.com')
        response = client.post('/login/', {'email': DEMO_EMAIL, 'password': DEMO_PASSWORD}, secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', client.session)
        response = client.post('/logout/', secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('_auth_user_id', client.session)

    def test_manager_can_view_own_workspace_but_not_platform(self):
        call_command('bootstrap_public_demo', verbosity=0)
        user = User.objects.get(email=DEMO_EMAIL)
        client = Client(HTTP_HOST='demo.onrender.com')
        client.force_login(user)
        self.assertEqual(client.get(reverse('dashboard', args=['demo-bank']), secure=True).status_code, 200)
        self.assertEqual(client.get(reverse('platform'), secure=True).status_code, 403)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_mutating_methods_are_rejected_before_views(self):
        call_command('bootstrap_public_demo', verbosity=0)
        user = User.objects.get(email=DEMO_EMAIL)
        client = Client(HTTP_HOST='demo.onrender.com')
        client.force_login(user)
        original_password = user.password
        paths = (
            '/account/', '/o/demo-bank/', '/o/demo-bank/employees/',
            '/o/demo-bank/campaigns/', '/o/demo-bank/employees/invite/',
            '/o/demo-bank/billing/', '/o/demo-bank/reports/',
        )
        for path in paths:
            for method in ('POST', 'PUT', 'PATCH', 'DELETE', 'TRACE'):
                response = client.generic(method, path, data='{}', content_type='application/json', secure=True)
                self.assertEqual(response.status_code, 405, f'{method} {path}')
        user.refresh_from_db()
        self.assertEqual(user.password, original_password)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend')
    def test_email_uses_dummy_backend_and_never_opens_smtp(self):
        connection = get_connection()
        self.assertEqual(connection.__class__.__module__, 'django.core.mail.backends.dummy')
        with patch('django.core.mail.backends.smtp.EmailBackend.send_messages', side_effect=AssertionError('SMTP must not be used')):
            sent = send_mail('Demo', 'No delivery', 'from@example.invalid', ['to@example.invalid'])
        self.assertEqual(sent, 1)
        self.assertFalse(settings.EXTERNAL_EMAIL_ENABLED)
        with override_settings(EMAIL_BACKEND='guard.mail.SafeEmailBackend'):
            with self.assertRaises(ImproperlyConfigured):
                send_mail('Demo', 'No delivery', 'from@example.invalid', ['to@example.invalid'])

    def test_demo_readiness_requires_migrations_but_not_worker(self):
        self.assertFalse(Heartbeat.objects.exists())
        response = Client(HTTP_HOST='demo.onrender.com').get(reverse('readiness'), secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ready'})
        with patch('guard.views.MigrationExecutor.migration_plan', return_value=['pending migration']):
            response = Client(HTTP_HOST='demo.onrender.com').get(reverse('readiness'), secure=True)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'migrations unapplied'})

    def test_demo_readiness_fails_when_database_is_unavailable(self):
        with patch('guard.views.connection.cursor', side_effect=OperationalError('database unavailable')):
            response = Client(HTTP_HOST='demo.onrender.com').get(reverse('readiness'), secure=True)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'unavailable'})

    def test_read_only_gate_is_disabled_outside_public_demo_mode(self):
        user = User.objects.create_user(username='normal-user', email='normal@example.invalid', password=DEMO_PASSWORD)
        client = Client(HTTP_HOST='demo.onrender.com')
        client.force_login(user)
        with override_settings(PUBLIC_DEMO_MODE=False):
            response = client.post('/account/', {}, secure=True)
        self.assertNotEqual(response.status_code, 405)

    def test_worker_command_is_refused(self):
        with self.assertRaises(CommandError):
            call_command('runworker', once=True, verbosity=0)

    def test_public_seeder_requires_public_mode(self):
        with override_settings(PUBLIC_DEMO_MODE=False):
            with self.assertRaises(CommandError):
                call_command('bootstrap_public_demo', verbosity=0)
