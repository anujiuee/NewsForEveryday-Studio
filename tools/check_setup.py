#!/usr/bin/env python3
"""Read-only public installation check. No provider calls or credential contents."""
import ast, json, os, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    syntax=[]
    for p in (ROOT/'tools').rglob('*.py'):
        try: ast.parse(p.read_text())
        except SyntaxError: syntax.append(str(p.relative_to(ROOT)))
    policy=json.loads((ROOT/'config/news-policy.json').read_text())
    try:
        from PIL import features
        raqm=features.check('raqm')
    except ImportError: raqm=False
    checks={'python_syntax_errors':syntax,'ffmpeg':bool(shutil.which('ffmpeg')),'ffprobe':bool(shutil.which('ffprobe')),
      'pillow_raqm':raqm,'sarvam_credential_present':bool(os.environ.get('SARVAM_API_KEY')) or (ROOT/'state/secrets/sarvam.key').is_file(),
      'presenter_present':(ROOT/'presenter/previews/presenter-05.png').is_file(),
      'presenter_approved':policy['approvals']['presenter_identity'],
      'sfx_present':(ROOT/policy['audio']['sfx']).is_file(),
      'musetalk_source_present':(ROOT/'vendor/MuseTalk').is_dir(),
      'musetalk_interpreter_present':(ROOT/'runtime/musetalk-env/bin/python').is_file(),
      'publication_enabled':policy['publication']['enabled'],
      'scope':'Presence only; model inference, complete media and release quality remain unverified.'}
    print(json.dumps(checks,indent=2));return int(bool(syntax))
if __name__=='__main__':raise SystemExit(main())
