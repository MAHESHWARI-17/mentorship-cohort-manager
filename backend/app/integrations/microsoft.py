"""Opt-in Graph transport. No network access in the default disabled mode."""
import os, re, asyncio
from urllib.parse import quote, urlencode
import httpx

class IntegrationError(Exception):
    pass

def email(value, domain='mphasis.com'):
    value = str(value or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9.!_+\-]+@'+re.escape(domain), value):
        raise IntegrationError('Invalid company email')
    return value

def outlook(kind, **params):
    # Microsoft Outlook on the web compose deep link. The mentor reviews the
    # prefilled event and manually presses Send/Save; this code never sends it.
    base = ('https://outlook.office.com/calendar/deeplink/compose'
            if kind == 'calendar' else
            'https://outlook.office.com/mail/deeplink/compose')
    clean = {key: value for key, value in params.items() if value not in (None, '')}
    if kind == 'calendar':
        # Outlook's compose action parameters are required for the new-event
        # form to open with its supplied values.
        clean.setdefault('path', '/calendar/action/compose')
        clean.setdefault('rru', 'addevent')
        clean.setdefault('allday', 'false')
    return base + '?' + urlencode(clean, quote_via=quote)

class Graph:
    def __init__(self):
        self.drive = os.getenv('SHAREPOINT_DRIVE_ID','')
        self.root = os.getenv('SHAREPOINT_ROOT_FOLDER_ID','')
        self.token = None
    async def request(self, method, path, **kwargs):
        if os.getenv('MICROSOFT_MODE') != 'live' or os.getenv('MICROSOFT_IT_APPROVED') != 'true':
            raise IntegrationError('SharePoint disabled; authorized IT configuration required')
        async with httpx.AsyncClient(timeout=20) as client:
            if not self.token:
                tenant, app, secret = [os.getenv(k,'') for k in ('MICROSOFT_TENANT_ID','MICROSOFT_CLIENT_ID','MICROSOFT_CLIENT_SECRET')]
                if not all((tenant,app,secret,self.drive,self.root)):
                    raise IntegrationError('Missing Microsoft configuration')
                r=await client.post('https://login.microsoftonline.com/'+quote(tenant,safe='')+'/oauth2/v2.0/token',data={'client_id':app,'client_secret':secret,'grant_type':'client_credentials','scope':'https://graph.microsoft.com/.default'})
                if r.status_code != 200: raise IntegrationError('Microsoft authentication failed')
                self.token=r.json()['access_token']
            for attempt in range(3):
                r=await client.request(method,'https://graph.microsoft.com/v1.0'+path,headers={'Authorization':'Bearer '+self.token},**kwargs)
                if r.status_code not in (429,503,504) or method!='GET': break
                await asyncio.sleep(min(5,attempt+1))
            if r.status_code >= 400: raise IntegrationError('Graph operation failed: '+str(r.status_code))
            return r.json() if r.content else {}
    def item(self, item):
        return '/drives/'+quote(self.drive,safe='')+'/items/'+quote(item,safe='')
    async def folder(self,parent,name):
        path=self.item(parent)
        try:
            result=await self.request('POST',path+'/children',json={'name':name,'folder':{},'@microsoft.graph.conflictBehavior':'fail'})
        except IntegrationError as exc:
            if not str(exc).endswith('409'): raise
            result=await self.request('GET',path+':/'+quote(name,safe=''))
        if 'folder' not in result: raise IntegrationError('Existing item is not a folder')
        return result
    async def grant(self,item,address):
        result=await self.request('POST',self.item(item)+'/invite',json={'recipients':[{'email':address}],'roles':['write'],'requireSignIn':True,'sendInvitation':False})
        if not result.get('value') or any(p.get('error') for p in result['value']): raise IntegrationError('Permission not confirmed')
