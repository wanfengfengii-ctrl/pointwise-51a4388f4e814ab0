import base64
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

from display.server import open_runtime


SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'show.json'


def rgb8(width, height, pixels):
    return f'P6\n{width} {height}\n255\n'.encode('ascii') + pixels


class Site:
    def __init__(self, database):
        self.database = database
        self.server = None
        self.thread = None

    def start(self):
        self.server = open_runtime(self.database)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True
        )
        self.thread.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.thread.join()
            self.server.server_close()
            self.server = None
            self.thread = None

    def restart(self):
        self.stop()
        self.start()

    def _call(self, method, route, body=None, *, expected=200, discard=False):
        client = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            payload = None if body is None else json.dumps(body).encode('utf-8')
            client.request(method, route, payload, {'Content-Type': 'application/json'})
            response = client.getresponse()
            received = response.read()
            if response.status != expected:
                raise AssertionError(f'{method} {route}: expected HTTP {expected}, got {response.status}: {received!r}')
            if not discard:
                return json.loads(received)
        finally:
            client.close()

    def get(self, route, *, expected=200, **fields):
        path = route + '?' + urlencode(fields) if fields else route
        return self._call('GET', path, expected=expected)

    def post(self, route, *, expected=200, **fields):
        return self._call('POST', route, fields, expected=expected)

    def discard_press_response(self, show_id, capture_id):
        self._call('POST', '/request', {'show_id': show_id, 'capture_id': capture_id}, discard=True)

    def upload(self, frame_id, source, width, height, original, *, expected=200):
        return self.post('/intake', frame_id=frame_id, source=source, width=width, height=height,
                         content_b64=base64.b64encode(original).decode('ascii'), expected=expected)

    def seed(self, show_id=None):
        sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        for item in sample['frames']:
            width, height = item['width'], item['height']
            self.upload(item['frame_id'], item['source'], width, height,
                        rgb8(width, height, bytes.fromhex(item['rgb_hex'])))
        return self.post('/release', show_id=show_id or sample['show_id'], scenes=sample['scenes'])

    def play(self, show_id, screen, frame_id, operation_id):
        self.post('/stage', show_id=show_id, screen=screen, frame_id=frame_id)
        return self.post('/present', show_id=show_id, screen=screen, frame_id=frame_id,
                         operation_id=operation_id)

    def hold(self, operation_id):
        return self.post('/device/hold', operation_id=operation_id)

    def release_report(self, operation_id):
        return self.post('/device/release', operation_id=operation_id)


class ShowCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='qinghe-test-')
        self.addCleanup(temp.cleanup)
        self.site = Site(Path(temp.name) / 'show.sqlite3')
        self.addCleanup(self.site.stop)
        self.site.start()
        self.show = 'S'

    def seed(self):
        return self.site.seed(self.show)

    def play(self, screen, frame_id, operation_id):
        return self.site.play(self.show, screen, frame_id, operation_id)

    def press(self, capture_id):
        return self.site.post('/request', show_id=self.show, capture_id=capture_id)

    def status(self, capture_id):
        return self.site.get('/status', capture_id=capture_id)

    def picture(self, capture_id, screen, *, expected=200):
        return self.site.get('/download', capture_id=capture_id, screen=screen, expected=expected)

    def current(self, screen):
        return self.site.get('/current', show_id=self.show, screen=screen)

    def close_book(self, book_id):
        return self.site.post('/close', show_id=self.show, book_id=book_id)


def demo():
    verify = unittest.TestCase()
    with tempfile.TemporaryDirectory(prefix='qinghe-demo-') as directory:
        site = Site(Path(directory) / 'show.sqlite3')
        site.start()
        try:
            show_id = site.seed()['showbook_id']
            site.play(show_id, 'main', 'M7', 'main-7')
            site.play(show_id, 'aux', 'A7', 'aux-7')
            site.hold('aux-7')
            site.play(show_id, 'main', 'Z8', 'main-8')
            before = site.post('/request', show_id=show_id, capture_id='during-change')
            site.play(show_id, 'aux', 'A8', 'aux-8')
            while_held = site.get('/status', capture_id='during-change')
            verify.assertEqual((before['status'], while_held['status']), ('pending', 'pending'))
            site.release_report('aux-7')
            mixed = site.get('/status', capture_id='during-change')
            site.post('/request', show_id=show_id, capture_id='scene-eight')
            image = site.get('/download', capture_id='scene-eight', screen='aux')
            verify.assertEqual(base64.b64decode(image['content_b64']), b'P6\n1 1\n255\n\xaa\xbb\xcc')
            verify.assertEqual((image['frame_id'], image['sequence']), ('A8', 2))
            no_image = site.get('/download', capture_id='during-change', screen='aux', expected=404)
            closed = site.post('/close', show_id=show_id, book_id='evening')
            verify.assertEqual(closed['status'], 'sealed')
            book = site.get('/book', book_id='evening')
            verify.assertEqual(book, closed['book'])
            actual = {'status': mixed['status'], 'frames': {
                screen: [proof['frame_id'], proof['sequence']] for screen, proof in mixed['screens'].items()
            }}
            expected = {'status': 'mixed', 'frames': {'main': ['Z8', 2], 'aux': ['A7', 1]}}
            downstream_actual = {
                'download': no_image['error'],
                'mixed_in_book': [item['capture_id'] for item in book['mixed']],
                'issued_in_book': [item['capture_id'] for item in book['issued']],
            }
            downstream_expected = {'download': 'no_download', 'mixed_in_book': ['during-change'],
                                   'issued_in_book': ['scene-eight']}
            verify.assertEqual(actual, expected)
            verify.assertEqual(downstream_actual, downstream_expected)
            print('POINTWISE_SCENARIO ' + json.dumps({
                'case_id': 'v5.pending_then_mixed',
                'input': ['present M7 and A7', 'hold A7', 'present Z8', 'press during-change',
                          'present A8', 'release A7', 'press scene-eight', 'seal evening'],
                'expected': expected,
                'actual': actual,
                'downstream_expected': downstream_expected,
                'downstream_actual': downstream_actual,
                'code_paths': ['display/present.py', 'display/trigger.py', 'capture/qualification.py',
                               'capture/retrieve.py', 'handover/close.py'],
                'oracle': 'Count flips separately per screen before the first press. Z8 is main flip 2 and A7 is aux flip 1. Their scene numbers differ. The second press sees scene 8 on both screens.',
            }, sort_keys=True))
        finally:
            site.stop()


if __name__ == '__main__':
    demo()
