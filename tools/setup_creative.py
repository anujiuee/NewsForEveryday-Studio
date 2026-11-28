#!/usr/bin/env python3
"""Generate setup concepts on authorized free routes; never print credentials."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/lib'))
from transport import FreeRouterClient, parsed_reply

(ROOT/'branding').mkdir(exist_ok=True)
(ROOT/'presenter').mkdir(exist_ok=True)
client = FreeRouterClient(ROOT / 'state/creative')
prompt = '''Return JSON only with keys logo_concepts (two objects: id, name, motif,
geometry_description), presenter_prompt, voice_test_text_hi, transition_sound.
Design an original News for Everyday Hindi news identity. Approved palette navy
and red, exact logo words NEWS and हिंदी. Logo must stay legible as a tiny circular
profile image; no copied broadcaster marks, flags, LIVE or unearned trust claims.
Concept one a minimal globe/broadcast mark; concept two a simple microphone mark.
Presenter: original adult Indian woman, professional solid navy kurta/jacket,
front-facing chest-up, neutral attentive expression, unobstructed mouth, natural
skin, clean blue newsroom, not resembling any real anchor, no text or logos.
Provide a detailed ComfyUI portrait prompt in English. Do not select a presenter
name, since identity needs user approval. Hindi voice test: about 15 seconds,
clearly an unpublished technical sample, no actual news or invented current facts;
include a number, proper place name and the term AI for pronunciation checking.
Describe an original restrained 0.4-second news separator that can be synthesised
locally, with frequencies, fade and peak amplitude; no copied tune. No paid tools.'''
record = client.request('news_setup_creative', [{'role':'system','content':'You are a careful Hindi-news art director. Return valid JSON, no markdown.'},{'role':'user','content':prompt}], max_tokens=1500)
data = parsed_reply(record)
(ROOT/'branding/creative-direction.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
(ROOT/'presenter/portrait-prompt.txt').write_text(data['presenter_prompt']+'\n')
(ROOT/'presenter/voice-test-hi.txt').write_text(data['voice_test_text_hi']+'\n')
review = client.request('news_setup_review', [{'role':'system','content':'Independently review this original Hindi-news setup. Return JSON with verdict PASS or FAIL, issues, and explanation. Check user scope, original branding, no claims of live or verified news, short pronunciation test, original adult presenter, and restrained original sound.'},{'role':'user','content':json.dumps(data,ensure_ascii=False)}],family='review',max_tokens=800,exclude_routes={(record['actual_route']['platform'],record['actual_route']['model'])})
result=parsed_reply(review)
(ROOT/'branding/creative-review.json').write_text(json.dumps({'review':result,'creator_route':record['actual_route'],'reviewer_route':review['actual_route'],'creator_receipt':record['id'],'reviewer_receipt':review['id']},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'creative_saved':True,'review':result.get('verdict'),'creator':record['actual_route'],'reviewer':review['actual_route']},ensure_ascii=False))
