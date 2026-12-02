import copy
import unittest
import harden_v21 as h
from test_v2 import event


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.p=h.policy();self.model={'observed_train_exec_binaries':[],'allowed_edges':[['checkoutservice','paymentservice']]}
    def engine(self,p=None):return h.Engine(p or self.p,self.model,{})
    def test_restore_legacy_edge_outside_payment(self):
        e=event(event_type='tcp_send',source_service_role='cartservice',destination_service='shippingservice')
        self.assertIn('declared_service_edge',self.engine().predict(e)[0])
    def test_allowed_legacy_edge_stays_quiet(self):
        e=event(event_type='tcp_send',source_service_role='checkoutservice',destination_service='paymentservice')
        self.assertFalse(self.engine().predict(e)[0])
    def test_missing_uid_rejected_without_graph_mutation(self):
        engine=self.engine()
        for uid in [None,'','   ',123]:
            with self.assertRaises(ValueError):engine.predict(event(pod_uid=uid))
        self.assertEqual(engine.graph,{})
        self.assertIsNone(engine.last)
    def test_missing_namespace_rejected(self):
        with self.assertRaises(ValueError):self.engine().predict(event(namespace=None))
    def test_uid_cannot_change_namespace(self):
        e=self.engine();e.predict(event())
        with self.assertRaises(ValueError):e.predict(event(t=1,namespace='other'))
    def test_disabled_high_rules_do_not_fire(self):
        p=copy.deepcopy(self.p);p['high_rules']=[]
        self.assertFalse(self.engine(p).predict(event(event_type='file_read_permission',file_path='/token'))[0])
    def test_unknown_rule_is_error(self):
        p=copy.deepcopy(self.p);p['high_rules']=['typo']
        with self.assertRaises(ValueError):self.engine(p)
    def test_ns_precision_and_timezone(self):
        s='2026-12-02T00:00:00.123456789Z'
        self.assertEqual(h.timestamp_ns(s)%h.NS,123456789)
        self.assertEqual(h.timestamp_ns(s),h.timestamp_ns('2026-12-02T07:00:00.123456789+07:00'))
        self.assertEqual(h.timestamp_ns('2026-12-02T00:00:00.123456790Z')-h.timestamp_ns(s),1)
    def test_invalid_ns_rejected(self):
        for value in [None,True,-1,1.5]:
            with self.assertRaises(ValueError):self.engine().predict({**event(),'timestamp_ns':value})
    def test_incident_cannot_reverse(self):
        i=h.Incidents(10);i.add(event(t=20),'r','high',{})
        with self.assertRaises(ValueError):i.add(event(t=1),'r','high',{})
        self.assertEqual((i.records[0]['first_ns'],i.records[0]['last_ns']),(20*h.NS,20*h.NS))
    def test_bad_event_shape_rejected_before_state_change(self):
        for patch in [{'event_type':None},{'exec_id':[]},{'binary':{}},{'parent_exec_id':[]}]:
            e=self.engine()
            with self.assertRaises(ValueError):e.predict({**event(),**patch})
            self.assertEqual(e.graph,{})
            self.assertIsNone(e.last)


if __name__=='__main__':unittest.main()
