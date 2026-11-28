#!/usr/bin/env python3
"""Offline syntax, structured-data, Markdown-link and diagram checks."""
from pathlib import Path
import ast,json,re,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
def main():
    errors=[];counts={'python':0,'json':0,'markdown':0,'svg':0}
    for path in ROOT.rglob('*'):
        if not path.is_file() or any(x in path.relative_to(ROOT).parts for x in ['.git','node_modules','.venv','reels','__pycache__']):continue
        try:
            if path.suffix=='.py':ast.parse(path.read_text());counts['python']+=1
            elif path.suffix=='.json':json.loads(path.read_text());counts['json']+=1
            elif path.suffix=='.svg':ET.parse(path);counts['svg']+=1
            elif path.suffix=='.md':
                counts['markdown']+=1
                for target in re.findall(r'\]\(([^)]+)\)',path.read_text()):
                    if '://' in target or target.startswith('#'):continue
                    if not (path.parent/target.split('#')[0]).exists():errors.append(f'{path.relative_to(ROOT)}: missing {target}')
        except (SyntaxError,ValueError,ET.ParseError) as exc:errors.append(f'{path.relative_to(ROOT)}: {type(exc).__name__}')
    source=(ROOT/'docs/workflow.mmd').read_text().strip()
    if source not in (ROOT/'docs/WORKFLOW.md').read_text():errors.append('Mermaid file differs from workflow guide')
    for name in ['workflow','architecture']:
        if not (ROOT/'docs/images'/(name+'.png')).is_file():errors.append('Missing diagram PNG: '+name)
    print(json.dumps({'checked':counts,'errors':errors},indent=2));return bool(errors)
if __name__=='__main__':raise SystemExit(main())
