# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from world_studio import drafts, indoor, promotion, registry
from route_studio.store import Store


def test_lighting_and_replay(tmp_path):
    with patch.object(registry,'ROOT',tmp_path):
        b=indoor.warehouse()
        first=drafts.save(b,'warehouse')
        again=drafts.save(b,'repeat')
        assert first['alias']==again['alias']
        b.lux=24
        edit=drafts.save(b,'brighter',first)
        assert edit['scene']['objects']==first['scene']['objects']
        assert edit['scene']['lights']!=first['scene']['lights']
        assert edit['parent']==first['id']


def test_gpt_brief(tmp_path):
    b=indoor.warehouse()
    b.name='Study centre'
    b.width,b.length=28,18
    b.rooms=b.rooms[3:]
    b.rooms[0].name='Library'
    b.rooms[0].props=['shelf','table','chair']
    output=dict(status='completed',output=[dict(content=[dict(type='output_text',text=b.model_dump_json())])])
    with patch.object(registry,'ROOT',tmp_path),patch.object(drafts,'request',return_value=output) as call:
        reply=drafts.dispatch(Store(tmp_path),'prompt','POST',dict(prompt='Library and office'))
        assert call.call_count==1
        assert 'Library' in reply['scene']['rooms']
        assert reply['scene']['area']>100
        assert not Store(tmp_path).all('maps')


def test_private_then_approved(tmp_path):
    store=Store(tmp_path)
    with patch.object(registry,'ROOT',tmp_path),patch.object(registry,'REGISTRY',tmp_path/'registry.json'):
        draft=drafts.save(indoor.warehouse(),'warehouse')
        action=drafts.submit(store,draft,'preview',[[1,1,1,30,0]])
        assert store.claim()['id']==action['id']
        def check(scene,path,views,progress):
            registry.write(path/'light-check.json',dict(views=[]))
        def survey(*args):
            assert registry.entries()=={}
            return dict(id='map-test')
        def package(scene,path,progress):
            return dict(alias=scene['alias'])
        with patch.object(promotion,'package',package),patch.object(registry,'verify'),patch.object(registry,'install'), \
             patch.object(promotion.validation,'check',check),patch.object(promotion.survey,'build',survey), \
             patch.object(promotion.validation,'report',return_value={'connected':True}):
            promotion.run(store,action,print)
            assert not registry.entries() and not store.all('maps')
            approve=drafts.submit(store,draft,'approve',[])
            assert approve==drafts.submit(store,draft,'approve',[])
            result=promotion.run(store,approve,print)
            assert draft['alias'] in registry.entries()
            assert store.get('jobs',result['proposal_job'])['arguments']['config']['candidates']==30
            assert not store.all('routes')


def test_pool_template_in_library(tmp_path):
    with patch.object(registry,'ROOT',tmp_path),patch.object(registry,'REGISTRY',tmp_path/'registry.json'):
        store=Store(tmp_path)
        draft=drafts.dispatch(store,'pool','POST',dict(spec={'seed':43}))
        identifier=draft['id']
        assert drafts.listing()[0]['alias']==draft['alias']
        drafts.dispatch(store,'library','POST',dict(id=identifier,label='Swimming hall',archived=True))
        row=drafts.listing()[0]
        assert row['archived'] and row['label']=='Swimming hall'
        assert drafts.get(identifier)['alias']==draft['alias']
        assert not registry.entries() and not store.all('jobs')


def test_duplicate_has_independent_jobs(tmp_path):
    store=Store(tmp_path)
    with patch.object(registry,'ROOT',tmp_path),patch.object(registry,'REGISTRY',tmp_path/'registry.json'):
        original=drafts.save(indoor.warehouse(),'warehouse')
        copy=drafts.dispatch(store,'duplicate','POST',dict(id=original['id']))
        assert original['project']!=copy['project']
        assert original['scene']==copy['scene']
        for action in ('preview','approve'):
            views=[[1,1,1,0,0]]
            first=drafts.submit(store,original,action,views)
            second=drafts.submit(store,copy,action,views)
            assert first['id']!=second['id']
            assert second==drafts.submit(store,copy,action,views)
            assert second['arguments']['draft']==copy['id']
        assert not (drafts.folder(copy['id'])/('approval-'+first['id']+'.json')).exists()


def test_world_cli_handles_both_kinds(tmp_path):
    from world_studio import cli
    import pytest
    store=Store(tmp_path)
    jobs=[store.enqueue(kind,environment='test') for kind in ('world','indoor','map')]
    def run(*args):
        with patch.object(cli,'Store',return_value=store),patch.object(sys,'argv',['world',*args]):
            return cli.main()
    assert {row['id'] for row in run('status')}=={j['id'] for j in jobs[:2]}
    for job in jobs[:2]:
        store.update('jobs',job['id'],status='interrupted')
        assert run('resume',job['id'])['status']=='queued'
        with pytest.raises(ValueError):
            run('resume',job['id'])
    store.update('jobs',jobs[2]['id'],status='failed')
    with pytest.raises(ValueError):
        run('resume',jobs[2]['id'])
