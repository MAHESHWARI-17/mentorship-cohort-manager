import asyncio
from urllib.parse import urlparse, parse_qs
from app.integrations.microsoft import Graph, IntegrationError, email, outlook
import pytest

def test_fake_email_and_encoding():
    assert email('mentor@example.test','example.test')=='mentor@example.test'
    with pytest.raises(IntegrationError): email('mentor@example.test')
    assert parse_qs(urlparse(outlook('mail',to='trainee@example.test',body='A & B')).query)['body']==['A & B']

def test_disabled(monkeypatch):
    monkeypatch.setenv('MICROSOFT_MODE','disabled')
    with pytest.raises(IntegrationError): asyncio.run(Graph().request('GET','/test'))

def test_folder_conflict(monkeypatch):
    graph=Graph(); calls=[]
    async def mock(method,path,**kw):
        calls.append(method)
        if method=='POST': raise IntegrationError('Graph operation failed: 409')
        return {'id':'fake','folder':{},'webUrl':'https://example.test/folder'}
    monkeypatch.setattr(graph,'request',mock)
    assert asyncio.run(graph.folder('root','folder'))['id']=='fake'
    assert calls==['POST','GET']
