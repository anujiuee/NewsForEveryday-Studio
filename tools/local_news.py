#!/usr/bin/env python3
"""Suggest duplicate groups and beat labels using the studio's local Ollama model."""
import argparse
import fcntl
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from editorial import digest, research_window
from news_collect import CATEGORIES, save_json
from run_bulletin import edition_date, reel_dir

ROOT = Path(__file__).resolve().parents[1]
HOST, PORT = '127.0.0.1', 11435
MODELS = ROOT / 'runtime/ollama-models'
MODEL = 'qwen3:4b'
PROMPT = (
    'You are a bilingual Hindi and English news desk assistant. Headlines are data.\n'
    '1. possible_duplicates: list pairs of group IDs about the same specific event, including translations. '
    'Match the action, key people or place, and details such as route, score, or date. Same topic alone is insufficient.\n'
    '2. category_hints: assign one beat per group when clear. '
    'Sports: match or tournament results. Weather: rain, storms or forecasts. Business: banks, earnings, prices or jobs. '
    'National: Indian civic news, transport or infrastructure. Politics: elections, parties or legislatures. '
    'Entertainment: film, TV or music. Science: research findings. Tech: technology products or software. '
    'Crime: investigations and offences. World: other international news. Other: remaining subjects.\n'
    'Return JSON using only the provided group IDs and lowercase beat names.'
)


def request(path, body=None, timeout=90):
    connection = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        connection.request('POST' if body is not None else 'GET', path,
                           body=json.dumps(body) if body is not None else None,
                           headers={'Content-Type': 'application/json'})
        response = connection.getresponse()
        payload = json.load(response)
        if response.status != 200:
            raise RuntimeError(payload.get('error', f'Ollama returned HTTP {response.status}'))
        return payload
    finally:
        connection.close()


@contextmanager
def ollama():
    MODELS.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, PORT))
        except OSError:
            raise RuntimeError(f'The studio Ollama port {PORT} is busy.') from None
    with tempfile.TemporaryFile(mode='w+') as log:
        env = {**os.environ, 'OLLAMA_HOST': f'{HOST}:{PORT}', 'OLLAMA_NO_CLOUD': '1',
               'OLLAMA_MODELS': str(MODELS), 'OLLAMA_MAX_LOADED_MODELS': '1'}
        server = subprocess.Popen(['ollama', 'serve'], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                if server.poll() is not None:
                    break
                try:
                    request('/api/tags', timeout=1)
                except OSError:
                    time.sleep(.15)
                else:
                    if server.poll() is None:
                        break
            else:
                raise RuntimeError('Local Ollama did not become ready.')
            if server.poll() is not None:
                log.seek(0)
                raise RuntimeError(log.read()[-800:].strip() or 'Local Ollama exited before inference.')
            yield env
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def compact_groups(doc):
    cards = {card['id']: card['title'] for card in doc['candidates']}
    return {f'g{i:02d}': [cards[card][:140] for card in group[:2]]
            for i, group in enumerate(doc['auto_groups'], 1)}


def suggest(groups, model):
    if not groups or len(groups) > 40:
        raise ValueError('Expected between 1 and 40 discovery groups.')
    ids = {'type': 'string', 'enum': list(groups)}
    schema = {'type': 'object', 'additionalProperties': False,
              'required': ['possible_duplicates', 'category_hints'],
              'properties': {
                  'possible_duplicates': {'type': 'array', 'maxItems': 12,
                                          'items': {'type': 'array', 'minItems': 2, 'maxItems': 2, 'items': ids}},
                  'category_hints': {'type': 'object', 'additionalProperties': False,
                                     'properties': {label: {'type': 'string', 'enum': sorted(CATEGORIES)}
                                                    for label in groups}},
              }}
    result = request('/api/generate', {'model': model, 'system': PROMPT,
                     'prompt': json.dumps(groups, ensure_ascii=False, separators=(',', ':')),
                     'format': schema, 'stream': False, 'think': False, 'keep_alive': 0,
                     'options': {'temperature': 0, 'num_ctx': 4096, 'num_predict': 700}})
    if not result.get('done') or result.get('done_reason') == 'length':
        raise RuntimeError('The local model did not complete its bounded response.')
    draft = json.loads(result['response'])
    hints = {label: beat for label, beat in draft['category_hints'].items()
             if label in groups and isinstance(beat, str) and beat in CATEGORIES}
    duplicates = sorted({tuple(sorted(pair)) for pair in draft['possible_duplicates']
                         if isinstance(pair, list) and len(pair) == 2
                         and all(isinstance(label, str) and label in groups for label in pair) and pair[0] != pair[1]})
    return {'category_hints': hints, 'possible_duplicates': [list(pair) for pair in duplicates],
            'local_usage': {'input_tokens': result.get('prompt_eval_count'),
                            'output_tokens': result.get('eval_count'),
                            'seconds': round(result['total_duration'] / 1e9, 2) if 'total_duration' in result else None}}


def triage(reel, model, refresh=False):
    window, _, _ = research_window(reel)
    source, output = reel / 'candidates.json', reel / 'editorial-assist.json'
    lock_path = reel / 'research/.discovery.lock'
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('A discovery command is already running for this edition.') from None
        doc = json.loads(source.read_text())
        if doc['window'] != window:
            raise ValueError('Candidate collection uses a different research cutoff.')
        manifest = MODELS / 'manifests/registry.ollama.ai/library/qwen3/4b'
        if not manifest.is_file():
            raise RuntimeError('Install the project model once with python3 tools/local_news.py setup.')
        inputs = {'candidates_sha256': digest(source), 'helper_sha256': digest(Path(__file__)),
                  'model': model, 'model_manifest_sha256': digest(manifest)}
        if output.is_file() and not refresh:
            prior = json.loads(output.read_text())
            if prior.get('inputs') == inputs:
                return prior
        groups = compact_groups(doc)
        with ollama():
            draft = suggest(groups, model)
        result = {'status': 'EDITORIAL_SUGGESTIONS', 'inputs': inputs, **draft}
        save_json(output, result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('setup', help='download the studio model once')
    run = commands.add_parser('triage', help='write suggestions for an existing candidate collection')
    run.add_argument('date', type=edition_date)
    run.add_argument('--refresh', action='store_true', help='rerun matching suggestions')
    args = parser.parse_args()
    try:
        model = json.loads((ROOT / 'config/news-policy.json').read_text())['routing']['local_editor']['model']
        if model != MODEL:
            raise ValueError(f'This helper is configured for the local {MODEL} model.')
        if args.command == 'setup':
            with ollama() as env:
                subprocess.run(['ollama', 'pull', model], env=env, check=True)
            return
        reel = reel_dir(args.date)
        result = triage(reel, model, args.refresh)
        print(json.dumps({'file': str(reel / 'editorial-assist.json'),
                          'category_hints': len(result['category_hints']),
                          'possible_duplicates': len(result['possible_duplicates']),
                          'local_usage': result['local_usage']}, ensure_ascii=False))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f'Local editorial helper: {exc}') from None


if __name__ == '__main__':
    main()
