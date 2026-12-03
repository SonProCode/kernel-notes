"""Acquisition admissibility tests. Fixtures never contact the cluster."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import holdout_pipeline as pipeline


class NewCohortTests(unittest.TestCase):
    def setUp(self):
        self.plan=copy.deepcopy(pipeline.read(pipeline.LAB/'experiments/repeat-protocol-v3.json'))
        self.temp=tempfile.TemporaryDirectory();self.lab=Path(self.temp.name).resolve()
        (self.lab/'experiments').mkdir();(self.lab/'runs').mkdir()
        self.batch=self.lab/'runs/batch-new';self.batch.mkdir()
        coordinator=self.batch/'coordinator.py';coordinator.write_bytes(b'fixture coordinator')
        self.plan['source_sha256']['repeat_batch.py']=pipeline.sha(coordinator)
        cases=[]
        for i,case in enumerate(self.plan['cases']):
            c={**case,'run_id':'new-run-'+str(i),'status':'completed'}
            run=self.lab/'runs'/c['run_id'];run.mkdir();(run/'dataset.tar.gz').write_bytes(b'fixture '+str(i).encode())
            c['archive']=pipeline.sha(run/'dataset.tar.gz');cases.append(c)
        self.state={'status':'completed','cases':cases,'coordinator_sha256':pipeline.sha(coordinator)}
        self.review={'passed':True,'cases':[{'case_id':c['case_id'],'run_id':c['run_id'],'passed':True} for c in cases],'pairs':[]}
        for rnd in [1,2,3]:
            for family in ['S4','S5']:
                pair={'round':rnd,'family':family,'passed':True}
                for variant,key in [('control','control_run'),('action','intervention_run')]:
                    pair[key]=next(c['run_id'] for c in cases if c['round']==rnd and c['family']==family and c['variant']==variant)
                self.review['pairs'].append(pair)
        self.patcher=patch.object(pipeline,'LAB',self.lab);self.patcher.start();self.write()
    def tearDown(self):self.patcher.stop();self.temp.cleanup()
    def write(self):
        for p in [self.lab/'experiments/repeat-protocol-v3.json',self.batch/'protocol.json']:p.write_text(json.dumps(self.plan),encoding='utf-8')
        self.state['protocol_sha256']=pipeline.sha(self.batch/'protocol.json')
        for name,value in [('batch.json',self.state),('cohort-review.json',self.review)]:
            (self.batch/name).write_text(json.dumps(value),encoding='utf-8')
    def rejected(self,why):
        self.write()
        with self.assertRaisesRegex(ValueError,why):pipeline.checked_cases(self.batch)
    def test_all_new_rows_are_evaluation_only(self):
        rows=pipeline.checked_cases(self.batch)
        self.assertEqual(len(rows),24);self.assertEqual({r['split'] for r in rows},{'holdout'})
    def test_carried_case_cannot_be_new_test(self):
        self.state['cases'][0]['carried_forward']=True;self.rejected('Old/failed')
    def test_incomplete_acquisition_cannot_be_scored(self):
        self.state['status']='running';self.rejected('Acquisition')
    def test_failed_final_health_cannot_be_scored(self):
        self.state['final_environment_errors']=['Pod restarted'];self.rejected('Final environment')
    def test_successful_review_of_different_run_rejected(self):
        self.review['cases'][0]['run_id']='other-run';self.rejected('different cases')
    def test_duplicate_control_pair_rejected(self):
        self.review['pairs'][1]=copy.deepcopy(self.review['pairs'][0]);self.rejected('Missing/duplicate')
    def test_pair_references_wrong_action_rejected(self):
        self.review['pairs'][0]['intervention_run']=self.review['pairs'][0]['control_run'];self.rejected('different run')
    def test_changed_action_arguments_rejected(self):
        self.state['cases'][0]['args']=['--scenario','S5'];self.rejected('configuration changed')
    def test_archive_corruption_rejected(self):
        case=self.state['cases'][0];(self.lab/'runs'/case['run_id']/'dataset.tar.gz').write_bytes(b'changed')
        self.rejected('Archive differs')


class AggregationTests(unittest.TestCase):
    def test_unknown_kept_out_of_binary_denominator(self):
        reports=[{'high_metrics':{'total':10,'tp':1,'fn':1,'fp':1,'tn':3,'unknown':4,'unknown_alerts':2}}]
        metrics=pipeline.aggregate_metrics(reports,'high_metrics')
        self.assertEqual(metrics['fpr'],.25);self.assertEqual(metrics['recall'],.5)
        self.assertEqual(metrics['unknown'],4);self.assertEqual(metrics['unknown_alerts'],2)


if __name__=='__main__':unittest.main()
