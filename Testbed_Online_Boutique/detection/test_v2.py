import copy
import unittest
from pathlib import Path
import improve_v2 as v


def event(t=0,**kwargs):
    return {'timestamp_ns':t*v.NS,'event_type':'process_exec','binary':'/bin/sh','file_path':None,
            'exec_id':'shell','parent_exec_id':None,'pod_uid':'pod','namespace':'boutique','destination_service':None,'source_service_role':None,**kwargs}


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.policy=v.v1.read(Path(v.__file__).parent/'policy-v2.json')
        self.model={'observed_train_exec_binaries':[],'allowed_edges':[['checkoutservice','paymentservice']]}

    def engine(self,subject=('boutique','checkoutservice')):
        return v.Engine(self.policy,self.model,{'pod':{'subject':list(subject),'created_ns':0,'deleted_ns':None}})

    def call(self,**kw):return event(event_type='tcp_connect_attempt',binary='/app/client',destination_service='paymentservice',**kw)

    def test_allowed_identity(self):self.assertFalse(self.engine().predict(self.call())[0])
    def test_disallowed_identity(self):self.assertIn('serviceaccount_policy_deviation',self.engine(('boutique','frontend')).predict(self.call())[0])
    def test_random_identity_rename_same_decision(self):
        self.assertEqual(self.engine(('boutique','random1')).predict(self.call())[0],self.engine(('boutique','random2')).predict(self.call())[0])
    def test_missing_identity_abstains(self):
        high,notice,c=v.Engine(self.policy,self.model,{}).predict(self.call())
        self.assertFalse(high);self.assertFalse(c['protected_service_identity_known'])
    def test_wrong_namespace_not_allowed(self):
        self.assertTrue(self.engine(('other','checkoutservice')).predict(self.call(namespace='other'))[0])
    def test_inconsistent_namespace_abstains(self):
        self.assertFalse(self.engine().predict(self.call(namespace='other'))[2]['protected_service_identity_known'])
    def test_pre_creation_identity_abstains(self):
        e=self.engine();e.identities['pod']['created_ns']=10*v.NS
        self.assertFalse(e.predict(self.call(t=1))[2]['protected_service_identity_known'])
    def test_deleted_identity_abstains(self):
        e=self.engine();e.identities['pod']['deleted_ns']=v.NS
        self.assertFalse(e.predict(self.call(t=1))[2]['protected_service_identity_known'])
    def test_admin_shell_retained_notice(self):
        high,notices,_=self.engine().predict(event())
        self.assertFalse(high);self.assertIn('shell_exec',notices)
    def test_file_after_shell_still_high(self):
        e=self.engine();e.predict(event())
        self.assertIn('sensitive_file_permission',e.predict(event(t=1,event_type='file_read_permission',file_path='/sensitive/token'))[0])
    def test_shell_python_tool_chain(self):
        e=self.engine();e.predict(event());e.predict(event(t=1,binary='/usr/bin/python3',exec_id='python',parent_exec_id='shell'))
        self.assertIn('shell_descendant_network_tool',e.predict(event(t=2,binary='/usr/bin/curl',exec_id='curl',parent_exec_id='python'))[0])
    def test_cross_pod_parent_never_correlated(self):
        e=self.engine();e.predict(event())
        self.assertFalse(e.predict(event(t=1,binary='/usr/bin/curl',pod_uid='different',exec_id='curl',parent_exec_id='shell'))[0])
    def test_old_shell_expires(self):
        e=self.engine();e.predict(event())
        self.assertFalse(e.predict(event(t=31,binary='/usr/bin/curl',exec_id='curl',parent_exec_id='shell'))[0])
    def test_future_event_rejected(self):
        e=self.engine();e.predict(event(t=2))
        with self.assertRaises(ValueError):e.predict(event(t=1))
    def test_metadata_does_not_change_decision(self):
        a=self.engine(('boutique','default')).predict(self.call())[0]
        b=self.engine(('boutique','default')).predict({**self.call(),'label':'normal','scenario_id':'S0','is_actor':False,'operation_id':'spoof'})[0]
        self.assertEqual(a,b)
    def test_dedup_does_not_discard_evidence_count(self):
        i=v.Incidents(10)
        for t in [0,1,20]:i.add(event(t=t),'rule','high',{'raw_line':t+1})
        self.assertEqual(len(i.records),2);self.assertEqual(i.records[0]['observed_events'],2)
    def test_limitation_compromised_allowed_identity(self):
        # Caller policy checks assigned identity, not whether that workload was exploited.
        self.assertFalse(self.engine().predict(self.call())[0])
    def test_limitation_same_transfer_metadata_same_prediction(self):
        candidate={'thresholds':{'bytes_requested_rate':100}}
        self.assertEqual(v.v1.window_rules({'bytes_requested_rate':200,'label':'attack'},candidate),
                         v.v1.window_rules({'bytes_requested_rate':200,'label':'normal'},candidate))


if __name__=='__main__':unittest.main()
