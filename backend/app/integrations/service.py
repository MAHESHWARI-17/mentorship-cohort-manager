from datetime import datetime, timezone
from bson import ObjectId
from fastapi import HTTPException
from app.core.deps import ensure_mentor_cohort_access
from .microsoft import Graph, IntegrationError, email, outlook

async def get(db, collection, key):
    if not ObjectId.is_valid(str(key)): raise HTTPException(404,'Resource not found')
    row=await db[collection].find_one({'_id':ObjectId(str(key))})
    if not row: raise HTTPException(404,'Resource not found')
    return row

async def folder(db, graph, key, parent, name, address=None):
    try:
        item=await graph.folder(parent,name)
        if address: await graph.grant(item['id'],address)
        result={'status':'READY','folderId':item['id'],'driveId':graph.drive,'webUrl':item['webUrl']}
    except Exception:
        result={'status':'FAILED','error':'SharePoint setup failed or disabled; retry after IT configuration'}
    await db.microsoftFolders.update_one({'_id':key},{'$set':result},upsert=True)
    if result['status']!='READY': raise IntegrationError(result['error'])
    return result

async def hierarchy(db, cohort, mentor=None, batch=None, assignment=None, graph=None):
    graph=graph or Graph()
    parent=graph.root
    parts=[('Cohorts','Cohorts'),('cohort:'+str(cohort),'Cohort_'+str(cohort))]
    if mentor: parts += [('mentors:'+str(cohort),'Mentors'),('mentor:'+str(cohort)+':'+str(mentor),'Mentor_'+str(mentor))]
    if batch: parts += [('batches:'+str(cohort)+':'+str(mentor),'Batches'),('batch:'+str(batch),'Batch_'+str(batch))]
    if assignment: parts += [('assignments:'+str(batch),'Assignments'),('assignment:'+str(assignment),'Assignment_'+str(assignment))]
    for key,name in parts:
        result=await folder(db,graph,key,parent,name)
        parent=result['folderId']
    return result

async def provision(db, **kwargs):
    try: return await hierarchy(db,**kwargs)
    except IntegrationError: return None

async def owned_batch(db,user,key):
    batch=await get(db,'batches',key)
    if user.get('role')!='mentor' or str(batch['mentorId'])!=user['id']: raise HTTPException(403,'Access denied')
    await ensure_mentor_cohort_access(db,user,str(batch['cohortId']))
    return batch

async def prepare(db,user,kind,key,graph=None,domain='mphasis.com'):
    email(user.get('email'),domain)
    assignment=kind=='assignment'
    row=await get(db,'batchAssignments' if assignment else 'sessions',key)
    batch=await owned_batch(db,user,row['batchId'])
    if str(row['mentorId'])!=user['id']: raise HTTPException(403,'Access denied')
    if not assignment and row.get('status')=='completed': raise HTTPException(409,'Session is completed; session emails cannot be sent')
    if kind=='cancel' and row.get('status')!='cancelled': raise HTTPException(409,'Cancel session first')
    if kind=='calendar' and row.get('status')=='cancelled': raise HTTPException(409,'Session cancelled')
    # Use the roster snapshot saved when the session was created. This keeps
    # the invitation restricted to the trainees who belonged to this exact batch
    # at scheduling time, even if batch membership changes later.
    trainees=[]
    if not assignment and row.get('roster') is not None:
        trainees=[t for t in row.get('roster', []) if t.get('status') != 'dropped_out']
    else:
        for tid in dict.fromkeys(map(str,batch.get('traineeIds',[]))):
            trainee=await get(db,'trainees',tid)
            if trainee.get('status')!='dropped_out': trainees.append(trainee)
    drafts=[]
    if assignment:
        # Phase 2: prepare ONE batch-wide Outlook email draft. This workflow is
        # intentionally independent of SharePoint/Graph so that an unconfigured
        # SharePoint tenant cannot prevent assignment notifications.
        if not trainees:
            raise IntegrationError('This batch has no eligible trainees to notify')
        recipients=[]
        for trainee in trainees:
            address=email(trainee.get('email'),domain)
            if address not in recipients:
                recipients.append(address)
        cohort_doc = None
        cohort_key = batch.get('cohortId')
        if cohort_key:
            try:
                cohort_doc = await db.cohorts.find_one({'_id': ObjectId(str(cohort_key))})
            except Exception:
                cohort_doc = await db.cohorts.find_one({'_id': cohort_key})
        cohort_name = (cohort_doc or {}).get('name') or row.get('cohortName') or 'Cohort'
        batch_name = batch.get('name') or row.get('batchName') or 'Batch'
        due_value = row.get('dueAt')
        due_text = due_value.strftime('%d %b %Y, %I:%M %p UTC') if hasattr(due_value, 'strftime') else str(due_value or 'Not specified')
        subject = f'{cohort_name} - {row.get("title", "Assignment")}'
        body = (
            f"Hello Trainees,\n\n"
            f"A new assignment has been created for your batch. Please review the details below.\n\n"
            f"Cohort: {cohort_name}\n"
            f"Batch: {batch_name}\n"
            f"Assignment: {row.get('title', '')}\n"
            f"Instructions / Description:\n{row.get('instructions', '')}\n\n"
            f"Due date: {due_text}\n\n"
            f"Please complete the assignment and submit it before the deadline.\n\n"
            f"Regards,\n{user.get('name', 'Mentor')}"
        )
        url = outlook('mail', to=';'.join(recipients), subject=subject, body=body)
        recipient_ids = [str(t.get('_id') or t.get('traineeId') or t.get('id')) for t in trainees if t.get('_id') or t.get('traineeId') or t.get('id')]
        drafts=[{'status':'DRAFT_READY','url':url,'recipients':recipients,'recipientIds':recipient_ids,
                 'subject':subject,'cohortName':cohort_name,'batchName':batch_name}]
    else:
        recipients=[email(t.get('email'),domain) for t in trainees]
        if not recipients: raise IntegrationError('No eligible recipients')
        date=str(row['sessionDate'])[:10]
        if kind=='calendar':
            # Outlook deeplink accepts local wall-clock date/time values. Keep
            # the session's entered times intact rather than converting them
            # through UTC and accidentally shifting the displayed event.
            startdt=f"{date}T{row['startTime']}:00"
            enddt=f"{date}T{row['endTime']}:00"
            url=outlook('calendar',subject=row['title'],body=row.get('description') or '',startdt=startdt,enddt=enddt,to=';'.join(recipients),location=row.get('location') or '')
        else: url=outlook('mail',to=';'.join(recipients),subject='Cancelled: '+row['title'],body=f"Hello Trainees,\n\nThe session {row['title']} scheduled for {date}, {row['startTime']}–{row['endTime']} has been cancelled. Please disregard the original invitation.\n\nRegards,\n{user.get('name', 'Mentor')}")
        # Session roster entries are JSON-safe snapshots using `traineeId`;
        # raw MongoDB trainee documents use `_id`. Support both shapes.
        recipient_ids = [
            str(t.get('traineeId') or t.get('_id') or t.get('id'))
            for t in trainees
            if t.get('traineeId') or t.get('_id') or t.get('id')
        ]
        drafts=[{'status':'DRAFT_READY','url':url,'recipients':recipients,'recipientIds':recipient_ids}]
    for i,draft in enumerate(drafts):
        draft['id']=kind+':'+key+':'+draft.get('traineeId',str(i))
        await db.microsoftNotifications.update_one({'_id':draft['id']},{'$set':{**draft,'mentorId':user['id'],'resourceId':key,'kind':kind,'batchId':str(batch['_id']),'preparedAt':datetime.now(timezone.utc)}},upsert=True)
    return drafts
