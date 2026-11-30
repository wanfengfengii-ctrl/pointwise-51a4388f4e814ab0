import tempfile
import unittest
from pathlib import Path

from display.server import open_runtime
from tests.support import Site

A_TOP = b'\x0a\x20\x09\x11\x22\x33'
A_BOTTOM = b'\x44\x55\x66\x77\x88\x99'
B_TOP = b'\xa0\xb1\xc2\xd3\xe4\xf5'
B_BOTTOM = b'\x01\x02\x03\x04\x05\x06'


def bands(site, check_id, **fields):
    return site.post('/screen-check', check_id=check_id, **fields)


class PolicyCheck(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='screen-check-policy-')
        self.addCleanup(self.directory.cleanup)
        self.site = Site(Path(self.directory.name) / 'show.sqlite3')
        self.addCleanup(self.site.stop)
        self.site.start()
        show = 'band-demo'
        for frame_id, source, width, height, pixels in (
            ('Band-A', 'source-a', 2, 2, A_TOP + A_BOTTOM),
            ('Band-B', 'source-b', 2, 2, B_TOP + B_BOTTOM),
        ):
            original = f'P6\n{width} {height}\n255\n'.encode() + pixels
            self.site.upload(frame_id, source, width, height, original)
        self.site.post('/release', show_id=show, scenes=[
            {'scene': 8, 'screens': {'main': ['Band-A'], 'aux': ['Band-A', 'Band-B']}},
        ])
        self.show = show


class PolicySelectionTests(PolicyCheck):
    def test_open_publishes_one_policy_and_replays_it(self):
        self.site.play(self.show, 'aux', 'Band-A', 'a')
        opened = bands(self.site, 'one', action='open', show_id=self.show, screen='aux')
        self.assertEqual(opened['policy'], 'per_band')
        self.assertEqual(opened['status'], 'pending')
        self.assertEqual(opened['bands'], {'top': 'unstarted', 'bottom': 'unstarted'})
        self.assertIsNone(opened['certificate'])
        self.assertEqual(bands(self.site, 'one', action='open', show_id=self.show,
                               screen='aux'), opened)

    def test_service_restart_keeps_the_same_policy(self):
        self.site.play(self.show, 'aux', 'Band-A', 'a')
        first = bands(self.site, 'one', action='open', show_id=self.show, screen='aux')
        self.site.restart()
        second = bands(self.site, 'two', action='open', show_id=self.show, screen='aux',
                       expected=409)
        self.assertEqual(second, {'error': 'check_open'})
        self.assertEqual(bands(self.site, 'one', action='inspect')['policy'], first['policy'])


class ExposureGuardTests(PolicyCheck):
    def setUp(self):
        super().setUp()
        self.site.play(self.show, 'aux', 'Band-A', 'a')
        self.site.post('/stage', show_id=self.show, screen='aux', frame_id='Band-B')

    def test_first_band_blocks_the_staged_flip_and_keeps_its_place(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        blocked = self.site.post('/present', show_id=self.show, screen='aux',
                                 frame_id='Band-B', operation_id='b', expected=409)
        self.assertEqual(blocked, {'error': 'check_pending'})
        current = self.site.get('/current', show_id=self.show, screen='aux')
        self.assertEqual((current['frame_id'], current['sequence']), ('Band-A', 1))
        original = self.site.post('/present', show_id=self.show, screen='aux',
                                  frame_id='Band-A', operation_id='a')
        self.assertEqual((original['frame_id'], original['sequence']), ('Band-A', 1))
        self.assertEqual(self.site.play(self.show, 'main', 'Band-A', 'm')['sequence'], 1)
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='aux',
                                        frame_id='Band-B', operation_id='b')['sequence'], 2)

    @staticmethod
    def b64(pixels):
        import base64
        return base64.b64encode(pixels).decode('ascii')

    def test_second_band_exposes_and_blocks_again(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='bottom', sample_id='b')
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='aux',
                                        frame_id='Band-B', operation_id='b', expected=409),
                         {'error': 'check_pending'})

    def test_new_operation_same_frame_is_a_new_take_after_sampling(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        bands(self.site, 'c', action='start', band='bottom', sample_id='b')
        bands(self.site, 'c', action='finish', sample_id='b', rgb_b64=self.b64(A_BOTTOM))
        self.site.post('/stage', show_id=self.show, screen='aux', frame_id='Band-A')
        again = self.site.post('/present', show_id=self.show, screen='aux',
                               frame_id='Band-A', operation_id='a2')
        self.assertEqual((again['frame_id'], again['sequence']), ('Band-A', 2))
        bands(self.site, 'c', action='report', sample_id='t')
        signed = bands(self.site, 'c', action='report', sample_id='b')
        self.assertEqual(signed['status'], 'issued')
        self.assertEqual(signed['certificate']['operation_id'], 'a')

    def test_other_screen_is_unaffected(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        self.site.post('/stage', show_id=self.show, screen='main', frame_id='Band-A')
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='main',
                                        frame_id='Band-A', operation_id='m')['sequence'], 1)


class PerBandInterruptionTests(PolicyCheck):
    def setUp(self):
        super().setUp()
        self.site.play(self.show, 'aux', 'Band-A', 'a')
        self.site.post('/stage', show_id=self.show, screen='aux', frame_id='Band-B')

    def b64(self, pixels):
        import base64
        return base64.b64encode(pixels).decode('ascii')

    def test_gap_flip_interrupts_but_lets_bands_finish_and_report(self):
        gap = bands(self.site, 'g', action='open', show_id=self.show, screen='aux')
        self.assertEqual(gap['policy'], 'per_band')
        bands(self.site, 'g', action='start', band='top', sample_id='t')
        bands(self.site, 'g', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='aux',
                                        frame_id='Band-B', operation_id='b')['sequence'], 2)
        interrupted = bands(self.site, 'g', action='inspect')
        self.assertEqual((interrupted['status'], interrupted['bands']),
                         ('interrupted', {'top': 'sampled', 'bottom': 'unstarted'}))
        self.assertEqual(bands(self.site, 'g', action='start', band='bottom',
                               sample_id='b', expected=409), {'error': 'check_interrupted'})
        reported = bands(self.site, 'g', action='report', sample_id='t')
        self.assertEqual(reported['status'], 'interrupted')
        self.assertIsNone(reported['certificate'])
        self.site.play(self.show, 'aux', 'Band-A', 'c')
        self.assertEqual(bands(self.site, 'g', action='inspect')['status'], 'interrupted')
        self.assertEqual(bands(self.site, 'g', action='finish', sample_id='t',
                               rgb_b64=self.b64(B_TOP), expected=409), {'error': 'band_sampled'})

    def test_both_bands_finished_lets_flip_through_before_reports(self):
        bands(self.site, 'g', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'g', action='start', band='bottom', sample_id='b')
        bands(self.site, 'g', action='finish', sample_id='b', rgb_b64=self.b64(A_BOTTOM))
        bands(self.site, 'g', action='start', band='top', sample_id='t')
        bands(self.site, 'g', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        self.assertEqual(self.site.post('/present', show_id=self.show, screen='aux',
                                        frame_id='Band-B', operation_id='b')['sequence'], 2)
        bands(self.site, 'g', action='report', sample_id='t')
        signed = bands(self.site, 'g', action='report', sample_id='b')
        self.assertEqual(signed['status'], 'issued')
        certificate = signed['certificate']
        self.assertEqual((certificate['show_id'], certificate['screen'],
                          certificate['frame_id'], certificate['operation_id']),
                         (self.show, 'aux', 'Band-A', 'a'))
        self.assertEqual(certificate['samples'], {'top': 't', 'bottom': 'b'})


class VerificationTests(PolicyCheck):
    def setUp(self):
        super().setUp()
        self.site.play(self.show, 'aux', 'Band-A', 'a')

    def b64(self, pixels):
        import base64
        return base64.b64encode(pixels).decode('ascii')

    def finish(self, check_id, band, sample_id, pixels):
        bands(self.site, check_id, action='start', band=band, sample_id=sample_id)
        return bands(self.site, check_id, action='finish', sample_id=sample_id,
                     rgb_b64=self.b64(pixels))

    def test_reports_arrive_out_of_order_and_the_top_row_is_the_first(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        self.finish('c', 'top', 'top', A_TOP)
        self.finish('c', 'bottom', 'bottom', A_BOTTOM)
        bands(self.site, 'c', action='report', sample_id='bottom')
        self.assertEqual(bands(self.site, 'c', action='inspect')['status'], 'pending')
        signed = bands(self.site, 'c', action='report', sample_id='top')
        self.assertEqual(signed['status'], 'issued')
        self.assertEqual(bands(self.site, 'c', action='report', sample_id='bottom'), signed)

    def test_last_row_must_match_else_mismatch(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        self.finish('c', 'top', 'top', A_TOP)
        self.finish('c', 'bottom', 'bottom', B_BOTTOM)
        bands(self.site, 'c', action='report', sample_id='top')
        result = bands(self.site, 'c', action='report', sample_id='bottom')
        self.assertEqual(result['status'], 'mismatch')
        self.assertIsNone(result['certificate'])

    def test_equal_length_line_from_another_picture_is_mismatch(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        self.finish('c', 'top', 'top', B_TOP)
        self.finish('c', 'bottom', 'bottom', A_BOTTOM)
        bands(self.site, 'c', action='report', sample_id='bottom')
        self.assertEqual(bands(self.site, 'c', action='report', sample_id='top')['status'],
                         'mismatch')


class SampleReplayTests(PolicyCheck):
    def setUp(self):
        super().setUp()
        self.site.play(self.show, 'aux', 'Band-A', 'a')

    def b64(self, pixels):
        import base64
        return base64.b64encode(pixels).decode('ascii')

    def test_same_sample_same_values_resumes_after_restart(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        self.site.restart()
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        self.site.restart()
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        bands(self.site, 'c', action='start', band='bottom', sample_id='b')
        bands(self.site, 'c', action='finish', sample_id='b', rgb_b64=self.b64(A_BOTTOM))
        bands(self.site, 'c', action='report', sample_id='b')
        self.site.restart()
        signed = bands(self.site, 'c', action='report', sample_id='t')
        self.assertEqual(signed['status'], 'issued')
        self.assertEqual(bands(self.site, 'c', action='inspect'), signed)
        self.assertEqual(bands(self.site, 'c', action='report', sample_id='t'), signed)

    def test_changing_parameters_returns_409(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        self.assertEqual(bands(self.site, 'c', action='start', band='top', sample_id='other',
                               expected=409), {'error': 'sample_conflict'})
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64=self.b64(A_TOP))
        self.assertEqual(bands(self.site, 'c', action='finish', sample_id='t',
                               rgb_b64=self.b64(B_TOP), expected=409),
                         {'error': 'sample_conflict'})
        self.assertEqual(bands(self.site, 'c', action='start', band='bottom', sample_id='t',
                               expected=409), {'error': 'sample_conflict'})

    def test_format_errors_and_unknown_ids(self):
        bands(self.site, 'c', action='open', show_id=self.show, screen='aux')
        bands(self.site, 'c', action='start', band='top', sample_id='t')
        bands(self.site, 'c', action='start', band='middle', sample_id='x', expected=400)
        bands(self.site, 'c', action='finish', sample_id='t', rgb_b64='%%%', expected=400)
        bands(self.site, 'c', action='finish', sample_id='t',
               rgb_b64=self.b64(A_TOP + b'\x00'), expected=400)
        self.assertEqual(bands(self.site, 'c', action='report', sample_id='t', expected=409),
                         {'error': 'band_not_sampled'})
        bands(self.site, 'zzz', action='inspect', expected=404)
        bands(self.site, 'c', action='finish', sample_id='nowhere', rgb_b64=self.b64(A_TOP),
               expected=404)
        self.assertEqual(bands(self.site, 'c', action='open', show_id='nope', screen='aux',
                               expected=404), {'error': 'unknown_show'})
        self.assertEqual(bands(self.site, 'c', action='bogus', expected=400),
                         {'error': 'invalid_action'})
        self.assertEqual(bands(self.site, 'c', action='inspect', extra='x', expected=400),
                         {'error': 'invalid_fields'})

    def test_open_needs_two_rows_and_an_presented_screen(self):
        self.assertEqual(bands(self.site, 'c', action='open', show_id=self.show,
                               screen='main', expected=400), {'error': 'screen_not_presented'})
        small = b'P6\n1 1\n255\n\xaa\xbb\xcc'
        self.site.upload('Solo', 'source-solo', 1, 1, small)
        self.site.post('/release', show_id=self.show + '-solo', scenes=[
            {'scene': 9, 'screens': {'main': ['Solo'], 'aux': ['Band-A']}},
        ])
        self.site.play(self.show + '-solo', 'main', 'Solo', 's')
        self.assertEqual(bands(self.site, 's', action='open', show_id=self.show + '-solo',
                               screen='main', expected=400), {'error': 'screen_not_presented'})


if __name__ == '__main__':
    unittest.main()
