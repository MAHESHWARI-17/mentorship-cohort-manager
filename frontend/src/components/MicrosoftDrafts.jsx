import React, { useState, useEffect } from 'react';
import { Mail, ExternalLink, CheckCircle, ChevronLeft, ChevronRight, RefreshCw, Calendar, FolderOpen } from 'lucide-react';
import api from '../api/client';

export default function MicrosoftDrafts({kind, id, auto=false}) {
  const [drafts,setDrafts]=useState([]), [error,setError]=useState(''), [busy,setBusy]=useState(false);
  const [index,setIndex]=useState(0), [confirming,setConfirming]=useState(false);
  useEffect(()=>{if(auto) prepare();},[auto,id,kind]);
  async function prepare(){setBusy(true);setError('');try{const {data}=await api.post(`/integrations/prepare/${kind}/${id}`);setDrafts(data);setIndex(0);if(!data.length)setError('No email drafts were returned.');}catch(e){setError(typeof e.response?.data?.detail==='string'?e.response.data.detail:'Preparation failed. Please retry.');}finally{setBusy(false);}}
  async function confirm(d){if(!window.confirm('Have you already sent this message in Outlook?'))return;setConfirming(true);setError('');try{await api.post(`/integrations/confirm/${d.id}`);setDrafts(old=>old.map(x=>x.id===d.id?{...x,status:'USER_CONFIRMED_SENT'}:x));}catch(e){setError('Could not save confirmation. Please retry.');}finally{setConfirming(false);}}
  const d=drafts[index];
  const sent=d?.status==='USER_CONFIRMED_SENT';
  const heading=kind==='assignment'?'Assignment notification':kind==='cancel'?'Cancellation notification':'Calendar invitation';
  const Icon=kind==='calendar'?Calendar:Mail;
  return <section className="outlook-panel" aria-label={heading} onClick={e=>e.stopPropagation()} onKeyDown={e=>e.stopPropagation()}>
    <div className="outlook-header"><div className="outlook-heading"><div className="outlook-icon"><Icon size={18}/></div><div><h4>{heading}</h4><p>Microsoft Outlook · Manual send</p></div></div>
      <button type="button" className="outlook-button outlook-secondary" disabled={busy||confirming} onClick={prepare}>{busy?<RefreshCw size={15} className="animate-spin"/>:drafts.length?<RefreshCw size={15}/>:<Mail size={15}/>} {busy?'Preparing…':drafts.length?'Prepare again':kind==='calendar'?'Prepare invitation':'Prepare Outlook email'}</button>
    </div>
    {error&&<div className="outlook-error" role="alert">{error}</div>}
    {d&&<div className="outlook-detail" aria-busy={busy||confirming}>
      <div className="outlook-meta"><div className={'outlook-status '+(sent?'outlook-sent':d.error?'outlook-failed':'')}><CheckCircle size={14}/>{sent?'Sent · confirmed by you':d.error?'Needs attention':d.status==='DRAFT_READY'?'Draft ready':String(d.status||'').replaceAll('_',' ')}</div>
      {drafts.length>1&&<div className="outlook-navigation"><button type="button" aria-label="Previous draft" disabled={index===0||confirming||busy} onClick={()=>setIndex(i=>i-1)}><ChevronLeft size={16}/></button><small>Draft {index+1} of {drafts.length}</small><button type="button" aria-label="Next draft" disabled={index>=drafts.length-1||confirming||busy} onClick={()=>setIndex(i=>i+1)}><ChevronRight size={16}/></button></div>}</div>
      <p className="outlook-recipients"><b>To:</b> {d.recipients?.length?`${d.recipients.length} trainee${d.recipients.length===1?'':'s'}`:d.name||'Batch recipients'}</p>
      {d.recipients?.length>0&&<details className="outlook-addresses"><summary>View email addresses</summary><p>{d.recipients.join(', ')}</p></details>}
      {d.error&&<p className="outlook-error">{d.error}</p>}
      <div className="outlook-actions">{d.url&&!sent&&<><a className="outlook-button outlook-primary" href={d.url.replace(/\+/g,'%20')} target="_blank" rel="noopener noreferrer"><ExternalLink size={15}/> Open in Outlook</a><button type="button" className="outlook-button outlook-secondary" disabled={confirming||busy} onClick={()=>confirm(d)}><CheckCircle size={15}/>{confirming?'Saving…':'Mark as sent'}</button></>}{d.folderUrl&&<a className="outlook-button outlook-secondary" href={d.folderUrl} target="_blank" rel="noopener noreferrer"><FolderOpen size={15}/> Submission folder</a>}</div>
      <p className="outlook-help">{sent?'You confirmed that you sent this message. Outlook delivery is not verified.':'Review and send in Outlook, then mark as sent here. Opening Outlook does not send the message.'}{kind==='cancel'&&' Cancel the original calendar event separately.'}</p>
    </div>}
  </section>;
}
