import csv
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from .access import tenant
from .models import *
from .forms import ReportFilter
from .services import report_rows,csv_safe,rate,audit
from .pdf import pdf_document

COLUMNS=['name','status','difficulty','eligible','accepted','unknown','failed','fetches','interactions','reported','fetch_rate','interaction_rate','report_rate']

@tenant(['admin','manager'])
def reports(request,slug):
    data=request.GET.copy()
    if request.GET.get('saved'):
        saved=get_object_or_404(SavedReport,organization=request.org,pk=request.GET['saved'])
        data.update(saved.filters)
        if not data.getlist('columns'):data.setlist('columns',saved.columns)
    form=ReportFilter(data)
    filters={};rows=[]
    if form.is_valid():
        d=form.cleaned_data
        filters={'campaign':d.get('campaign'),'department':d.get('department'),'from':d.get('from_date'),'to':d.get('to_date')}
        rows=report_rows(request.org,filters)
    assignments=Assignment.objects.filter(organization=request.org)
    if filters.get('campaign'):assignments=assignments.filter(campaign_id=filters['campaign'])
    if filters.get('department'):assignments=assignments.filter(department_name=filters['department'])
    if filters.get('from'):assignments=assignments.filter(created_at__date__gte=filters['from'])
    if filters.get('to'):assignments=assignments.filter(created_at__date__lte=filters['to'])
    if form.is_valid():
        state=form.cleaned_data.get('status')
        if state=='complete':assignments=assignments.filter(completed_at__isnull=False)
        if state=='pending':assignments=assignments.filter(completed_at__isnull=True)
        if state=='overdue':assignments=assignments.filter(completed_at__isnull=True,due_at__lt=timezone.now())
    columns=[c for c in data.getlist('columns') if c in COLUMNS] or COLUMNS
    if request.method=='POST':
        if request.POST.get('action')=='save':
            name=request.POST.get('name','').strip()[:80]
            if name:
                SavedReport.objects.create(organization=request.org,name=name,filters={k:str(v) for k,v in data.items() if k in ('campaign','department','from_date','to_date','status') and v},columns=columns);messages.success(request,'Report view saved.')
            return redirect('reports',slug=slug)
        if request.POST.get('action')=='delete':
            get_object_or_404(SavedReport,pk=request.POST.get('saved'),organization=request.org).delete();return redirect('reports',slug=slug)
    attempts=Attempt.objects.filter(assignment__in=assignments,organization=request.org)
    summary={'assigned':assignments.count(),'completed':assignments.filter(completed_at__isnull=False).count(),'overdue':assignments.filter(completed_at__isnull=True,due_at__lt=timezone.now()).count(),'pass_rate':rate(attempts.filter(passed=True).count(),attempts.count())}
    summary['completion_rate']=rate(summary['completed'],summary['assigned'])
    department_stats=[]
    for department in assignments.values_list('department_name',flat=True).distinct():
        group=assignments.filter(department_name=department);department_stats.append({'name':department or 'Unassigned','assigned':group.count(),'completed':group.filter(completed_at__isnull=False).count()})
    fmt=request.GET.get('format')
    if fmt and not form.is_valid():return HttpResponse('Correct invalid report filters before exporting.',status=400)
    if fmt=='csv':
        response=HttpResponse(content_type='text/csv',headers={'Content-Disposition':'attachment; filename="campaign_report.csv"'})
        writer=csv.writer(response);writer.writerow(columns)
        for row in rows:writer.writerow([csv_safe(row[c]) for c in columns])
        audit(request.org,request.user,'report.exported','CSV');return response
    if fmt=='pdf':
        details=[('Generated',timezone.localtime().strftime('%Y-%m-%d %H:%M %Z')),('Filters',str({k:str(v) for k,v in filters.items() if v}) or 'All'),('Training completion',summary['completion_rate']),('Quiz attempt pass rate',summary['pass_rate']),('Interpretation','SMTP acceptance is not inbox delivery. Link fetches may include automated scanners. Interaction counts are observed actions, not proof of human identity.')]
        table=[['Campaign','Accepted','Interactions','Reported']]+[[x['name'],x['accepted'],f"{x['interactions']} ({x['interaction_rate']})",f"{x['reported']} ({x['report_rate']})"] for x in rows]
        audit(request.org,request.user,'report.exported','PDF');return pdf_document('Security awareness report',request.org.name,details,table,'awareness_report.pdf')
    return render(request,'guard/reports.html',{'title':'Reporting & progress','form':form,'rows':rows,'summary':summary,'departments':department_stats,'saved':SavedReport.objects.filter(organization=request.org),'columns':COLUMNS,'selected_columns':columns,'table_rows':[[row[col] for col in columns] for row in rows]})

@tenant(['admin'],billing=True)
def billing(request,slug):
    return render(request,'guard/billing.html',{'title':'Subscription & billing','invoices':Invoice.objects.filter(organization=request.org).order_by('-created_at')})

@tenant(['admin'],billing=True)
def invoice(request,slug,pk):
    item=get_object_or_404(Invoice,organization=request.org,pk=pk)
    if request.GET.get('format')=='pdf':
        return pdf_document('Invoice '+item.number,request.org.name,[('Due date',str(item.due_date)),('Tax note',item.tax_note),('Total PKR',str(item.total)),('Paid PKR',str(item.paid)),('Balance PKR',str(item.balance))],[['Description','Amount PKR']]+[[x['description'],x['amount']] for x in item.lines],'invoice.pdf')
    return render(request,'guard/invoice.html',{'title':item.number,'invoice':item,'payments':item.payments.select_related('created_by')})
