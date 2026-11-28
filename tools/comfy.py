#!/usr/bin/python3
"""Generate supporting artwork locally with DreamShaper XL Lightning."""
from public_runtime import runtime_path
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import time
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
COMFY = Path(runtime_path('COMFYUI_DIR'))
MODEL = 'DreamShaperXL_Lightning-SFW.safetensors'
URL = 'http://127.0.0.1:8188'


def api(route, data=None, timeout=30):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(URL + route, data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def release_ollama():
    try:
        tags = json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/ps', timeout=3))
    except OSError:
        return
    for model in tags['models']:
        req = urllib.request.Request('http://127.0.0.1:11434/api/generate',
            data=json.dumps({'model': model['name'], 'keep_alive': 0}).encode(),
            headers={'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=90).close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--prompt-file', type=Path)
    parser.add_argument('--negative-prompt-file', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--width', type=int, default=832)
    parser.add_argument('--height', type=int, default=1216)
    args = parser.parse_args()
    checkpoint = COMFY / 'models/checkpoints' / MODEL
    if args.check:
        print(json.dumps({'comfyui': str(COMFY), 'python_exists': (COMFY / '.venv/bin/python').exists(),
                          'checkpoint': MODEL, 'checkpoint_exists': checkpoint.exists(),
                          'bytes': checkpoint.stat().st_size if checkpoint.exists() else 0}))
        return
    if not args.prompt_file or not args.output:
        parser.error('--prompt-file and --output are required')
    if not checkpoint.exists():
        raise SystemExit('Image checkpoint is missing or the download is incomplete.')
    if args.output.exists():
        parser.error('Output exists. Choose a new image filename.')
    if min(args.width, args.height) < 256 or args.width % 64 or args.height % 64 or args.width * args.height > 1100000:
        parser.error('Use dimensions divisible by 64, at least 256, up to 1.1 megapixels on this GPU.')
    prompt = args.prompt_file.read_text().strip()
    negative = args.negative_prompt_file.read_text().strip() if args.negative_prompt_file else 'text, letters, watermark, logo, blurry, low quality, distorted objects, cluttered composition'
    if not prompt:
        parser.error('Prompt file is empty')
    seed = args.seed if args.seed is not None else random.randrange(2**32)
    graph = {
        '1': {'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':MODEL}},
        '2': {'class_type':'CLIPTextEncode','inputs':{'text':prompt,'clip':['1',1]}},
        '3': {'class_type':'CLIPTextEncode','inputs':{'text':negative,'clip':['1',1]}},
        '4': {'class_type':'EmptyLatentImage','inputs':{'width':args.width,'height':args.height,'batch_size':1}},
        '5': {'class_type':'KSampler','inputs':{'model':['1',0],'positive':['2',0],'negative':['3',0],'latent_image':['4',0],
              'seed':seed,'steps':8,'cfg':2.0,'sampler_name':'dpmpp_sde','scheduler':'karras','denoise':1.0}},
        '6': {'class_type':'VAEDecode','inputs':{'samples':['5',0],'vae':['1',2]}},
        '7': {'class_type':'SaveImage','inputs':{'images':['6',0],'filename_prefix':'newsforeveryday/art'}},
    }
    owned = None
    log = None
    try:
        release_ollama()
        try:
            api('/system_stats', timeout=3)
        except OSError:
            log = open(ROOT / 'setup-evidence/comfyui.log', 'ab')
            owned = subprocess.Popen([str(COMFY / '.venv/bin/python'), 'main.py', '--listen', '127.0.0.1',
                    '--port', '8188', '--lowvram', '--fp32-vae', '--preview-method', 'none'],
                    cwd=COMFY, env=os.environ.copy(), stdout=log, stderr=log, start_new_session=True)
            for _ in range(180):
                if owned.poll() is not None:
                    raise RuntimeError('ComfyUI failed to start; see setup-evidence/comfyui.log')
                try:
                    api('/system_stats', timeout=2)
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError('ComfyUI startup timed out')
        result = api('/prompt', {'prompt': graph})
        if 'prompt_id' not in result:
            raise RuntimeError('ComfyUI rejected workflow: ' + json.dumps(result)[:1000])
        prompt_id = result['prompt_id']
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            history = api('/history/' + prompt_id).get(prompt_id)
            if history:
                status = history.get('status', {})
                if status.get('status_str') == 'error':
                    raise RuntimeError('Image generation failed: ' + json.dumps(status)[:2000])
                outputs = history.get('outputs', {}).get('7', {}).get('images', [])
                if outputs:
                    query = urllib.parse.urlencode(outputs[0])
                    with urllib.request.urlopen(URL + '/view?' + query, timeout=60) as response:
                        image = response.read()
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_bytes(image)
                    meta = {'model':MODEL, 'local':True, 'seed':seed, 'width':args.width,
                            'height':args.height, 'workflow':graph, 'output':str(args.output.resolve())}
                    args.output.with_suffix('.image.json').write_text(json.dumps(meta, indent=2)+'\n')
                    print(json.dumps({k:v for k,v in meta.items() if k != 'workflow'}))
                    return
            time.sleep(2)
        raise RuntimeError('Image generation exceeded 20 minutes; check ComfyUI logs')
    finally:
        if owned is not None:
            owned.terminate()
            try:
                owned.wait(timeout=20)
            except subprocess.TimeoutExpired:
                owned.kill()
                owned.wait(timeout=10)
        else:
            try:
                api('/free', {'unload_models':True, 'free_memory':True})
            except OSError:
                pass
        if log:
            log.close()


if __name__ == '__main__':
    main()
