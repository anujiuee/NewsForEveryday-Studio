"""Daily editorial and lip-sync gate regressions using only temporary fixtures."""
import copy
import datetime as dt
import io
import json
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import local_news
import news_collect
import run_bulletin
from editorial import (EDITION_DIRS, IST, bulletin_seconds, digest, duration_in_range, narration_lines,
                       require_bulletin_duration, top_news_badge, validate_edition)
from qa_reel import asr_segments, edition_render_evidence, lip_sync_evidence, overall


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False))


class DailyBulletin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        today = dt.datetime.now(IST).date().isoformat()
        with patch.object(run_bulletin, 'ROOT', self.root), redirect_stdout(io.StringIO()):
            run_bulletin.cmd_new(SimpleNamespace(date=today))
        self.reel = self.root / 'reels' / today
        self.doc = json.loads((self.reel / 'stories.json').read_text())
        start = dt.datetime.fromisoformat(self.doc['window']['start_utc'])
        end = dt.datetime.fromisoformat(self.doc['window']['end_utc'])
        for i in range(10):
            event = start + dt.timedelta(hours=1, minutes=i)
            quote = 'The fixture opened at ' + event.isoformat()
            sources = []
            for role in ('primary', 'independent'):
                url = f'https://{role}.example/story-{i}'
                snapshot = self.reel / 'research/evidence' / f'{role}-{i}.json'
                save(snapshot, {'url': url, 'retrieved_at': end.isoformat(), 'text': quote})
                sources.append({'role': role, 'name': role, 'organization': role, 'url': url,
                                'published': event.isoformat(), 'retrieved_at': end.isoformat(),
                                'snapshot': str(snapshot.relative_to(self.reel)),
                                'snapshot_sha256': digest(snapshot), 'excerpt': quote})
            self.doc['stories'].append({'id': f's{i}', 'event_key': f'fixture-{i}', 'headline': f'नमूना {i}',
                                        'category': 'देश', 'place': 'नमूना', 'narration': f'यह नमूना {i} है।',
                                        'verification': 'CONFIRMED_IN_WINDOW', 'event_at': event.isoformat(),
                                        'event_timestamp_quote': quote, 'sources': sources, 'image': {'kind': 'generated'}})

    def test_creates_structure_and_validates_ten(self):
        self.assertTrue(all((self.reel / name).is_dir() for name in EDITION_DIRS))
        self.assertFalse(list(self.reel.rglob('*.mp4')))
        save(self.reel / 'stories.json', self.doc)
        self.assertEqual(run_bulletin.prepare_script(self.reel), self.doc)
        self.assertEqual(len((self.reel / 'narration.txt').read_text().splitlines()), 12)

    def test_daily_runtime_counts_all_transitions_and_enforces_both_limits(self):
        video = json.loads((run_bulletin.ROOT / 'config/news-policy.json').read_text())['video']
        self.assertEqual(bulletin_seconds([3, *([10.45] * 10), 2]), video['target_duration_seconds'])
        for seconds in (110, 115, 119.999):
            with self.subTest(seconds=seconds):
                self.assertTrue(duration_in_range(seconds, video))
        for seconds in (109.999, 120, 120.001, None):
            with self.subTest(seconds=seconds):
                self.assertFalse(duration_in_range(seconds, video))
        with self.assertRaisesRegex(SystemExit, 'add verified context'):
            require_bulletin_duration(109, video, 'Narration with transitions', narration=True)
        with self.assertRaisesRegex(SystemExit, 'shorten the narration'):
            require_bulletin_duration(120, video, 'Narration with transitions', narration=True)

    def test_old_event_fails_even_with_recent_articles(self):
        self.doc['stories'][0]['event_at'] = '2020-02-01T10:00:00+00:00'
        self.assertIn('event is outside', ' '.join(validate_edition(self.reel, self.doc)))

    def test_duplicate_topic_same_event_key_is_rejected(self):
        self.doc['stories'][1]['event_key'] = self.doc['stories'][0]['event_key']
        self.assertIn('duplicate event_key', ' '.join(validate_edition(self.reel, self.doc)))

    def test_rejects_date_only_naive_future_and_shortfall(self):
        for event in ('2026-11-29', '2026-11-29T09:15:00', '2200-01-01T00:00:00+00:00'):
            doc = copy.deepcopy(self.doc)
            doc['stories'][0]['event_at'] = event
            self.assertTrue(validate_edition(self.reel, doc))
        self.doc['stories'].pop()
        self.assertIn('Exactly 10', ' '.join(validate_edition(self.reel, self.doc)))

    def test_rejects_changed_cutoff_or_source(self):
        changed = copy.deepcopy(self.doc)
        changed['window']['start_utc'] = self.doc['window']['end_utc']
        self.assertIn('original research cutoff', ' '.join(validate_edition(self.reel, changed)))
        source = self.doc['stories'][0]['sources'][0]
        (self.reel / source['snapshot']).write_text('edited after capture')
        self.assertIn('snapshot hash mismatch', ' '.join(validate_edition(self.reel, self.doc)))

    def test_rejects_unverified_same_publisher_and_missing_timestamp_quote(self):
        story = self.doc['stories'][0]
        story['verification'] = 'FLAGGED'
        story['sources'][1]['organization'] = story['sources'][0]['organization']
        failure = ' '.join(validate_edition(self.reel, self.doc))
        self.assertIn('CONFIRMED_IN_WINDOW', failure)
        self.assertIn('different publishers', failure)
        story['sources'][1]['organization'] = 'independent'
        story['event_timestamp_quote'] = 'a quote that never appeared'
        self.assertIn('must appear', ' '.join(validate_edition(self.reel, self.doc)))

    def test_sync_requires_bound_full_coverage_and_rejects_bad_offset(self):
        video = self.reel / 'render' / 'fixture.bin'
        video.write_bytes(b'placeholder, not a video')
        policy = {'lip_sync_max_local_offset_ms': 40, 'lip_sync_min_confidence': 3}
        self.assertFalse(lip_sync_evidence(video, 32, policy)[0])
        summary = {'start_s': 0, 'seconds': 32, 'offset_ms': 0, 'confidence': 5}
        spans = [{**summary, 'scope': 'local span', 'seconds': 8, 'start_s': start} for start in range(0, 32, 8)]
        report = {'video_sha256': digest(video), 'windows': [summary, *spans]}
        sidecar = video.with_suffix('.sync.json')
        save(sidecar, report)
        self.assertTrue(lip_sync_evidence(video, 32, policy)[0])
        report['windows'] = [summary, *spans[:3], {**spans[3], 'start_s': 23.8}]
        save(sidecar, report)
        self.assertTrue(lip_sync_evidence(video, 32, policy)[0])
        report['windows'].pop()
        save(sidecar, report)
        self.assertIn('through the end', lip_sync_evidence(video, 32, policy)[1])
        spans[1]['offset_ms'] = 80
        report['windows'] = [summary, *spans]
        save(sidecar, report)
        self.assertFalse(lip_sync_evidence(video, 32, policy)[0])
        self.assertEqual(overall({'checks': {}, 'human': {'lipsync': 'fail'}}), 'FAIL')

    def test_calibration_reuses_shift_only_for_the_same_audio_and_portrait(self):
        track, portrait = self.reel / 'audio/fixture', self.reel / 'images/fixture'
        track.write_bytes(b'first narration')
        portrait.write_bytes(b'approved portrait')
        preset = {'conditioning_shift_frames': 1, 'calibration_seconds': 8}
        options = run_bulletin.calibration_options(track, portrait, preset, {}, 3.5, 60, at=17.2, shift=-1)
        self.assertEqual(run_bulletin.calibration_options(track, portrait, preset, options, 3.5, 60), options)
        track.write_bytes(b'revised narration')
        fresh = run_bulletin.calibration_options(track, portrait, preset, options, 3.5, 60)
        self.assertEqual(fresh['shift_frames'], 1)
        self.assertNotEqual(fresh['start'], options['start'])
        with self.assertRaises(SystemExit):
            run_bulletin.calibration_options(track, portrait, preset, {}, 3.5, 60, at=59)

    def test_preview_review_is_bound_to_the_exact_clip(self):
        track, portrait = self.reel / 'audio/fixture', self.reel / 'images/fixture'
        track.write_bytes(b'approved narration')
        portrait.write_bytes(b'approved portrait')
        folder = self.reel / 'lipsync/calibration'
        folder.mkdir()
        clip = folder / 'hindi-preview.mp4'
        clip.write_bytes(b'first preview fixture')
        save(clip.with_suffix('.json'), {'frames': 200})
        save(clip.with_suffix('.sync.json'), {'windows': [{'offset_ms': 0, 'confidence': 5}]})
        policy = {'lip_sync': {'conditioning_shift_frames': 1, 'calibration_seconds': 8},
                  'qa': {'lip_sync_max_local_offset_ms': 40, 'lip_sync_min_confidence': 3}}
        with patch.object(run_bulletin, 'ROOT', self.root), patch.object(run_bulletin, 'stage_inputs'), patch.object(run_bulletin, 'checkpoint'):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_bulletin.calibrate(SimpleNamespace(), self.reel, policy, portrait, track, 3.4, 60), (1, False))
                with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value='REVIEWED'):
                    self.assertEqual(run_bulletin.calibrate(SimpleNamespace(reviewed=True), self.reel, policy, portrait, track, 3.4, 60), (1, True))
                clip.write_bytes(b'changed preview fixture')
                self.assertEqual(run_bulletin.calibrate(SimpleNamespace(), self.reel, policy, portrait, track, 3.4, 60), (1, False))

    def test_rank_only_admits_in_window_independent_events(self):
        candidates = self.reel / 'candidates.json'
        editorial = self.reel / 'editorial.json'
        cards = [{'id': s['id'], 'source': 'inshorts', 'publisher': 'Fixture', 'feed_rank': i + 1,
                  'published_at': self.doc['window']['end_utc']} for i, s in enumerate(self.doc['stories'])]
        save(candidates, {'window': self.doc['window'], 'candidates': cards})
        groups = [{**s, 'group_id': s['id'], 'candidate_ids': [s['id']], 'headline_hi': s['headline'],
                   'hook_hi': 'बदलाव की वजह जानिए।', 'category': 'national', 'scope': 'india', 'sensitive': False,
                   'scores': dict.fromkeys(news_collect.SCORE_FIELDS, 7)} for s in self.doc['stories']]
        weights = {'cross_source_coverage': 12, 'impact_on_common_people': 27, 'curiosity_and_emotional_hook': 20,
                   'relevance_to_indian_hindi_audience': 17, 'freshness': 10,
                   'shareability_and_visual_potential': 12, 'feed_rank_position': 2}
        rules = {'max_politics': 3, 'max_international': 2, 'max_same_state': 2}
        policy = {'discovery': {'ranking': {'weights': weights, 'mix_rules': rules}}}
        args = SimpleNamespace(date=self.reel.name)
        def run_rank():
            save(editorial, {'candidates_sha256': digest(candidates), 'groups': groups})
            with patch.object(news_collect, 'ROOT', self.root), patch.object(news_collect, 'policy', return_value=policy):
                with redirect_stdout(io.StringIO()):
                    code = news_collect.cmd_rank(args)
            return code, json.loads((self.reel / 'ranking.json').read_text())
        code, ready = run_rank()
        self.assertEqual(code, 0)
        self.assertEqual(len(ready['top']), 10)
        self.assertGreater(ready['top'][0]['age_h'], 22)
        groups[0]['event_at'] = '2020-02-01T10:00:00+00:00'
        groups[1]['sources'][1]['organization'] = groups[1]['sources'][0]['organization']
        groups[2]['scores']['hook'] = None
        code, shortfall = run_rank()
        self.assertEqual(code, 1)
        self.assertEqual(len(shortfall['top']), 7)
        self.assertEqual({x['group_id'] for x in shortfall['pending']}, {'s0', 's1', 's2'})

    def test_rank_respects_caps_and_recovers_from_a_greedy_shortfall(self):
        cases = [
            ('top', 'politics', 'international', False),
            ('lead', 'politics', 'india', False),
            ('world', 'world', 'international', False),
            ('closer', 'sports', 'india', False),
            ('crime', 'crime', 'india', True),
        ]
        ranked = [{'group_id': key, 'category': category, 'scope': scope, 'sensitive': sensitive,
                   'score': 100 - rank} for rank, (key, category, scope, sensitive) in enumerate(cases)]
        rules = {'max_politics': 1, 'max_international': 1, 'max_same_state': 1}
        chosen, reserves = news_collect.apply_mix(ranked, rules, 4)
        self.assertEqual([g['group_id'] for g in chosen], ['lead', 'world', 'crime', 'closer'])
        self.assertEqual([g['group_id'] for g in reserves], ['top'])

    def test_top_ten_export_checks_audio_and_caption_order(self):
        ids = [s['id'] for s in self.doc['stories']]
        lines = narration_lines(self.doc)
        rec = {'story_ids': ids, 'opening_title': top_news_badge(len(ids)), 'narration_track_sha256': 'voice',
               'caption_timeline': [{'seg': sid, 'text': line} for sid, line in zip(['intro', *ids, 'outro'], lines)]}
        self.assertEqual(rec['opening_title'], 'टॉप 10')
        self.assertEqual(edition_render_evidence(rec, self.doc, lines, 'voice'), (True, True, True))
        rec['caption_timeline'][3]['seg'] = 'wrong-id'
        rec['opening_title'] = 'टॉप 3'
        self.assertEqual(edition_render_evidence(rec, self.doc, lines, 'different'), (False, False, False))

    def test_visual_edits_reuse_asr_and_changed_takes_are_transcribed(self):
        audio = self.reel / 'audio'
        model_dir = self.root / 'model'
        model_dir.mkdir()
        (model_dir / 'model.bin').write_bytes(b'model')
        (audio / '00-intro.wav').write_bytes(b'voice 1')
        voice = audio / '01-outro.wav'
        voice.write_bytes(b'voice 2')
        engine = Mock()
        engine.transcribe.return_value = ([SimpleNamespace(text='यह खबर है।')], None)
        factory = Mock(return_value=engine)
        inputs = (self.reel, model_dir, ['intro', 'outro'], ['यह खबर है।', 'यह खबर है।'])
        with patch.dict('sys.modules', {'faster_whisper': SimpleNamespace(WhisperModel=factory)}):
            with patch('qa_reel.version', return_value='test'):
                self.assertEqual(asr_segments(*inputs), asr_segments(*inputs))
                self.assertEqual(engine.transcribe.call_count, 2)
                voice.write_bytes(b'voice 3')
                asr_segments(*inputs)
                self.assertEqual(engine.transcribe.call_count, 3)

    def test_local_editor_writes_only_cached_editorial_hints(self):
        collection = self.reel / 'candidates.json'
        save(collection, {'window': self.doc['window'],
                          'candidates': [{'id': 'a', 'title': 'Pune opens new train'},
                                         {'id': 'b', 'title': 'पुणे में नई ट्रेन शुरू'}],
                          'auto_groups': [['a'], ['b']]})
        model_dir = self.root / 'models'
        manifest = model_dir / 'manifests/registry.ollama.ai/library/qwen3/4b'
        manifest.parent.mkdir(parents=True)
        manifest.write_text('model version one')
        model_output = {'category_hints': {'g01': 'national', 'g99': 'world', 'g02': 'unknown'},
                        'possible_duplicates': [['g02', 'g01'], ['g01', 'g02'], ['g01', 'g01'], ['g01', 'g99']]}
        fake = {'done': True, 'response': json.dumps(model_output), 'prompt_eval_count': 15, 'eval_count': 9}
        with patch.object(local_news, 'MODELS', model_dir), patch.object(local_news, 'ollama', side_effect=nullcontext):
            with patch.object(local_news, 'request', return_value=fake) as request:
                result = local_news.triage(self.reel, local_news.MODEL)
                self.assertEqual(local_news.triage(self.reel, local_news.MODEL), result)
                request.assert_called_once()
        self.assertEqual(result['category_hints'], {'g01': 'national'})
        self.assertEqual(result['possible_duplicates'], [['g01', 'g02']])
        self.assertFalse((self.reel / 'editorial.json').exists())


if __name__ == '__main__':
    unittest.main()
