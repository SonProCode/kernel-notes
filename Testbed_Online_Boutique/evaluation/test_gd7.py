"""Offline tests for GD7 helpers (no cluster). Run: python -m unittest test_gd7"""
import copy, sys, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf_summary as ps


def req(seq, start, ms, path='/', code=200, err=None):
    return {'sequence': seq, 'started': start, 'duration_ms': ms, 'path': path, 'method': 'GET',
            'status_code': code, 'error': err}


class Summary(unittest.TestCase):
    def test_nearest_rank(self):
        v = list(range(1, 101))
        self.assertEqual(ps.nearest_rank(v, .5), 50)
        self.assertEqual(ps.nearest_rank(v, .95), 95)
        self.assertEqual(ps.nearest_rank(v, .99), 99)
        self.assertEqual(ps.nearest_rank([7], .99), 7)
        self.assertIsNone(ps.nearest_rank([], .5))

    def test_window_and_failures(self):
        lines = ['x S4META {"random_seed": 42}',
                 'S4REQ ' + __import__('json').dumps(req(1, '2026-12-10T00:00:00+00:00', 10)),
                 'S4REQ ' + __import__('json').dumps(req(2, '2026-12-10T00:00:05+00:00', 30, '/cart/checkout', 500)),
                 'S4REQ ' + __import__('json').dumps(req(3, '2026-12-10T00:00:09+00:00', 20, '/product/AB', None, 'ConnectionError')),
                 'S4REQ ' + __import__('json').dumps(req(4, '2026-12-10T00:00:10+00:00', 999))]
        reqs, meta, _ = ps.parse_locust(lines)
        self.assertEqual(meta['random_seed'], 42)
        s0 = ps.ts('2026-12-10T00:00:00+00:00')
        out = ps.summarize_requests(reqs, s0, s0 + 10)   # request 4 starts at end -> excluded
        self.assertEqual(out['count'], 3)
        self.assertEqual(out['failures'], 2)
        self.assertAlmostEqual(out['throughput_rps'], 0.3)
        self.assertEqual(out['checkout']['count'], 1)
        self.assertIn('GET /product/*', out['by_path'])

    def test_median_range_overlap(self):
        a = ps.median_range([3, 1, 2]); b = ps.median_range([2.5, 4, 5]); c = ps.median_range([10, 11])
        self.assertEqual(a, {'median': 2, 'min': 1, 'max': 3, 'n': 3})
        self.assertEqual(c['median'], 10.5)
        self.assertTrue(ps.overlaps(a, b)); self.assertFalse(ps.overlaps(a, c))

    def test_series_mean_ignores_nan(self):
        r = {'data': {'result': [{'metric': {'instance': 'a'}, 'values': [[0, '1'], [1, 'NaN'], [2, '3']]}]}}
        self.assertEqual(ps.series_mean(r), {'instance=a': 2.0})


class Classify(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # gd7_common imports the GD6 helpers; stub them so this runs off-lab.
        stub = types.ModuleType('gd6_common')
        stub.NS, stub.OWNER = 'boutique', 'lab.kernel-notes.io/owner'
        for n in ('need', 'k', 'get', 'save', 'pod_ready'):
            setattr(stub, n, lambda *a, **kw: None)
        sys.modules.setdefault('gd6_common', stub)
        import gd7_common
        cls.g = gd7_common

    def c2(self):
        g = self.g
        return {'tetragon': {'off_selector': False, 'agents': 2, 'agents_ready': 2, 'tracing_policies': ['a', 'b']},
                'istiod': {'replicas': 1, 'ready': 1},
                'meshed': {'checkoutservice': {'sidecar': True}, 'paymentservice': {'sidecar': True}},
                'guards': [{'kind': 'AuthorizationPolicy', 'spec': {'action': 'ALLOW', 'rules': g.EXPECTED_ALLOW_RULES,
                            'selector': {'matchLabels': {'app': 'paymentservice'}}}},
                           {'kind': 'PeerAuthentication', 'spec': {'selector': {'matchLabels': {'app': 'paymentservice'}},
                                                                   'mtls': {'mode': 'STRICT'}}}]}

    def test_conditions(self):
        g = self.g; o = self.c2()
        self.assertEqual(g.classify(o), 'C2')
        c1 = copy.deepcopy(o); c1['guards'] = []; c1['istiod'] = {'replicas': 0, 'ready': 0}
        for m in c1['meshed'].values(): m['sidecar'] = False
        self.assertEqual(g.classify(c1), 'C1')
        c0 = copy.deepcopy(c1); c0['tetragon'].update(off_selector=True, agents=0, agents_ready=0)
        self.assertEqual(g.classify(c0), 'C0')

    def test_mixed_states_are_refused(self):
        g = self.g
        o = self.c2(); o['guards'] = o['guards'][:1]
        self.assertEqual(g.classify(o), 'mixed')          # ALLOW without STRICT
        o = self.c2(); o['guards'][0]['spec']['rules'] = []
        self.assertEqual(g.classify(o), 'mixed')          # wrong ALLOW rule
        o = self.c2(); o['meshed']['paymentservice']['sidecar'] = False
        self.assertEqual(g.classify(o), 'mixed')          # one sidecar missing
        o = self.c2(); o['tetragon']['agents_ready'] = 1
        self.assertEqual(g.classify(o), 'mixed')          # one agent not Ready
        o = self.c2(); o['tetragon'].update(off_selector=True, agents=0, agents_ready=0)
        self.assertEqual(g.classify(o), 'mixed')          # mesh without Tetragon is not a protocol condition


if __name__ == '__main__':
    unittest.main()
