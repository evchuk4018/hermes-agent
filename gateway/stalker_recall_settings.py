"""Owner-only settings projection; never send discovery metadata to a model."""
import asyncio
from aiohttp import web
from gateway.stalker_context import _safe
from gateway.stalker_history import Missing


def controls(context,owner,sid):
    thread=context.history.require(owner,sid)
    with context.history.db() as db:
        db.execute('BEGIN')
        shared=context._shared(db,owner)
        if thread['mode']=='chat':
            if sid not in shared:
                return {'mode':'chat','shared':False,'pins':[],'choices':[]}
            rows=context._rows(sid)
            choices=[{'messageId':r['id'],'text':r['content']} for r in rows if r['role']=='user' and
                     len(r['content'].encode())<=512 and _safe(r['content'])]
            names=[dict(r) for r in db.execute('SELECT name,message_id AS messageId FROM stalker_preference_refs WHERE owner=? AND thread=? ORDER BY name',(owner,sid))]
            return {'mode':'chat','shared':True,'pins':names,'choices':choices,
                    'files':context.file_choices(db,owner,sid)}
        names=[r[0] for r in db.execute('SELECT name FROM stalker_preference_refs WHERE owner=? ORDER BY name',(owner,))]
        pins=[]
        for name in names:
            quote=context.preference(owner,sid,name)
            if quote:
                src=context.history.require(owner,quote.session_id,mode='chat')
                pins.append({'name':name,'title':src['title'],'text':quote.text,'messageId':quote.message_id})
        return {'mode':'agent','pins':pins}


def settings_route(context):
    async def get(request):
        if not request.get('owner'):
            raise web.HTTPUnauthorized()
        try:
            data=await asyncio.to_thread(controls,context,request['owner'],request.match_info['sid'])
        except Missing:
            raise web.HTTPNotFound() from None
        return web.json_response(data,headers={'Cache-Control':'no-store'})
    return web.get('/api/stalker/sessions/{sid}/recall-settings',get)
