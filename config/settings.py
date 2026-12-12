import os, sys
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')
def env_bool(key, default=False):
    return os.getenv(key, str(default)).lower() in ('1','true','yes')
APP_ENV = os.getenv('APP_ENV', 'development')
PRODUCTION = APP_ENV == 'production'
PUBLIC_DEMO_MODE = env_bool('PUBLIC_DEMO_MODE')
DEBUG = env_bool('DEBUG', not PRODUCTION)
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
ENCRYPTION_KEY = os.getenv('ENCRYPTION_KEY', '')
if len(SECRET_KEY) < 40 or SECRET_KEY.startswith('CHANGE'):
    raise ImproperlyConfigured('Set a random DJANGO_SECRET_KEY (40+ characters) in .env. Run scripts/configure.py.')
try:
    from cryptography.fernet import Fernet
    Fernet(ENCRYPTION_KEY.encode())
except Exception as exc:
    raise ImproperlyConfigured('Set a valid Fernet ENCRYPTION_KEY. Run scripts/configure.py.') from exc
APP_BASE_URL = os.getenv('APP_BASE_URL', 'http://localhost:8000').rstrip('/')
base = urlparse(APP_BASE_URL)
if base.scheme not in ('http','https') or not base.hostname or base.username or base.path:
    raise ImproperlyConfigured('APP_BASE_URL must be an http(s) origin, without a path or credentials.')
if PRODUCTION and (DEBUG or base.scheme != 'https'):
    raise ImproperlyConfigured('Production requires DEBUG=false and an HTTPS APP_BASE_URL.')
if PUBLIC_DEMO_MODE and (not PRODUCTION or DEBUG or base.scheme != 'https'):
    raise ImproperlyConfigured('Public demo mode requires production settings, DEBUG=false and an HTTPS APP_BASE_URL.')
ALLOWED_HOSTS = [x.strip() for x in os.getenv('ALLOWED_HOSTS','localhost,127.0.0.1').split(',') if x.strip()]
if PUBLIC_DEMO_MODE and os.getenv('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(os.environ['RENDER_EXTERNAL_HOSTNAME'])
CSRF_TRUSTED_ORIGINS = [x.strip() for x in os.getenv('CSRF_TRUSTED_ORIGINS',APP_BASE_URL).split(',') if x.strip()]
DEMO_LOGIN_EMAIL=os.getenv('DEMO_LOGIN_EMAIL','')
DEMO_LOGIN_PASSWORD=os.getenv('DEMO_LOGIN_PASSWORD','')
INSTALLED_APPS = ['django.contrib.admin','django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','django.contrib.messages','django.contrib.staticfiles','guard']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.contrib.messages.middleware.MessageMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware','guard.middleware.SecurityMiddleware']
if PUBLIC_DEMO_MODE:
    INSTALLED_APPS.insert(INSTALLED_APPS.index('guard'), 'whitenoise.runserver_nostatic')
if PRODUCTION:
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
ROOT_URLCONF='config.urls'
TEMPLATES=[{'BACKEND':'django.template.backends.django.DjangoTemplates','DIRS':[],'APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages','guard.context.navigation']}}]
WSGI_APPLICATION='config.wsgi.application'
AUTH_USER_MODEL='guard.User'
AUTHENTICATION_BACKENDS=['guard.auth.EmailBackend']
LOGIN_URL='/login/'
LOGIN_REDIRECT_URL='/workspaces/'
LOGOUT_REDIRECT_URL='/'
SESSION_COOKIE_AGE=max(300,int(os.getenv('SESSION_COOKIE_AGE','3600')))
TRUST_PROXY_HEADERS=env_bool('TRUST_PROXY_HEADERS',PRODUCTION)
SESSION_COOKIE_HTTPONLY=True
SESSION_COOKIE_SAMESITE='Lax'
SESSION_COOKIE_SECURE=PRODUCTION or PUBLIC_DEMO_MODE
CSRF_COOKIE_SECURE=PRODUCTION or PUBLIC_DEMO_MODE
SECURE_SSL_REDIRECT=PRODUCTION
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
SECURE_HSTS_SECONDS=31536000 if PRODUCTION else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS=PRODUCTION
SECURE_HSTS_PRELOAD=PRODUCTION
SECURE_CONTENT_TYPE_NOSNIFF=True
SECURE_REFERRER_POLICY='same-origin'
X_FRAME_OPTIONS='DENY'
AUTH_PASSWORD_VALIDATORS=[{'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},{'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},{'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'}]
DB_NAME=os.getenv('DB_NAME','phishguard')
DB_TEST_NAME=os.getenv('DB_TEST_NAME','phishguard_test')
TESTING = 'test' in sys.argv
if TESTING and not PUBLIC_DEMO_MODE and (PRODUCTION or DB_TEST_NAME == DB_NAME or not DB_TEST_NAME.endswith('_test')):
    raise ImproperlyConfigured('Tests require a separate *_test database and non-production environment.')
if PUBLIC_DEMO_MODE:
    DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':os.getenv('PUBLIC_DEMO_SQLITE_PATH',str(BASE_DIR/'public-demo.sqlite3'))}}
else:
    DATABASES={'default':{'ENGINE':'django.db.backends.mysql','NAME':DB_NAME,'USER':os.getenv('DB_USER','phishguard_app'),'PASSWORD':os.getenv('DB_PASSWORD',''),'HOST':os.getenv('DB_HOST','127.0.0.1'),'PORT':os.getenv('DB_PORT','3306'),'CONN_MAX_AGE':0,'OPTIONS':{'charset':'utf8mb4','init_command':"SET sql_mode='STRICT_TRANS_TABLES,ONLY_FULL_GROUP_BY,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION'"},'TEST':{'NAME':DB_TEST_NAME}}}
if TESTING and not PUBLIC_DEMO_MODE:
    if not os.getenv('DB_TEST_USER') or not os.getenv('DB_TEST_PASSWORD'):
        raise ImproperlyConfigured('Configure a separate DB_TEST_USER and DB_TEST_PASSWORD to run tests.')
    DATABASES['default'].update(NAME=DB_TEST_NAME, USER=os.environ['DB_TEST_USER'], PASSWORD=os.environ['DB_TEST_PASSWORD'])
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
LANGUAGE_CODE='en-us'
TIME_ZONE=os.getenv('TIME_ZONE','Asia/Karachi')
USE_I18N=True
USE_TZ=True
STATIC_URL='/static/'
STATIC_ROOT=BASE_DIR/'staticfiles'
if PUBLIC_DEMO_MODE:
    STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'whitenoise.storage.CompressedManifestStaticFilesStorage'}}
MEDIA_ROOT=BASE_DIR/'private_media'
FILE_UPLOAD_MAX_MEMORY_SIZE=2*1024*1024
DATA_UPLOAD_MAX_MEMORY_SIZE=4*1024*1024
PASSWORD_RESET_TIMEOUT=3600
EMAIL_TRANSPORT='disabled' if PUBLIC_DEMO_MODE else os.getenv('EMAIL_TRANSPORT','mailpit')
EMAIL_HOST=os.getenv('EMAIL_HOST','127.0.0.1')
EMAIL_PORT=int(os.getenv('EMAIL_PORT','1025'))
EMAIL_HOST_USER=os.getenv('EMAIL_HOST_USER','')
EMAIL_HOST_PASSWORD=os.getenv('EMAIL_HOST_PASSWORD','')
EMAIL_USE_TLS=env_bool('EMAIL_USE_TLS')
EMAIL_USE_SSL=env_bool('EMAIL_USE_SSL')
EMAIL_TIMEOUT=15
DEFAULT_FROM_EMAIL=os.getenv('DEFAULT_FROM_EMAIL','training@phishguard.example')
EXTERNAL_EMAIL_ENABLED=False if PUBLIC_DEMO_MODE else env_bool('EXTERNAL_EMAIL_ENABLED')
if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured('Choose EMAIL_USE_TLS or EMAIL_USE_SSL, not both.')
if PUBLIC_DEMO_MODE:
    EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend'
else:
    if EMAIL_TRANSPORT == 'mailpit':
        if EMAIL_HOST not in ('localhost','127.0.0.1') or EMAIL_PORT != 1025 or EXTERNAL_EMAIL_ENABLED:
            raise ImproperlyConfigured('Mailpit mode is loopback-only on port 1025 with external email disabled.')
    elif EMAIL_TRANSPORT != 'smtp' or APP_ENV not in ('staging','production') or not EXTERNAL_EMAIL_ENABLED or not (EMAIL_USE_TLS or EMAIL_USE_SSL):
        raise ImproperlyConfigured('External SMTP requires staging/production, explicit enablement and TLS.')
    EMAIL_BACKEND='guard.mail.SafeEmailBackend'
MFA_REQUIRED=env_bool('MFA_REQUIRED',PRODUCTION and not PUBLIC_DEMO_MODE)
if PRODUCTION and not MFA_REQUIRED and not PUBLIC_DEMO_MODE:
    raise ImproperlyConfigured('Production requires MFA_REQUIRED=true.')
WORKER_BATCH_SIZE=max(1,min(int(os.getenv('WORKER_BATCH_SIZE','20')),100))
SEND_INTERVAL_SECONDS=max(0.1,float(os.getenv('SEND_INTERVAL_SECONDS','1')))
LOGGING={'version':1,'disable_existing_loggers':False,'filters':{'redact':{'()':'guard.middleware.RedactTokens'}},'handlers':{'console':{'class':'logging.StreamHandler','filters':['redact']}},'loggers':{'django':{'handlers':['console'],'level':'INFO','propagate':False},'django.server':{'handlers':['console'],'level':'INFO','propagate':False}},'root':{'handlers':['console'],'level':'INFO'}}
