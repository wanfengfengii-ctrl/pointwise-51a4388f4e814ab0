import base64
import hashlib

from tests.support import ShowCase, rgb8


class ProgramTests(ShowCase):
    def test_release_and_read_back_both_scenes(self):
        expected = [
            {'scene': 7, 'screens': {'main': ['M7'], 'aux': ['A7']}},
            {'scene': 8, 'screens': {'main': ['Z8'], 'aux': ['A8', 'A8-new']}},
        ]
        first = self.seed()
        self.assertEqual(first, {'show_id': 'S', 'showbook_id': 'S', 'scenes': expected})
        self.assertEqual(self.site.get('/release', show_id='S'), first)
        self.assertEqual(self.seed(), first)
        alternate = self.play('aux', 'A8-new', 'switch-aux')
        self.assertEqual((alternate['scene'], alternate['frame_id']), (8, 'A8-new'))
        reversed_scenes = list(reversed(expected))
        self.assertEqual(self.site.post('/release', show_id='other', scenes=reversed_scenes)['scenes'],
                         reversed_scenes)
        self.assertEqual(self.site.post('/release', show_id='S', scenes=reversed_scenes, expected=409),
                         {'error': 'showbook_conflict'})
        self.assertEqual(self.site.get('/release', show_id='S'), first)

    def test_frame_identity_and_idempotent_registration(self):
        original = b'P6\n1 1\n255\nABC'
        expected = {'frame_id': 'same', 'source': 'print-a', 'width': 1, 'height': 1,
                    'sha256': hashlib.sha256(original).hexdigest()}
        self.assertEqual(self.site.upload('same', 'print-a', 1, 1, original), expected)
        self.assertEqual(self.site.upload('same', 'print-a', 1, 1, original), expected)
        self.assertEqual(self.site.upload('same', 'print-b', 1, 1, original, expected=409),
                         {'error': 'frame_conflict'})
        self.assertEqual(self.site.upload('same', 'print-a', 1, 1, original[:-1] + b'D', expected=409),
                         {'error': 'frame_conflict'})
        other = self.site.upload('other', 'print-b', 1, 1, original)
        self.assertEqual(other, {**expected, 'frame_id': 'other', 'source': 'print-b'})
        self.assertEqual(self.site.upload('same', 'print-a', 1, 1, original), expected)

    def test_invalid_geometry_leaves_id_unregistered(self):
        original = b'P6\n2 1\n255\nABCDEF'
        self.assertEqual(self.site.upload('wide', 'print', 1, 2, original, expected=400),
                         {'error': 'image_dimensions_mismatch'})
        for width, height in ((True, 1), (2.0, 1), (2, None), (0, 1), (2, -1)):
            with self.subTest(width=width, height=height):
                self.assertEqual(self.site.upload('wide', 'print', width, height, original, expected=400),
                                 {'error': 'invalid_dimensions'})
        self.assertEqual(self.site.post('/intake', frame_id='wide', source='print', width=2,
                                        height=1, content_b64='****', expected=400),
                         {'error': 'invalid_base64'})
        self.site.upload('wide', 'print', 2, 1, original)
        self.site.post('/release', show_id=self.show, scenes=[
            {'scene': 1, 'screens': {'main': ['wide'], 'aux': ['wide']}}
        ])
        self.play('main', 'wide', 'wide-m')
        self.play('aux', 'wide', 'wide-a')
        self.assertEqual(self.press('wide-press')['status'], 'issued')
        self.assertEqual(base64.b64decode(self.picture('wide-press', 'main')['content_b64']), original)

    def test_raster_boundary_preserves_whitespace_pixels(self):
        pixels = b'\n \t'
        original = rgb8(1, 1, pixels)
        for invalid in (original[:-1], original + b'\n'):
            self.assertEqual(self.site.upload('pixel', 'lab', 1, 1, invalid, expected=400),
                             {'error': 'invalid_raster_length'})
        self.assertEqual(self.site.upload('pixel', 'lab', 1, 1, b'P3' + original[2:], expected=400),
                         {'error': 'invalid_image_header'})
        self.site.upload('pixel', 'lab', 1, 1, original)
        self.site.post('/release', show_id=self.show, scenes=[
            {'scene': 1, 'screens': {'main': ['pixel'], 'aux': ['pixel']}}
        ])
        self.play('main', 'pixel', 'whitespace-m')
        self.play('aux', 'pixel', 'whitespace-a')
        self.assertEqual(self.press('whitespace')['status'], 'issued')
        self.assertEqual(base64.b64decode(self.picture('whitespace', 'aux')['content_b64']), original)

    def test_restart_keeps_user_upload_and_frozen_showbook(self):
        self.site.get('/release', show_id='qinghe-78', expected=404)
        original = b'P6\n1 1\n255\nXYZ'
        saved = self.site.upload('user-print', '值班自录', 1, 1, original)
        book = self.site.post('/release', show_id='user-show', scenes=[
            {'scene': 19, 'screens': {'main': ['user-print'], 'aux': ['user-print']}}
        ])
        self.site.restart()
        self.site.get('/release', show_id='qinghe-78', expected=404)
        self.assertEqual(self.site.get('/release', show_id='user-show'), book)
        self.assertEqual(self.site.upload('user-print', '值班自录', 1, 1, original), saved)
        self.site.seed()
        self.assertEqual(self.site.get('/release', show_id='user-show'), book)

    def test_missing_screen_in_one_scene_rejects_whole_draft(self):
        valid = self.seed()['scenes']
        scenes = [valid[0], {'scene': 8, 'screens': {'main': ['Z8']}}]
        result = self.site.post('/release', show_id='bad', scenes=scenes, expected=400)
        self.assertEqual(result, {'error': 'incomplete_scene_screens'})
        self.site.get('/release', show_id='bad', expected=404)
        self.assertEqual(self.site.post('/stage', show_id='bad', screen='main', frame_id='M7', expected=404),
                         {'error': 'unknown_show'})

    def test_unknown_frame_rejects_draft(self):
        self.seed()
        result = self.site.post('/release', show_id='bad', expected=400, scenes=[
            {'scene': 7, 'screens': {'main': ['M7'], 'aux': ['unregistered']}}
        ])
        self.assertEqual(result, {'error': 'unknown_frame'})
        self.site.get('/release', show_id='bad', expected=404)

    def test_non_integral_and_repeated_scene_numbers(self):
        valid = self.seed()['scenes']
        invalid = [([], 'invalid_scene_list'), (valid + valid, 'duplicate_scene_number')]
        for number in (0, -3, True, 2.5, '7', None):
            invalid.append(([{**valid[0], 'scene': number}], 'invalid_scene_number'))
        for scenes, error in invalid:
            with self.subTest(scenes=scenes):
                self.assertEqual(self.site.post('/release', show_id='bad', scenes=scenes, expected=400),
                                 {'error': error})
                self.site.get('/release', show_id='bad', expected=404)

    def test_same_screen_frame_in_two_scenes_is_ambiguous(self):
        self.seed()
        scenes = [
            {'scene': 7, 'screens': {'main': ['M7'], 'aux': ['A7']}},
            {'scene': 8, 'screens': {'main': ['M7'], 'aux': ['A8']}},
        ]
        self.assertEqual(self.site.post('/release', show_id='bad', scenes=scenes, expected=400),
                         {'error': 'ambiguous_frame_assignment'})
        self.site.get('/release', show_id='bad', expected=404)
