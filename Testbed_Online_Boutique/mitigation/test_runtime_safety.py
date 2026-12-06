"""Fault-injection checks for live actuator and truthful completion boundaries.

Run on lab-cp with the pinned detector dependencies. All API/process calls in
these tests are mocked; separate real-API and full pilot runs provide live proof.
"""
import copy,io,json,subprocess,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import gd6_common as common
from live_s2 import LiveS2
from mesh_policy import authorization


class RuntimeSafety(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.out=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def subject(self):return {'metadata':{'name':'test','namespace':'boutique','uid':'source-uid','labels':{common.SUBJECT:'unique'},'annotations':{common.OPTIN:'true'}},'spec':{'serviceAccountName':'default'}}
    def api_context(self):return patch('gd6_common.get',side_effect=[self.subject(),{'items':[self.subject()]}])

    def test_fresh_healthy_action_gate_accepts(self):
        live=LiveS2(self.out,'test','auto')
        try:live.action_gate(time.time_ns())
        finally:live.close()

    def test_loss_stop_and_aged_events_disarm(self):
        live=LiveS2(self.out,'test','auto')
        try:
            for failed,stopped,age in [('lost export stream',False,0),(None,True,0),(None,False,16*10**9),(None,False,-3*10**9)]:
                live.failed=failed;live.stop.set() if stopped else live.stop.clear()
                with self.subTest(failed=failed,stopped=stopped,age=age),self.assertRaises(ValueError):live.action_gate(time.time_ns()-age)
        finally:live.close()

    def test_precreate_gate_prevents_any_mutation(self):
        with self.api_context(),patch('gd6_common.k') as mutate:
            with self.assertRaisesRegex(ValueError,'lost'):
                common.quarantine(self.subject(),'owner',self.out,action_gate=Mock(side_effect=ValueError('lost telemetry')))
            mutate.assert_not_called()

    def test_loss_during_api_create_compensates_by_uid(self):
        gate=Mock(side_effect=[None,ValueError('collector died during API call')])
        with self.api_context(),patch('gd6_common.k',return_value=json.dumps({'metadata':{'uid':'policy-uid'}})),patch('gd6_common.subprocess.run'),patch('gd6_common.delete_policy') as delete:
            with self.assertRaisesRegex(ValueError,'collector died'):common.quarantine(self.subject(),'owner',self.out,action_gate=gate)
            self.assertEqual(gate.call_count,2);self.assertEqual(delete.call_args.args[1:3],('policy-uid','owner'))
            self.assertTrue(list(self.out.glob('*-aborted.json')))

    def test_lease_write_failure_removes_created_policy(self):
        with self.api_context(),patch('gd6_common.k',return_value=json.dumps({'metadata':{'uid':'policy-uid'}})),patch('gd6_common.save',side_effect=OSError('disk full')),patch('gd6_common.subprocess.run') as timer,patch('gd6_common.delete_policy') as delete:
            with self.assertRaisesRegex(OSError,'disk full'):common.quarantine(self.subject(),'owner',self.out)
            delete.assert_called_once();timer.assert_not_called()

    def test_timer_registration_failure_removes_created_policy(self):
        with self.api_context(),patch('gd6_common.k',return_value=json.dumps({'metadata':{'uid':'policy-uid'}})),patch('gd6_common.subprocess.run',side_effect=OSError('systemd unavailable')),patch('gd6_common.delete_policy') as delete:
            with self.assertRaisesRegex(OSError,'systemd unavailable'):common.quarantine(self.subject(),'owner',self.out)
            delete.assert_called_once()

    def test_mesh_evidence_write_failure_rolls_back_even_without_ttl(self):
        with patch('mesh_policy.k',return_value=json.dumps({'metadata':{'name':'gd6-mock','uid':'mesh-uid'}})),patch('mesh_policy.save',side_effect=OSError('disk full')),patch('mesh_policy.delete') as delete:
            with self.assertRaisesRegex(OSError,'disk full'):authorization('owner',self.out,ttl=0)
            self.assertEqual(delete.call_args.args[3:5],('mesh-uid','owner'))

    def test_partial_collector_start_closes_without_masking_original_error(self):
        live=LiveS2(self.out,'test','watch');live.refresh=Mock();process=Mock(stdout=io.StringIO(''));process.wait.return_value=0
        agents={'items':[{'metadata':{'name':'a'},'spec':{'nodeName':'w1'}},{'metadata':{'name':'b'},'spec':{'nodeName':'w2'}}]}
        with patch('live_s2.get',return_value=agents),patch('live_s2.subprocess.Popen',side_effect=[process,OSError('second exporter failed')]):
            with self.assertRaisesRegex(OSError,'second exporter failed'):live.start()
            live.close();live.close()
        process.terminate.assert_called_once();self.assertTrue(live.events.closed);self.assertFalse(live.actions)

    def test_native_sidecar_does_not_hide_missing_application_status(self):
        pod={'metadata':{},'spec':{'containers':[{'name':'main'}],'initContainers':[{'name':'proxy','restartPolicy':'Always'},{'name':'init'}]},'status':{'containerStatuses':[],'initContainerStatuses':[{'name':'proxy','ready':True},{'name':'init','ready':False}]}}
        self.assertFalse(common.pod_ready(pod));pod['status']['containerStatuses']=[{'name':'main','ready':True}];self.assertTrue(common.pod_ready(pod))
        pod['metadata']['deletionTimestamp']='2026-12-06T00:00:00Z';self.assertFalse(common.pod_ready(pod))

    def test_cleanup_deadline_never_reports_success_with_remaining_pod(self):
        def api(*a):return {'items':[{'metadata':{'uid':'pending','labels':{'experiment-run':'run'}}}]} if 'pods' in a else {'spec':{'replicas':0}}
        with patch('gd6_common.get',side_effect=api),patch('gd6_common.time.monotonic',side_effect=[0,2]):
            with self.assertRaisesRegex(ValueError,'remain'):common.wait_lab_cleanup(timeout=1)

if __name__=='__main__':unittest.main(verbosity=2)
