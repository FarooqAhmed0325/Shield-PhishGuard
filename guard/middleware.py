import logging,re
from django.http import HttpResponseNotAllowed
from django.utils import timezone
from zoneinfo import ZoneInfo
class RedactTokens(logging.Filter):
    def filter(self,record):
        msg=record.getMessage()
        record.msg=re.sub(r'/(s|invite|reset)/[^ ?\"]+',r'/\1/[redacted]',msg)
        record.args=()
        return True
class SecurityMiddleware:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        from django.conf import settings
        if settings.PUBLIC_DEMO_MODE:
            safe_methods=('GET','HEAD','OPTIONS')
            auth_post=request.method=='POST' and request.path_info in ('/login/','/logout/')
            if request.method not in safe_methods and not auth_post:
                return HttpResponseNotAllowed(safe_methods)
        if settings.TRUST_PROXY_HEADERS:
            # Only enable behind the included Nginx config; Gunicorn must remain loopback-only.
            request.META['REMOTE_ADDR']=request.META.get('HTTP_X_REAL_IP',request.META.get('REMOTE_ADDR',''))
        response=self.get_response(request)
        response.setdefault('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        response.setdefault('Permissions-Policy','camera=(), microphone=(), geolocation=()')
        if request.path.startswith(('/s/','/invite/','/reset/')):
            response['Referrer-Policy']='strict-origin'
        if request.user.is_authenticated or request.path.startswith(('/s/','/invite/','/reset/','/login/')):
            response['Cache-Control']='no-store'
        timezone.deactivate()
        return response

    def process_exception(self,request,exception):
        from django.core.exceptions import ValidationError
        from django.http import HttpResponseBadRequest
        if isinstance(exception,ValidationError):
            return HttpResponseBadRequest('Invalid input. Return to the previous screen and check the values.')
