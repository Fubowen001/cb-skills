import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SKILL=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL/'scripts'))
from check import REQUIRED, digest, validate

class FlowTests(unittest.TestCase):
    def setUp(self):
        # This suite isolates signatures and cost approvals. Actual media has its own tests.
        quality = patch("check.validate_delivery", return_value={})
        self.quality = quality.start()
        self.addCleanup(quality.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.m=json.loads((SKILL/'assets/project.example.json').read_text(encoding="utf8"))
        self.m['brief']['animation_request']='TEST explicit existing commission'
        self.m['shots']=[{'id':'A','start':0,'end':120,'route':'external','visual':'commissioned'},
                         {'id':'B','start':120,'end':10800,'route':'local','visual':'web'}]
        for stage,roles in REQUIRED.items():
            files={}
            for key in (*roles, *{'board':['sample'], 'prototype':['expect','scene']}.get(stage, [])):
                name=stage+'-'+key
                (self.root/name).write_text(name)
                files[key]=name
            self.m['bundles'][stage]=files
            if stage in ('content','board','final'):
                fp=validate(self.m,self.root,'content',stage)['fingerprint']
                self.m['approvals'][stage]={'fingerprint':fp,'user_message':'TEST fixture approval'}
        self.plan={'batch_id':'sample','operation':'sample','model':'fixture','resolution':'low',
                   'items':[{'shot':'A','seconds':2,'count':1}],'quote_max':6}
        self.sign()

    def sign(self):
        fp=validate(self.m,self.root,'refine','prototype')['fingerprint']
        self.m['batch']={'plan':self.plan,'status':'prepared','approval':{
            'fingerprint':digest([fp,self.plan]),'user_message':'TEST','ceiling':6}}

    def call(self,action):return validate(self.m,self.root,action)
    def blocked(self,action):
        with self.assertRaises((ValueError,KeyError)):self.call(action)

    def test_complete(self):
        for stage in ('content','storyboard','prototype','refine','paid','import','deliver'):
            self.assertEqual(self.call(stage)['check'],'pass')
    def test_no_generated_animation_by_default(self):
        self.m['brief'].pop('animation_request')
        self._fixture_approval('content')
        with self.assertRaisesRegex(ValueError,'动画'):
            self._fixture_approval('board')
        self.m['shots'][0].update(route='local',visual='puppet')
        with self.assertRaisesRegex(ValueError,'画面'):
            self._fixture_approval('board')
        self.m['shots'][0]['visual']='geometry'
        self._fixture_approval('board')
        self.assertEqual(self.call('prototype')['check'],'pass')

    def test_retime_after_actual_voice_keeps_content_and_visual_approval(self):
        self.m['duration_frames'] += 10
        self.m['shots'][-1]['end'] += 10
        self.assertEqual(self.call('refine')['check'],'pass')
        self.blocked('paid')
        self.blocked('final')
        self.m['shots'][-1]['visual']='footage'
        self.blocked('prototype')

    def test_old_and_new_deliveries_both_need_checks(self):
        for action in ('final','import','deliver'):
            self.quality.side_effect=ValueError('实测失败')
            with self.assertRaisesRegex(ValueError,'实测失败'):
                self.call(action)
        with self.assertRaisesRegex(ValueError,'实测失败'):
            self._fixture_approval('final')

    def test_combined_board_needs_real_sample(self):
        self.m['bundles']['board'].pop('sample')
        self.blocked('prototype')
    def test_film_needs_playable_preview_but_no_browser(self):
        self.m['brief']['presentation']='film'
        self.blocked('storyboard')  # Scope change invalidates the earlier approval.
        for stage in ('content','board'):
            fp=validate(self.m,self.root,'content',stage)['fingerprint']
            self.m['approvals'][stage]['fingerprint']=fp
        proto=self.m['bundles']['prototype']
        proto.pop('browser')
        self.blocked('refine')
        (self.root/'cut.mp4').write_bytes(b'fixture')
        proto['preview']='cut.mp4'
        self.assertEqual(self.call('refine')['check'],'pass')
        final=self.m['bundles']['final']
        final.pop('browser')
        self.m['approvals']['final']['fingerprint']=validate(self.m,self.root,'content','final')['fingerprint']
        self.assertEqual(self.call('deliver')['check'],'pass')
        final.pop('qa')
        self.blocked('deliver')
    def test_combined_preserves_browser_requirement(self):
        self.m['bundles']['prototype'].pop('browser')
        self.blocked('refine')
    def test_unknown_presentation(self):
        self.m['brief']['presentation']='automatic'
        self.blocked('content')

    def _fixture_approval(self, stage):
        fp = validate(self.m, self.root, 'content', stage)['fingerprint']
        self.m['approvals'][stage] = {'fingerprint':fp, 'user_message':'TEST fixture approval'}

    def _silent_film(self):
        brief, bundles = self.m['brief'], self.m['bundles']
        brief.update(presentation='film', text_roles=[], narration=False)
        brief.pop('fonts')
        for stage in ('content','board','final'):
            bundles[stage].pop('transcript')
        bundles['board'].pop('tech_audio_plan')
        bundles['final'].pop('browser')
        bundles['prototype'].pop('browser')
        (self.root/'rough.mp4').write_bytes(b'fixture')
        bundles['prototype']['preview']='rough.mp4'

    def test_silent_film_keeps_approval_chain(self):
        self._silent_film()
        for stage, action in [('content','storyboard'),('board','prototype'),('final','import')]:
            self.blocked(action)
            self._fixture_approval(stage)
            self.assertEqual(self.call(action)['check'],'pass')
        self.assertEqual(self.call('deliver')['check'],'pass')
        self.blocked('paid')  # Old batch approved for a different scope.
        self.sign()
        self.assertEqual(self.call('paid')['check'],'pass')
        self.m['shots'][0]['end'] = 119
        self.m['shots'][1]['start'] = 119
        self.blocked('paid')

    def test_final_without_editor_still_checks_approval_issues_and_sources(self):
        self._silent_film()
        self.m['bundles'].pop('editor')
        for stage in ('content','board'):
            self._fixture_approval(stage)
        self.blocked('final')
        self._fixture_approval('final')
        self.assertEqual(self.call('final')['check'], 'pass')
        self.blocked('deliver')  # Editor delivery preserves its own requirements.
        self.m['open_issues'] = ['unreadable']
        self.blocked('final')
        self.m['open_issues'] = []
        (self.root/'final-video').write_text('replacement')
        self.blocked('final')

    def test_labeled_copy_of_film_is_not_a_classroom(self):
        files = self.m["bundles"]["final"]
        video = self.root / files["video"]
        (self.root / files["browser"]).write_bytes(video.read_bytes())
        with self.assertRaisesRegex(ValueError, "distinct artifacts"):
            self._fixture_approval("final")
        files["browser"] = files["video"]
        with self.assertRaisesRegex(ValueError, "distinct artifacts"):
            self._fixture_approval("final")

    def test_final_combined_still_needs_classroom_version(self):
        self.m['bundles'].pop('editor')
        self.assertEqual(self.call('final')['check'], 'pass')
        self.m['bundles']['final'].pop('browser')
        self.blocked('final')

    def test_silent_film_requires_visual_assets_and_qa(self):
        self._silent_film()
        for stage, fields in [('content',['outline','script']), ('board',['frames','shot_script','design']),
                              ('prototype',['timeline','preview']), ('final',['qa','video'])]:
            bundle = self.m['bundles'][stage]
            for field in fields:
                with self.subTest(stage=stage, field=field):
                    value = bundle.pop(field)
                    with self.assertRaisesRegex(ValueError, 'incomplete '+stage+' bundle'):
                        validate(self.m,self.root,'content',stage)
                    bundle[field] = value
            if stage != 'prototype':
                self._fixture_approval(stage)

    def test_title_only_and_narration_are_independent(self):
        self.m['brief'].update(text_roles=['title'], fonts={'title':'黑体','group':'custom','reason':'指定标题字'})
        self.blocked('storyboard')
        self._fixture_approval('content')
        self.assertEqual(self.call('storyboard')['check'],'pass')
        self.m['brief']['narration']=False
        self.blocked('storyboard')
        self._fixture_approval('content')
        (self.root/'content-transcript').write_text('new optional file')
        self.blocked('storyboard')

    def test_no_text_still_needs_voice_when_present_or_unspecified(self):
        self.m['brief'].update(text_roles=[],fonts={})
        self.m['bundles']['content'].pop('transcript')
        for explicit in (False, True):
            if explicit:
                self.m['brief']['narration']=True
            with self.assertRaisesRegex(ValueError,'incomplete content bundle'):
                self._fixture_approval('content')

    def test_rejects_invalid_role_or_narration_declarations(self):
        b=self.m['brief']
        for roles in ('title',None,True,10,{},[''],[' title'],[True],[[]],['group'],
                      ['title','title'],['title','not-configured']):
            with self.subTest(roles=roles):
                b['text_roles']=roles
                self.blocked('content')
        b['text_roles']=[]
        for value in ('false',None,0,1,{},[]):
            with self.subTest(narration=value):
                b['narration']=value
                self.blocked('content')
        b['narration']=False
        b['fonts']=None
        self.blocked('content')

    def test_silent_combined_still_needs_browser(self):
        self._silent_film()
        self.m['brief']['presentation']='combined'
        for stage in ('content','board'):
            self._fixture_approval(stage)
        self.blocked('refine')

    def test_ratio(self): self.assertEqual(self.call('refine')['external_seconds'],2)
    def test_no_approval(self):
        self.m['approvals'].pop('content');self.blocked('storyboard')
    def test_missing_font(self):
        self.m['brief']['fonts']['title']=' ';self.blocked('content')
    def test_bad_duration(self):
        self.m['duration_frames']=False;self.blocked('content')
    def test_replaced_image(self):
        (self.root/'board-frames').write_text('new image');self.blocked('prototype')
    def test_missing_sources(self):
        (self.root/'editor-sources').unlink();self.blocked('deliver')
    def test_external_path(self):
        self.m['bundles']['content']['outline']='../secret';self.blocked('storyboard')
    def test_gap(self):
        self.m['shots'][1]['start']+=1;self.blocked('prototype')
    def test_duplicate(self):
        self.m['shots'][1]['id']='A';self.blocked('prototype')
    def test_incomplete_timeline(self):
        self.m['shots'][1]['end']-=1;self.blocked('prototype')
    def test_stale_batch(self):
        self.plan['resolution']='HD';self.blocked('paid')
    def test_over_budget(self):
        self.m['batch']['approval']['ceiling']=5;self.blocked('paid')
    def test_unknown_price(self):
        self.plan['quote_max']=None;self.sign();self.blocked('paid')
        self.m['batch']['approval']['accept_actual']=True;self.call('paid')
    def test_unknown_multiple(self):
        self.plan['quote_max']=None;self.plan['items'][0]['count']=2;self.sign()
        self.m['batch']['approval']['accept_actual']=True;self.blocked('paid')
    def test_unknown_submission(self):
        self.m['batch']['status']='unknown';self.blocked('paid')
    def test_unresolved_final(self):
        self.m['open_issues']=['lip sync'];self.blocked('import')
    def test_revised_final(self):
        (self.root/'final-video').write_text('v2');self.blocked('import')
    def test_import_requires_approval(self):
        self.m['approvals'].pop('final');self.blocked('import')

if __name__=='__main__':unittest.main()
