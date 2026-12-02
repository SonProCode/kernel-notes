import copy,json,random,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import semantic_release_gate as gate
import harden_v21 as production
from test_v2 import event
from semantic_reference import Reference,validate_policy,compare_record,NS


class SemanticGateTests(unittest.TestCase):
    def setUp(self):
        self.p=production.policy()
        self.model={'allowed_edges':[['checkoutservice','paymentservice'],['cartservice','redis-cart']],
                    'observed_train_exec_binaries':['/app/server']}
    def test_reject_malformed_policy(self):
        patches=[{'high_rules':''},{'high_rules':{}},{'notice_rules':['typo']},{'shell_lookback_seconds':True},
                 {'shell_lookback_seconds':-1},{'max_parent_hops':0},{'max_parent_hops':100},
                 {'dedup_seconds':float('nan')},{'dedup_seconds':float('inf')},{'protected_service':''},
                 {'allowed_source_subjects':['boutique','checkoutservice']},{'high_rules':['sensitive_file_permission']*2}]
        for patch in patches:
            with self.subTest(patch=patch),self.assertRaises(ValueError):validate_policy({**copy.deepcopy(self.p),**patch})
    def test_empty_enabled_rules_is_valid_list(self):
        self.assertTrue(validate_policy({**self.p,'high_rules':[]}))
    def test_wrong_reason_same_alarm_count_is_rejected(self):
        expected=(['serviceaccount_policy_deviation'],[],{})
        with self.assertRaises(ValueError):compare_record(expected,{'high':['sensitive_file_permission'],'notices':[]})
    def test_removed_alarm_rejected(self):
        with self.assertRaises(ValueError):compare_record((['sensitive_file_permission'],[],{}),None)
    def test_added_alarm_rejected(self):
        with self.assertRaises(ValueError):compare_record(([],[],{}),{'high':['sensitive_file_permission'],'notices':[]})
    def test_changed_severity_rejected(self):
        with self.assertRaises(ValueError):compare_record(([],['shell_exec'],{}),{'high':['shell_exec'],'notices':[]})
    def test_duplicate_tag_rejected(self):
        with self.assertRaises(ValueError):compare_record(([],['shell_exec'],{}),{'high':[],'notices':['shell_exec']*2})
    def test_reference_does_not_use_future_parent(self):
        events=[event(t=0,binary='/usr/bin/curl',exec_id='curl',parent_exec_id='later'),event(t=1,exec_id='later')]
        oracle=Reference(events,self.p,self.model,{})
        self.assertNotIn('shell_descendant_network_tool',oracle.decision(0)[0])
    def test_exact_lookback_boundary_and_one_ns_after(self):
        for age,expected in [(30*NS,True),(30*NS+1,False)]:
            events=[event(exec_id='parent'),event(timestamp_ns=age,binary='/usr/bin/curl',exec_id='child',parent_exec_id='parent')]
            oracle=Reference(events,self.p,self.model,{})
            engine=production.Engine(self.p,self.model,{})
            for i,e in enumerate(events):self.assertEqual(engine.predict(e),oracle.decision(i))
            self.assertEqual('shell_descendant_network_tool' in oracle.decision(1)[0],expected)
    def test_observation_refresh_is_explicit_not_process_start_age(self):
        # Frozen policy uses last observation, not original process start time.
        events=[event(exec_id='parent'),event(t=60,event_type='tcp_send',exec_id='parent'),
                event(t=61,binary='/usr/bin/curl',exec_id='child',parent_exec_id='parent')]
        oracle=Reference(events,self.p,self.model,{})
        engine=production.Engine(self.p,self.model,{})
        for i,e in enumerate(events):self.assertEqual(engine.predict(e),oracle.decision(i))
        self.assertIn('shell_descendant_network_tool',oracle.decision(2)[0])
    def test_identity_lifetime_boundaries_abstain(self):
        identities={'pod':{'subject':['boutique','other'],'created_ns':10,'deleted_ns':20}}
        events=[event(timestamp_ns=t,event_type='tcp_send',destination_service='paymentservice') for t in [9,10,19,20]]
        oracle=Reference(events,self.p,self.model,identities)
        engine=production.Engine(self.p,self.model,identities)
        for i,e in enumerate(events):
            self.assertEqual(engine.predict(e),oracle.decision(i))
            self.assertEqual(oracle.decision(i)[2]['protected_service_identity_known'],i in [1,2])
    def test_hop_limit_at_four_and_five(self):
        for depth,expected in [(4,True),(5,False)]:
            events=[event(exec_id='0')]
            for j in range(1,depth):events.append(event(t=j,binary='/usr/bin/python3',exec_id=str(j),parent_exec_id=str(j-1)))
            events.append(event(t=depth,binary='/usr/bin/curl',exec_id='tool',parent_exec_id=str(depth-1)))
            oracle=Reference(events,self.p,self.model,{})
            engine=production.Engine(self.p,self.model,{})
            for i,e in enumerate(events):self.assertEqual(engine.predict(e),oracle.decision(i))
            self.assertEqual('shell_descendant_network_tool' in oracle.decision(len(events)-1)[0],expected)
    def test_failed_audit_replaces_old_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            report=Path(folder)/'report.json';report.write_text('{"passed": true}',encoding='utf-8')
            with patch.object(gate,'evaluate',side_effect=ValueError('deliberate failure')):
                with self.assertRaisesRegex(ValueError,'deliberate failure'):gate.main(['--report',str(report)])
            result=json.loads(report.read_text(encoding='utf-8'))
            self.assertFalse(result['passed']);self.assertEqual(result['status'],'failed')
    def test_report_cannot_overwrite_released_input(self):
        with self.assertRaisesRegex(ValueError,'outside released'):gate.main(['--report',str(gate.HERE/'results/v2.1/policy.json')])
    def test_differential_randomized_streams(self):
        # Stable binaries per exec ID; random parents include cycles and unseen IDs.
        rng=random.Random(20261202)
        identities={'p0':{'subject':['boutique','checkoutservice'],'created_ns':0,'deleted_ns':None},
                    'p1':{'subject':['boutique','other'],'created_ns':0,'deleted_ns':None}}
        total=0
        for trial in range(150):
            binaries={str(i):rng.choice(['/bin/sh','/usr/bin/curl','/usr/bin/python3','/app/server',None]) for i in range(8)}
            events=[]
            for i in range(100):
                pid=str(rng.randrange(8));pod='p'+str(rng.randrange(3))
                events.append(event(timestamp_ns=i*NS//10,pod_uid=pod,exec_id=pid,parent_exec_id=rng.choice([None,'future']+list(binaries)),
                    binary=binaries[pid],event_type=rng.choice(['process_exec','process_exit','file_read_permission','tcp_send','tcp_connect_attempt']),
                    file_path=rng.choice([None,'/sensitive/token']),source_service_role=rng.choice([None,'cartservice','checkoutservice']),
                    destination_service=rng.choice([None,'paymentservice','shippingservice','redis-cart'])))
            oracle=Reference(events,self.p,self.model,identities)
            engine=production.Engine(self.p,self.model,identities)
            for i,e in enumerate(events):
                actual=engine.predict(e);expected=oracle.decision(i)
                self.assertEqual((sorted(actual[0]),sorted(actual[1]),actual[2]),expected,(trial,i))
                total+=1
        self.assertEqual(total,15000)


if __name__=='__main__':unittest.main()
