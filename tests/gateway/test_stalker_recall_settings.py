from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
import pytest

from gateway.stalker_extensions import register_context
from hermes_state import SessionDB
from tests.gateway.stalker_context_fixture import setup_db


@pytest.mark.asyncio
async def test_private_grants_and_source_preferences_through_owner_controls(setup_db,tmp_path):
    hist,writer,ids=setup_db
    text='Use a brief training log'
    mid=writer.append_message(ids['chat'],'user',text)
    writer.append_message(ids['private'],'user','unshared lifting journal')
    writer.append_message(ids['foreign'],'user','foreign lifting journal')
    writer.append_message(ids['chat'],'assistant','assistant-generated preference')
    reader=SessionDB(tmp_path/'state.db',read_only=True)
    @web.middleware
    async def identity(req,handler):
        if req.headers.get('Authorization') in ('Bearer eva','Bearer max'):
            req['owner']=req.headers['Authorization'][7:]
        return await handler(req)
    app=web.Application(middlewares=[identity]);register_context(app,hist,sessions=reader)
    root='/api/stalker/sessions/'
    try:
        async with TestClient(TestServer(app),headers={'Authorization':'Bearer eva'}) as cli:
            chat=root+ids['chat'];agent=root+ids['agent']
            assert (await cli.get(root+ids['foreign']+'/recall-settings')).status==404
            assert (await (await cli.get(chat+'/recall-settings')).json())['choices']==[]
            assert (await (await cli.post(agent+'/recall',json={'query':'training'})).json())['quotes']==[]
            assert (await cli.put(chat+'/share-with-agent',json={'enabled':True})).status==204
            c=await (await cli.get(chat+'/recall-settings')).json()
            assert c['shared'] and c['choices']==[{'messageId':mid,'text':text}]
            assert (await cli.put(chat+'/preference/style',json={'messageId':mid})).status==204
            p=await (await cli.get(agent+'/recall-settings')).json()
            assert p['pins'][0]['name']=='style' and p['pins'][0]['text']==text
            assert [q['text'] for q in (await (await cli.post(agent+'/recall',json={'query':'training'})).json())['quotes']]==[text]
            assert (await cli.delete(agent+'/preference/style')).status==204
            assert (await (await cli.get(agent+'/recall-settings')).json())['pins']==[]
            assert (await cli.put(chat+'/preference/style',json={'messageId':mid})).status==204
            assert (await cli.put(chat+'/share-with-agent',json={'enabled':False})).status==204
            assert (await (await cli.get(chat+'/recall-settings')).json())=={'mode':'chat','shared':False,'pins':[],'choices':[]}
            assert (await (await cli.get(agent+'/recall-settings')).json())['pins']==[]
            assert (await (await cli.post(agent+'/recall',json={'query':'training'})).json())['quotes']==[]
    finally:
        reader.close()
