"""Tests of causal windows, raw fidelity and leakage boundaries."""
from collections import Counter
import copy
from pathlib import Path
import unittest

import prepare as p


def event(seconds, label='normal', kind='tcp_send', **kwargs):
    return {'ts': int(seconds * p.NS), 'kind': kind, 'dst_ip': '10.0.0.1', 'dst_port': 80,
            'destination_service': 'frontend', 'destination_class': 'service', 'binary': '/app/server',
            'bytes_requested': 100, 'kernel_return': None, 'edge_eligible': False, 'edge_deviation': False,
            'raw_file': 'raw/node.ndjson', 'raw_line': int(seconds * 100) + 1, 'phase': 'measurement', 'label': label, **kwargs}


class Windows(unittest.TestCase):
    def test_exact_half_open_boundary_and_nanoseconds(self):
        base = p.ns_time('2026-11-30T00:00:00Z')
        items = [event(0), event(0), event(0)]
        for e, offset in zip(items, [5 * p.NS - 1, 5 * p.NS, 10 * p.NS]):
            e['ts'] = base + offset
        rows = list(p.window_rows(items, base, base + 15 * p.NS, {'a': {'history_seconds': 5, 'step_seconds': 5}}, 'r', 'pod'))
        self.assertEqual([r['tcp_send_count'] for r in rows], [1, 1, 1])
        for r in rows:
            self.assertTrue(r['start_ns'] <= r['_first_ns'] <= r['_last_ns'] < r['end_ns'])

    def test_sliding_reuses_history_but_does_not_see_future(self):
        rows = list(p.window_rows([event(1), event(6, 'attack')], 0, 10 * p.NS,
                                {'a': {'history_seconds': 5, 'step_seconds': 1}}, 'r', 'pod'))
        at = {r['end_ns'] // p.NS: r for r in rows}
        self.assertEqual(at[6]['_label'], 'normal')
        self.assertEqual(at[7]['_label'], 'attack')
        self.assertEqual(at[7]['event_count'], 1)

    def test_unknown_stays_unknown_and_all_events_enter_features(self):
        rows = list(p.window_rows([event(1, 'unknown'), event(2, 'normal'), event(3, 'attack')], 0, 5 * p.NS,
                                {'a': {'history_seconds': 5, 'step_seconds': 5}}, 'r', 'pod'))
        self.assertEqual(rows[0]['event_count'], 3)
        self.assertEqual(rows[0]['bytes_requested_sum'], 300)
        self.assertEqual(rows[0]['_label'], 'attack')
        rows = list(p.window_rows([event(1, 'unknown')], 0, 5 * p.NS,
                                {'a': {'history_seconds': 5, 'step_seconds': 5}}, 'r', 'pod'))
        self.assertEqual(rows[0]['_label'], 'unknown')

    def test_missing_bytes_are_not_zero(self):
        a = p.Aggregate()
        a.add(event(1, bytes_requested=None))
        self.assertIsNone(a.features(5)['bytes_requested_sum'])
        a.add(event(2, bytes_requested=0))
        a.expire(2 * p.NS)
        self.assertEqual(a.features(5)['bytes_requested_sum'], 0)

    def test_empty_and_partial_history_not_fabricated(self):
        self.assertEqual(list(p.window_rows([], 0, 20 * p.NS, {'a': {'history_seconds': 5, 'step_seconds': 5}}, 'r', 'pod')), [])
        self.assertEqual(list(p.window_rows([event(1)], 0, 4 * p.NS, {'a': {'history_seconds': 5, 'step_seconds': 5}}, 'r', 'pod')), [])

    def test_label_and_identifier_changes_do_not_change_features(self):
        a, b = p.Aggregate(), p.Aggregate()
        x = event(1, 'normal')
        y = {**x, 'label': 'attack', 'scenario_id': 'S5', 'run_id': 'secret-answer', 'phase': 'attack'}
        a.add(x)
        b.add(y)
        self.assertEqual(a.features(10), b.features(10))

    def test_unsorted_stream_rejected(self):
        with self.assertRaises(ValueError):
            list(p.window_rows([event(2), event(1)], 0, 10 * p.NS, {'a': {'history_seconds': 5, 'step_seconds': 1}}, 'r', 'p'))

    def test_window_start_utc_alignment_with_fractional_run_start(self):
        rows = list(p.window_rows([event(2), event(8)], p.NS + 100, 12 * p.NS,
                                {'a': {'history_seconds': 5, 'step_seconds': 1}}, 'r', 'p'))
        self.assertTrue(all(r['end_ns'] % p.NS == 0 and r['start_ns'] >= p.NS + 100 for r in rows))


class Native(unittest.TestCase):
    def test_nanoseconds_and_timezone(self):
        a = '2026-11-30T01:02:03.123456789Z'
        self.assertEqual(p.utc(p.ns_time(a)), a)
        self.assertEqual(p.ns_time(a), p.ns_time('2026-11-30T08:02:03.123456789+07:00'))
        self.assertEqual(p.ns_time(a) - p.ns_time('2026-11-30T01:02:03.123456788Z'), 1)

    def test_ipv4_mapped_ipv6(self):
        self.assertEqual(p.ip('::ffff:10.42.1.12'), '10.42.1.12')
        self.assertIsNone(p.ip('not-an-IP'))

    def test_ip_plus_port_and_reply_direction(self):
        t = p.Topology.__new__(p.Topology)
        t.mapping = {('10.42.1.2', 8080): ('frontend',)}
        t.node_ips = {'192.168.141.142'}
        self.assertEqual(t.destination('10.42.1.2', 8080), ('frontend', 'service'))
        self.assertEqual(t.destination('10.42.1.2', 55000), (None, 'other'))
        self.assertEqual(t.destination('192.168.141.142', 18080), (None, 'node'))

    def test_raw_send_enrichment_without_receipt(self):
        raw = {'time': '2026-11-30T00:00:01Z', 'process_kprobe': {'policy_name': 'boutique-tcp-connect',
            'function_name': 'tcp_sendmsg', 'process': {'binary': '/app/server', 'pod': {'uid': 'uid', 'namespace': 'boutique'}},
            'args': [{'int_arg': 321}, {'sock_arg': {'daddr': '::ffff:10.0.0.1', 'dport': 80}}]}}
        native = p.raw_info(raw)
        self.assertEqual(native['bytes_requested'], 321)
        record = {'timestamp': raw['time'], 'event_type': 'tcp_send', 'pod_uid': 'uid', 'binary': '/app/server', 'exec_id': None,
                  'schema_version': 4, 'raw_file': 'raw/n.ndjson', 'raw_line': 1, 'payload_bytes_from_receipt': 99999}
        top = p.Topology.__new__(p.Topology)
        top.mapping, top.node_ips, top.source_roles, top.allowed = {}, set(), {}, set()
        c = p.canonical(record, native, top, 'r', 1)
        self.assertEqual(c['bytes_requested'], 321)
        self.assertNotIn('payload_bytes_from_receipt', c)
        record['bytes_requested'] = 99
        with self.assertRaises(ValueError):
            p.canonical(record, native, top, 'r', 1)

    def test_file_hook_is_not_a_process_exec(self):
        native = p.raw_info({'time': '2026-11-30T00:00:01Z', 'process_kprobe': {'policy_name': 'boutique-file-read',
            'process': {'pod': {'namespace': 'boutique'}}, 'return': {'int_arg': -13}, 'args': [{'file_arg': {'path': '/fixture/token'}}]}})
        self.assertEqual(native['kind'], 'file_read_permission')
        self.assertEqual(native['kernel_return'], -13)

    def test_feature_allowlist_excludes_answer_fields(self):
        forbidden = {'label', 'phase', 'scenario_id', 'run_id', 'pod_uid', 'schema_version', 'is_actor', 'operation_id', 'evidence'}
        self.assertFalse(set(p.FEATURES) & forbidden)
        self.assertFalse(set(p.FEATURES) & set(p.EXPLORATORY))


if __name__ == '__main__':
    unittest.main()
