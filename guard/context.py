def navigation(request):
    org=getattr(request,'org',None);role=getattr(request,'tenant_role','')
    return {'org':org,'member':getattr(request,'member',None),'tenant_role':role,'is_manager':role in ('admin','manager','support'),'is_company_admin':role in ('admin','support'),'support_reason':request.session.get('support_reason') if role=='support' else None}
