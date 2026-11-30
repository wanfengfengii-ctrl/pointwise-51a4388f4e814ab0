from tests.support import ShowCase


class DisplayTests(ShowCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_stage_leaves_visible_frame_and_sequence_unchanged(self):
        self.play('main', 'M7', 'm7')
        visible = {'show_id': self.show, 'screen': 'main', 'frame_id': 'M7', 'scene': 7, 'sequence': 1}
        self.site.post('/stage', show_id=self.show, screen='main', frame_id='Z8')
        self.assertEqual(self.current('main'), visible)
        self.assertIsNone(self.current('aux'))
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='main',
                                        frame_id='M7', operation_id='incorrect', expected=400),
                         {'error': 'frame_not_staged'})
        self.assertEqual(self.current('main'), visible)
        result = self.site.post('/present', show_id=self.show, screen='main', frame_id='Z8', operation_id='m8')
        self.assertEqual((result['scene'], result['sequence']), (8, 2))

    def test_wrong_screen_and_unopened(self):
        self.site.post('/stage', show_id=self.show, screen='main', frame_id='M7')
        self.assertIsNone(self.current('main'))
        self.assertEqual(self.site.post('/stage', show_id=self.show, screen='main', frame_id='A7', expected=400),
                         {'error': 'frame_not_assigned_to_screen'})
        self.site.get('/current', show_id=self.show, screen='left', expected=400)
        self.site.get('/current', show_id='absent', screen='main', expected=404)
        valid = self.site.post('/present', show_id=self.show, screen='main', frame_id='M7', operation_id='m7')
        self.assertEqual(valid['sequence'], 1)

    def test_independent_sequence_and_restart(self):
        self.assertEqual(self.play('main', 'M7', 'm7')['sequence'], 1)
        self.assertEqual(self.play('aux', 'A7', 'a7')['sequence'], 1)
        self.assertEqual(self.play('main', 'Z8', 'm8')['sequence'], 2)
        self.assertEqual(self.current('aux')['frame_id'], 'A7')
        self.site.restart()
        self.assertEqual((self.current('main')['frame_id'], self.current('main')['sequence']), ('Z8', 2))
        self.assertEqual(self.play('aux', 'A8', 'a8')['sequence'], 2)
        self.assertEqual(self.play('aux', 'A8', 'a8-again')['sequence'], 3)
        self.assertEqual(self.current('main')['sequence'], 2)

    def test_operation_replay_preserves_later_staging(self):
        first = self.play('main', 'M7', 'P')
        self.site.post('/stage', show_id=self.show, screen='main', frame_id='M7')
        params = {'show_id': self.show, 'screen': 'main', 'frame_id': 'M7', 'operation_id': 'P'}
        self.assertEqual(self.site.post('/present', **params), first)
        self.assertEqual(self.current('main')['sequence'], 1)
        self.assertEqual(self.site.post('/present', expected=409, **{**params, 'frame_id': 'Z8'}),
                         {'error': 'operation_conflict'})
        second = self.site.post('/present', **{**params, 'operation_id': 'Q'})
        self.assertEqual(second['sequence'], 2)
        self.play('main', 'Z8', 'R')
        self.site.restart()
        self.assertEqual(self.site.post('/present', **params), first)
        self.assertEqual((self.current('main')['frame_id'], self.current('main')['sequence']), ('Z8', 3))

    def test_unknown_report_does_not_change_screen_or_sequence(self):
        receipt = self.play('aux', 'A7', 'a7')
        for path in ('/device/hold', '/device/release'):
            self.assertEqual(self.site.post(path, operation_id='not-played', expected=404),
                             {'error': 'unknown_report'})
        self.assertEqual(self.site.hold('a7'), {'operation_id': 'a7', 'available': False})
        self.assertEqual(self.current('aux')['sequence'], receipt['sequence'])
        self.assertEqual(self.site.release_report('a7'), {'operation_id': 'a7', 'available': True})
