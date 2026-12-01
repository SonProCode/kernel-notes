import unittest
import detect as d


class Rules(unittest.TestCase):
    def setUp(self):
        self.model={'observed_train_exec_binaries':['/bin/sh'],'allowed_edges':[['checkoutservice','paymentservice']]}

    def test_metadata_cannot_supply_answer(self):
        e={'event_type':'process_exec','binary':'/bin/sh'}
        self.assertEqual(d.event_rules(e,self.model),d.event_rules({**e,'label':'attack','phase':'attack','scenario_id':'S3','pod':'s3-actor'},self.model))

    def test_unknown_role_abstains_not_unauthorized(self):
        e={'event_type':'tcp_send','source_service_role':None,'destination_service':'paymentservice'}
        self.assertEqual(d.event_rules(e,self.model),[])
        e['source_service_role']='checkoutservice'
        self.assertEqual(d.event_rules(e,self.model),[])
        e['source_service_role']='frontend'
        self.assertIn('declared_service_edge',d.event_rules(e,self.model))

    def test_unseen_binary_is_anomaly_not_name_of_actor(self):
        e={'event_type':'process_exec','binary':'/usr/bin/wget'}
        self.assertEqual(set(d.event_rules(e,self.model)),{'unseen_exec_binary','network_tool_exec'})

    def test_missing_and_equal_threshold_do_not_fire(self):
        candidate={'thresholds':{'tcp_attempt_rate':2}}
        self.assertFalse(d.window_rules({'tcp_attempt_rate':None},candidate))
        self.assertFalse(d.window_rules({'tcp_attempt_rate':2},candidate))
        self.assertEqual(d.window_rules({'tcp_attempt_rate':2.1},candidate),['tcp_attempt_rate'])

    def test_unknown_not_counted_as_normal(self):
        c=d.Counter()
        d.score(c,'unknown',True);d.score(c,'normal',True);d.score(c,'attack',False)
        m=d.metric(c)
        self.assertEqual((m['fp'],m['fn'],m['unknown_alerts']),(1,1,1))
        self.assertEqual(m['fpr'],1)

    def test_no_denominator_is_not_perfect_score(self):
        m=d.metric(d.Counter())
        self.assertIsNone(m['precision']);self.assertIsNone(m['recall']);self.assertIsNone(m['fpr'])

    def test_file_event_needs_path(self):
        self.assertFalse(d.event_rules({'event_type':'file_read_permission','file_path':None},self.model))
        self.assertIn('sensitive_file_permission',d.event_rules({'event_type':'file_read_permission','file_path':'/sensitive/token'},self.model))


if __name__=='__main__':unittest.main()
