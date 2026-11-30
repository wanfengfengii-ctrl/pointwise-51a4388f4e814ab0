from tests.support import ShowCase


class HandoverTests(ShowCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_pending_capture_blocks_book_and_later_closes_under_same_id(self):
        self.play('main', 'Z8', 'm8')
        self.play('aux', 'A8', 'a8')
        issued = self.press('already-issued')
        self.assertEqual(issued['status'], 'issued')
        self.site.hold('a8')
        waiting = self.press('waiting')
        self.assertEqual(waiting['status'], 'pending')
        self.assertEqual(self.play('aux', 'A8-new', 'new')['sequence'], 2)
        pending_book = {'book_id': 'B', 'show_id': self.show, 'status': 'pending', 'pending': ['waiting']}
        self.assertEqual(self.close_book('B'), pending_book)
        self.assertEqual(self.site.get('/book', book_id='B', expected=404), {'error': 'unknown_book'})
        self.assertEqual(self.status('waiting'), waiting)
        self.site.restart()
        self.assertEqual(self.close_book('B'), pending_book)
        self.site.seed('other')
        self.assertEqual(self.site.post('/close', show_id='other', book_id='B', expected=409),
                         {'error': 'book_conflict'})
        self.site.release_report('a8')
        closed = self.close_book('B')
        self.assertEqual(closed['status'], 'sealed')
        book = closed['book']
        self.assertEqual([item['capture_id'] for item in book['issued']], ['already-issued', 'waiting'])
        self.assertEqual(book['issued'][1]['screens']['aux']['operation_id'], 'a8')
        self.assertEqual(book['display']['aux'][1]['frame_id'], 'A8-new')
        self.assertEqual(self.status('waiting'), book['issued'][1])
        self.assertEqual(self.site.get('/book', book_id='B'), book)

    def test_book_preserves_both_terminal_outcomes_and_reopens(self):
        main = self.play('main', 'M7', 'm7')
        aux = self.play('aux', 'A7', 'a7')
        signed = self.press('together')
        self.assertEqual(signed['status'], 'issued')
        self.play('main', 'Z8', 'm8')
        mixed = self.press('different')
        self.assertEqual(mixed['status'], 'mixed')
        report = self.close_book('B')
        self.assertEqual(report['status'], 'sealed')
        book = report['book']
        self.assertEqual(book['issued'], [signed])
        self.assertEqual(book['mixed'], [mixed])
        expected = {
            'main': [
                {'operation_id': 'm7', 'frame_id': 'M7', 'scene': 7, 'sequence': 1},
                {'operation_id': 'm8', 'frame_id': 'Z8', 'scene': 8, 'sequence': 2},
            ],
            'aux': [{'operation_id': 'a7', 'frame_id': 'A7', 'scene': 7, 'sequence': 1}],
        }
        self.assertEqual(book['display'], expected)
        for screen, receipt in (('main', main), ('aux', aux)):
            self.assertEqual(book['issued'][0]['screens'][screen]['operation_id'], receipt['operation_id'])
        self.site.restart()
        self.play('aux', 'A8', 'a8')
        self.assertEqual(self.site.get('/book', book_id='B'), book)
        self.assertEqual(self.close_book('B'), report)
        self.assertEqual(self.picture('different', 'aux', expected=404), {'error': 'no_download'})
        self.assertEqual(self.picture('together', 'aux')['operation_id'], 'a7')

    def test_display_index_orders_integer_sequences_and_excludes_other_work(self):
        self.site.seed('other')
        self.site.play('other', 'main', 'M7', 'other-m')
        self.site.post('/request', show_id='other', capture_id='other-pending')
        for index in range(1, 12):
            self.play('main', 'Z8', f'main-{index}')
        self.play('aux', 'A8', 'aux-1')
        self.site.post('/stage', show_id=self.show, screen='main', frame_id='M7')
        self.site.post('/present', show_id=self.show, screen='main', frame_id='Z8', operation_id='main-1')
        self.assertEqual(self.close_book('B')['status'], 'sealed')
        self.site.restart()
        book = self.site.get('/book', book_id='B')
        self.assertEqual(book['issued'], [])
        self.assertEqual(book['mixed'], [])
        self.assertEqual([(entry['sequence'], entry['operation_id'], entry['frame_id'])
                          for entry in book['display']['main']],
                         [(index, f'main-{index}', 'Z8') for index in range(1, 12)])
        self.assertEqual(book['display']['aux'], [
            {'operation_id': 'aux-1', 'frame_id': 'A8', 'scene': 8, 'sequence': 1}
        ])
