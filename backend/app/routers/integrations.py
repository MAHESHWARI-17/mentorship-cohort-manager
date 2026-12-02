from app.core.readonly import require_open, require_resource_open
from fastapi import APIRouter, Depends, HTTPException
from app.core.db import get_database
from app.core.deps import require_mentor, require_admin
from app.integrations.service import prepare, hierarchy, get
from app.integrations.microsoft import IntegrationError
router=APIRouter(prefix='/integrations',tags=['Microsoft'])
@router.post('/prepare/{kind}/{key}')
async def prepare_drafts(kind:str,key:str,user=Depends(require_mentor),db=Depends(get_database)):
    await require_resource_open(db, "batchAssignments" if kind == "assignment" else "sessions", key)
    if kind not in ('calendar','cancel','assignment'): raise HTTPException(404,'Unknown operation')
    try: return await prepare(db,user,kind,key)
    except IntegrationError as exc: raise HTTPException(409,str(exc))
@router.post('/confirm/{draft_id}')
async def confirm(draft_id:str,user=Depends(require_mentor),db=Depends(get_database)):
    draft = await db.microsoftNotifications.find_one({'_id':draft_id,'mentorId':user['id']})
    if draft: await require_resource_open(db, 'batches', draft.get('batchId'))
    result=await db.microsoftNotifications.update_one({'_id':draft_id,'mentorId':user['id'],'status':{'$in':['DRAFT_READY','DRAFT_OPENED']}},{'$set':{'status':'USER_CONFIRMED_SENT'}})
    if not result.matched_count: raise HTTPException(404,'Draft not found')
    return {'status':'USER_CONFIRMED_SENT'}
@router.post('/cohort/{key}/retry')
async def retry(key:str,user=Depends(require_admin),db=Depends(get_database)):
    await require_open(db, key)
    await get(db,'cohorts',key)
    try: return await hierarchy(db,key)
    except IntegrationError as exc: raise HTTPException(409,str(exc))

@router.get('/admin/assignment/{key}/folders')
async def admin_assignment_folders(key:str,user=Depends(require_admin),db=Depends(get_database)):
    await get(db,'batchAssignments',key)
    rows=await db.microsoftFolders.find({'_id':{'$regex':'^trainee:'+key+':'},'status':'READY'}).to_list(None)
    return [{'traineeId':r['_id'].split(':')[-1],'webUrl':r['webUrl']} for r in rows]
