"""Ensure the independent auditor rejects corrupted COPIES of a v4 run.

Never edits the source evidence. A temporary fixture stays under derived/ and
its resolved target is checked before recursive cleanup on Windows.
"""
import argparse,json,shutil,tempfile
from pathlib import Path
from audit_s2 import audit


def main():
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);ap.add_argument('--report',type=Path,required=True);a=ap.parse_args()
    original=a.run.resolve();assert json.loads((original/'protocol.json').read_text())['cleanup_witness_required']
    base=Path(__file__).resolve().parent.parent/'derived';base.mkdir(exist_ok=True)
    temp=tempfile.TemporaryDirectory(prefix='gd6-audit-negative-',dir=base);target=Path(temp.name).resolve()
    assert target.is_relative_to(base.resolve()) and target.name.startswith('gd6-audit-negative-')
    results=[]
    try:
        fixture=target/'fixture';shutil.copytree(original,fixture)
        cases=json.loads((fixture/'status.json').read_text())['cases']
        def rejects(label,fn,expected):
            path,changed=fn();previous=path.read_bytes();path.write_bytes(changed)
            try:
                try:audit(fixture)
                except ValueError as e:
                    assert expected in str(e),(label,str(e));results.append({'case':label,'rejected':True,'reason':str(e)})
                else:raise AssertionError('Auditor accepted corrupted fixture: '+label)
            finally:path.write_bytes(previous)
        def bad_rpc():
            p=fixture/cases[0]['id']/'allowed.ndjson';r=[json.loads(s) for s in p.read_text().splitlines()];r[0].update(code='DEADLINE_EXCEEDED',transaction_id=None);return p,(''.join(json.dumps(x)+'\n' for x in r)).encode()
        def bad_cleanup():
            p=fixture/'cleanup-witness.json';r=json.loads(p.read_text());r['passed']=False;return p,(json.dumps(r)+'\n').encode()
        def missing_native():
            case=next(c for c in cases if c['mode']=='watch');p=fixture/case['id']/'decisions.ndjson';r=[json.loads(s) for s in p.read_text().splitlines()];r[0]['raw_sha256']='0'*64;return p,(''.join(json.dumps(x)+'\n' for x in r)).encode()
        rejects('normal_rpc_failure',bad_rpc,'Approved RPC or recovery failed')
        rejects('cleanup_not_confirmed',bad_cleanup,'graceful cleanup witness')
        rejects('native_reference_missing',missing_native,'Decision raw references missing')
        result={'passed':True,'source_run':original.name,'source_evidence_modified':False,'negative_fixtures':results}
        a.report.write_bytes((json.dumps(result,indent=2)+'\n').encode());print(json.dumps(result))
    finally:
        assert target.is_relative_to(base.resolve()) and target.name.startswith('gd6-audit-negative-');temp.cleanup()

if __name__=='__main__':main()
