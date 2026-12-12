from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend
from django.core.exceptions import ImproperlyConfigured
class SafeEmailBackend(EmailBackend):
    def send_messages(self,messages):
        if settings.PUBLIC_DEMO_MODE:
            raise ImproperlyConfigured('Email delivery is disabled in public demo mode.')
        if settings.EMAIL_TRANSPORT=='mailpit':
            if self.host not in ('localhost','127.0.0.1') or self.port!=1025 or settings.EXTERNAL_EMAIL_ENABLED:
                raise ImproperlyConfigured('External mail is disabled in local mode.')
        elif not settings.EXTERNAL_EMAIL_ENABLED or settings.APP_ENV not in ('staging','production'):
            raise ImproperlyConfigured('External email is not authorized.')
        return super().send_messages(messages)
