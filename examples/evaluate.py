#!/usr/bin/env python3
"""Reproduce three real file round trips over HTTP and retain inspectable outputs.

This is a deterministic integration evaluation, not a human-user study or a
microphone/native-Audition test. It has no network access beyond local loopback.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import sys
import threading
import time
import uuid
from xml.dom import minidom

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from coat.audio import make_demo_wav
from coat.server import make_server
from coat.store import Store


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data, media_type):
    return {'media_type': media_type, 'data_base64': base64.b64encode(data).decode()}


def run(output_root):
    folder = Path(output_root).resolve() / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    folder.mkdir(parents=True, exist_ok=False)
    sources = folder / 'sources'
    sources.mkdir()
    store = Store(folder / 'state')
    server = make_server('127.0.0.1', 0, store=store)
    port = server.server_address[1]
    store.public_url = f'http://127.0.0.1:{port}'
    server.allowed_hosts.add(f'127.0.0.1:{port}')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(method, path, body=None, owner=False):
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
        headers = {'Content-Type': 'application/json'}
        if owner: headers['Authorization'] = 'Bearer ' + store.owner_token
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        raw = response.read()
        value = json.loads(raw) if response.getheader('Content-Type', '').startswith('application/json') else raw
        connection.close()
        if response.status >= 400:
            raise RuntimeError(f'{response.status}: {value}')
        return value

    report = {'protocol_version': 2, 'evaluation': 'deterministic local HTTP round trips', 'cases': [],
              'not_verified': ['independent human usability', 'microphone hardware capture and latency',
                               'native Adobe Audition opening/playback', 'remote HTTPS collaboration']}
    try:
        text_source = sources / 'introduction.md'
        selected = '我们想把复杂的工作拆成更容易一起完成的小部分。'
        prefix, suffix = '# Private draft\r\nAUTHOR_PRIVATE_NOT_SHARED\r\n', '\r\nBudget: PRIVATE_BUDGET_NOT_SHARED\r\n'
        text_source.write_bytes((prefix + selected + suffix).encode())
        text_result = '把一小段工作交给合适的人，再把贡献接回原处。'
        scene_source = sources / 'scene.json'
        scene = {'private': 'PRIVATE_SCENE_NOT_SHARED', 'nodes': {
            'door': {'label': 'opening_01', 'traversable': False, 'position': [1.2, 0, 3]},
            'desk': {'label': 'Desk', 'position': [2, 0, 1]}}, 'edges': [['door', 'desk']]}
        scene_source.write_text(json.dumps(scene, ensure_ascii=False, indent=2))
        song = sources / 'Song.sesx'
        shutil.copyfile(ROOT / 'tests/fixtures/audition_stereo.sesx', song)
        guide = make_demo_wav()
        cases = [
            {'name': 'Rewrite a selected paragraph', 'kind': 'text.replace', 'source': text_source,
             'config': {'max_length': 2000}, 'binding': {'path': str(text_source), 'start': len(prefix), 'end': len(prefix) + len(selected)},
             'result': {'replacement': text_result}, 'assets': {}, 'options': {},
             'expected': (prefix + text_result + suffix).encode(), 'hidden': ['AUTHOR_PRIVATE_NOT_SHARED', 'PRIVATE_BUDGET_NOT_SHARED']},
            {'name': 'Correct invited scene graph attributes', 'kind': 'json.fields', 'source': scene_source,
             'config': {'constraints': {'/nodes/door/label': {'type': 'string', 'maxLength': 80}}},
             'binding': {'path': str(scene_source), 'pointers': ['/nodes/door/label', '/nodes/door/traversable']},
             'result': {'values': {'/nodes/door/label': 'North entrance', '/nodes/door/traversable': True}},
             'assets': {}, 'options': {}, 'hidden': ['PRIVATE_SCENE_NOT_SHARED', 'position', 'edges', 'Desk']},
            {'name': 'Return a recording to an Audition session', 'kind': 'audio.record', 'source': song,
             'config': {'bpm': 120, 'bars': 4, 'beats_per_bar': 4, 'count_in_bars': 1},
             'binding': {'session_path': str(song), 'start_seconds': 16},
             'shared_assets': {'guide.wav': encoded(guide, 'audio/wav')},
             'result': {'take': 'take.wav', 'timing': {'method': 'synthetic-evaluation', 'sample_rate': 48000}},
             'assets': {'take.wav': encoded(guide, 'audio/wav')}, 'options': {'alignment_offset_ms': 125}, 'hidden': []},
        ]
        for case in cases:
            start = time.perf_counter()
            original = case['source'].read_bytes()
            task = store.create_task({'kind': case['kind'], 'adapter_version': 1,
                'title': case['name'], 'instructions': 'Local reproducible evaluation.',
                'config': case['config'], 'assets': case.get('shared_assets', {})}, binding=case['binding'])
            token = task['guest_url'].rsplit('/', 1)[1]
            guest_route = '/api/v2/guest/' + token
            shared = request('GET', guest_route)
            shared_text = json.dumps(shared, ensure_ascii=False)
            assert 'source_binding' not in shared and 'submissions' not in shared
            assert str(case['source']) not in shared_text
            for hidden in case['hidden']: assert hidden not in shared_text, hidden
            for item in shared['assets']:
                assert digest(request('GET', item['url'])) == item['sha256']
            payload = {'submission_key': str(uuid.uuid4()), 'contributor': 'Reproducible programmatic contributor',
                       'note': 'Synthetic fixture; not a human performance.', 'result': case['result'], 'assets': case['assets']}
            submitted = request('POST', guest_route + '/submissions', payload)
            assert request('POST', guest_route + '/submissions', payload)['id'] == submitted['id']
            route = f"/api/v2/owner/tasks/{task['id']}/submissions/{submitted['id']}"
            preview = request('POST', route + '/preview', {'options': case['options']}, owner=True)
            assert all(not Path(item['path']).exists() for item in preview['outputs'])
            review = {'decision': 'accepted', 'preview_id': preview['id']}
            accepted = request('POST', route + '/review', review, owner=True)
            assert accepted['application']['status'] == 'applied', accepted
            outputs = accepted['application']['outputs']
            snapshots = {item['path']: Path(item['path']).stat().st_mtime_ns for item in outputs}
            assert request('POST', route + '/review', review, owner=True) == accepted
            assert snapshots == {path: Path(path).stat().st_mtime_ns for path in snapshots}
            assert case['source'].read_bytes() == original
            for item in outputs:
                assert digest(Path(item['path']).read_bytes()) == item['sha256']
            if case['kind'] == 'text.replace':
                assert Path(outputs[0]['path']).read_bytes() == case['expected']
                assertions = ['Unicode passage replaced', 'outside bytes preserved', 'private surrounding text withheld']
            elif case['kind'] == 'json.fields':
                expected = json.loads(original)
                expected['nodes']['door'].update(label='North entrance', traversable=True)
                assert json.loads(Path(outputs[0]['path']).read_bytes()) == expected
                assertions = ['two invited scalar fields changed', 'all other scene values preserved', 'private scene content withheld']
            else:
                session_path = next(Path(item['path']) for item in outputs if item['path'].endswith('.sesx'))
                take = next(Path(item['path']) for item in outputs if item['path'].endswith('.wav'))
                clips = minidom.parse(str(session_path)).getElementsByTagName('audioClip')
                assert len(clips) == 2
                assert int(clips[-1].getAttribute('startPoint')) == round(15.875 * 48000)
                assert take.read_bytes() == guide
                assertions = ['new SESX clip at 15.875 seconds', 'raw PCM preserved', 'original session unchanged']
            report['cases'].append({'name': case['name'], 'kind': case['kind'], 'passed': True,
                'seconds': round(time.perf_counter() - start, 4), 'source': str(case['source']),
                'source_sha256': digest(original), 'outputs': outputs, 'assertions': assertions + [
                    'same shared lifecycle over HTTP', 'exact retry did not duplicate contribution or output', 'preview published no destination files'],
                'preview_summary': preview['summary']})
    finally:
        server.shutdown(); thread.join(); server.server_close(); store.close()
    report_file = folder / 'report.json'
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    lines = ['# COAT cross-domain evaluation', '', 'Deterministic local HTTP clients; inspect the source and output files linked below.', '', '| Task | Result | Actual checks |', '| --- | --- | --- |']
    for case in report['cases']:
        lines.append(f"| {case['kind']} | PASS | {'; '.join(case['assertions'][:3])} |")
    lines += ['', '## Inspect outputs', '']
    for case in report['cases']:
        lines += [f"### {case['name']}", '', f"[Original]({case['source']})", '']
        lines += [f"- [Output {i+1}]({item['path']}) — SHA-256 `{item['sha256']}`" for i, item in enumerate(case['outputs'])]
        lines.append('')
    lines += ['## Not measured', ''] + ['- ' + item for item in report['not_verified']]
    (folder / 'report.md').write_text('\n'.join(lines) + '\n')
    print(str(report_file))
    return folder


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.coat/evaluations')
    run(parser.parse_args().output)
