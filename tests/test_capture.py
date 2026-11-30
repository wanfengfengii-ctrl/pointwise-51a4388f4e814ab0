import base64
import hashlib

from tests.support import ShowCase


class CaptureTests(ShowCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def assert_picture(self, capture_id, screen, frame_id, sequence, pixels, operation_id, *, marker=None):
        downloaded = self.picture(capture_id, screen)
        original = b'P6\n1 1\n255\n' + pixels
        self.assertEqual((downloaded['screen'], downloaded['frame_id'], downloaded['sequence'],
                          downloaded['operation_id']), (screen, frame_id, sequence, operation_id), msg=marker)
        self.assertEqual(base64.b64decode(downloaded['content_b64']), original, msg=marker)
        self.assertEqual(downloaded['sha256'], hashlib.sha256(original).hexdigest(), msg=marker)

    def test_issued_capture_downloads_originals_by_screen(self):
        self.play('main', 'M7', 'm7')
        main = self.play('main', 'Z8', 'm8')
        aux = self.play('aux', 'A8', 'a8')
        issued = self.press('same')
        self.assertEqual(issued['status'], 'issued')
        self.assertEqual(issued['screens']['main']['sequence'], main['sequence'])
        self.assertEqual(issued['screens']['aux']['sequence'], aux['sequence'])
        self.assertEqual(self.status('same'), issued)
        self.assert_picture('same', 'main', 'Z8', 2, b'\x77\x88\x99', 'm8')
        self.assert_picture('same', 'aux', 'A8', 1, b'\xaa\xbb\xcc', 'a8')
        self.site.get('/status', capture_id='absent', expected=404)
        self.assertEqual(self.picture('absent', 'aux', expected=404), {'error': 'no_download'})

    def test_immediate_mixed_terminal_survives_catch_up(self):
        self.play('main', 'Z8', 'm8')
        self.play('aux', 'A7', 'a7')
        mixed = self.press('different')
        self.assertEqual(mixed['status'], 'mixed')
        self.assertEqual((mixed['screens']['main']['scene'], mixed['screens']['aux']['scene']), (8, 7))
        self.play('aux', 'A8', 'a8')
        self.assertEqual(self.press('different'), mixed)
        self.assertEqual(self.picture('different', 'main', expected=404), {'error': 'no_download'})
        self.assertEqual(self.picture('different', 'aux', expected=404), {'error': 'no_download'})

    def test_pending_then_mixed(self):
        marker = 'CAPTURE_CUT_MIXED'
        self.play('main', 'M7', 'm7')
        self.play('aux', 'A7', 'a7')
        self.site.hold('a7')
        self.play('main', 'Z8', 'm8')
        first = self.press('at-cut')
        self.assertEqual(first['status'], 'pending', msg=marker)
        self.assertEqual(first['screens'], {})
        newer = self.play('aux', 'A8', 'a8')
        self.assertEqual((newer['frame_id'], newer['sequence']), ('A8', 2))
        self.assertEqual(self.status('at-cut'), first, msg=marker)
        self.assertEqual(self.picture('at-cut', 'aux', expected=404), {'error': 'no_download'})
        self.site.release_report('a8')
        self.assertEqual(self.status('at-cut'), first, msg=marker)
        self.site.release_report('a7')
        mixed = self.press('at-cut')
        self.assertEqual(mixed['status'], 'mixed', msg=marker)
        self.assertEqual(mixed['press_id'], first['press_id'])
        self.assertEqual((mixed['screens']['main']['scene'], mixed['screens']['main']['sequence'],
                          mixed['screens']['aux']['scene'], mixed['screens']['aux']['sequence']),
                         (8, 2, 7, 1), msg=marker)
        self.assertEqual(self.current('aux')['frame_id'], 'A8')
        self.assertEqual(self.picture('at-cut', 'main', expected=404), {'error': 'no_download'})
        self.assertEqual(self.picture('at-cut', 'aux', expected=404), {'error': 'no_download'})

    def test_signed_original_replayed_after_response_discard_and_restart(self):
        self.play('main', 'Z8', 'm8')
        self.play('aux', 'A8', 'a8')
        self.site.discard_press_response(self.show, 'lost')
        self.play('aux', 'A8-new', 'new')
        self.site.restart()
        original = self.press('lost')
        self.assertEqual(original['status'], 'issued')
        self.assertEqual(self.status('lost'), original)
        self.assert_picture('lost', 'main', 'Z8', 1, b'\x77\x88\x99', 'm8')
        self.assert_picture('lost', 'aux', 'A8', 1, b'\xaa\xbb\xcc', 'a8')
        self.assertEqual((self.current('aux')['frame_id'], self.current('aux')['sequence']), ('A8-new', 2))

    def test_pending_reopen_original(self):
        marker = 'CAPTURE_CUT_ORIGINAL'
        self.play('main', 'Z8', 'm8')
        self.play('aux', 'A8', 'a8')
        self.site.hold('a8')
        self.site.discard_press_response(self.show, 'pending-lost')
        self.play('aux', 'A8-new', 'new')
        self.site.restart()
        original_pending = self.status('pending-lost')
        self.assertEqual(original_pending['status'], 'pending', msg=marker)
        self.assertEqual(self.picture('pending-lost', 'aux', expected=404), {'error': 'no_download'})
        self.site.release_report('a8')
        settled = self.press('pending-lost')
        self.assertEqual((settled['status'], settled['press_id']),
                         ('issued', original_pending['press_id']), msg=marker)
        self.assert_picture('pending-lost', 'main', 'Z8', 1, b'\x77\x88\x99', 'm8', marker=marker)
        self.assert_picture('pending-lost', 'aux', 'A8', 1, b'\xaa\xbb\xcc', 'a8', marker=marker)
        self.assertEqual((self.current('aux')['frame_id'], self.current('aux')['sequence']), ('A8-new', 2))
        self.site.seed('different-show')
        self.assertEqual(self.site.post('/request', show_id='different-show', capture_id='pending-lost', expected=409),
                         {'error': 'capture_conflict'})
        self.site.restart()
        self.assertEqual(self.status('pending-lost'), settled)

    def test_identity_conflict_does_not_recapture(self):
        self.site.seed('other')
        self.play('main', 'M7', 'm7')
        self.play('aux', 'A7', 'a7')
        first = self.press('shared')
        self.site.restart()
        self.assertEqual(self.site.post('/request', show_id='other', capture_id='shared', expected=409),
                         {'error': 'capture_conflict'})
        self.assertEqual(self.press('shared'), first)
        self.assertEqual(self.site.post('/close', show_id='other', book_id='other-book')['book']['issued'], [])

    def test_later_first_flip_cannot_fill_unopened_screen(self):
        self.play('main', 'Z8', 'm8')
        first = self.press('aux-dark')
        self.assertEqual(first['status'], 'pending')
        self.play('aux', 'A8', 'a8')
        self.site.restart()
        self.assertEqual(self.press('aux-dark'), first)
        self.assertEqual(self.picture('aux-dark', 'aux', expected=404), {'error': 'no_download'})
        self.assertEqual(self.press('both-open')['status'], 'issued')
