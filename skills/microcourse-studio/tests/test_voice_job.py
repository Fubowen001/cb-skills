from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from voice_job import prepare


class VoiceJobTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id='r1',role='旁白',tts_text='点皮撇，向右。',captions=['点 P′，','向右。']),
                     dict(id='r2',role='学生',tts_text='右边。',captions=['右边。'])]
        self.roles = {'旁白':dict(kind='narrator'), '学生':dict(kind='character',voice='example')}

    def test_preserves_split_and_only_uses_needed_roles(self):
        job = prepare(self.rows,self.roles,['r1'])
        self.assertEqual(list(job['roles']),['旁白'])
        self.assertEqual(job['roles']['旁白']['voice'],'longanlingxin')
        self.assertEqual(job['lines'],[dict(id='r1',role='旁白',text='点 P′，向右。',spoken_text='点皮撇，向右。')])
        self.assertEqual(len(self.rows[0]['captions']),2)

    def test_rejects_partial_or_repeated_selection(self):
        for selection in [['r1','missing'],['r2','r2']]:
            with self.assertRaises(ValueError):
                prepare(self.rows,self.roles,selection)

    def test_uncaptioned_speech_preserves_original_and_online_constraints(self):
        self.rows[0].update(captions=[], text='点 P′，向右。')
        job = prepare(self.rows, self.roles, ['r1'])
        self.assertEqual(job['lines'], [dict(id='r1', role='旁白', text='点 P′，向右。',
                                             spoken_text='点皮撇，向右。')])
        self.assertEqual(job['model'], 'qwen-audio-3.0-tts-plus')
        self.rows[0]['provider'] = 'offline'
        with self.assertRaises(ValueError):
            prepare(self.rows, self.roles)

    def test_never_defaults_character_or_imports_old_backend(self):
        for spec in [dict(kind='character'),dict(kind='character',voice='example',mode='legacy')]:
            with self.assertRaises(ValueError):
                prepare(self.rows,{'学生':spec},['r2'])
        for k,v in [('voice','mismatch'),('provider','offline'),('model','unknown'),('id','../r2')]:
            with self.assertRaises(ValueError):
                prepare([{**self.rows[1],k:v}],self.roles)

    def test_id_based_text(self):
        self.rows[1].update(text='原句',delivery='回应')
        job = prepare(self.rows,self.roles,['r2','r1'])
        self.assertEqual([r['id'] for r in job['lines']],['r1','r2'])
        self.assertEqual(job['lines'][1]['text'],'原句')
        self.assertEqual(job['lines'][1]['delivery'],'回应')
        self.assertEqual(job['candidates'],1)
