from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from .models import Heartbeat

def home(request):return render(request,'guard/home.html',{'title':'Security awareness that builds better habits'})
def health(request):return JsonResponse({'status':'ok'})
def readiness(request):
    try:
        with connection.cursor() as cursor:cursor.execute('SELECT 1');cursor.fetchone()
        executor=MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            return JsonResponse({'status':'migrations unapplied'},status=503)
        if settings.PUBLIC_DEMO_MODE:
            return JsonResponse({'status':'ready'})
        beat=Heartbeat.objects.filter(name='worker').first()
        ready=bool(beat and (timezone.now()-beat.updated_at).total_seconds()<120)
        return JsonResponse({'status':'ready' if ready else 'worker unavailable'},status=200 if ready else 503)
    except Exception:return JsonResponse({'status':'unavailable'},status=503)

def error403(request,exception=None):return render(request,'guard/message.html',{'title':'Access restricted','text':'Your account does not have permission for this action or workspace.'},status=403)
def error404(request,exception=None):return render(request,'guard/message.html',{'title':'Page not found','text':'The requested page is unavailable. Check the link or return to your workspace.'},status=404)
def error500(request):return render(request,'guard/message.html',{'title':'Something went wrong','text':'The operation could not be completed. Contact your administrator and try again later.'},status=500)
