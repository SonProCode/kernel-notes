"""Versioned entry point with dataset/model integrity guards before each phase."""
import argparse
from pathlib import Path
import detect as d


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['fit','select','test'])
    p.add_argument('--dataset',type=Path,default=d.DATA)
    p.add_argument('--output',type=Path,default=d.OUT)
    args=p.parse_args()
    d.DATA=args.dataset.resolve();d.OUT=args.output.resolve()
    checksum=d.DATA/'SHA256SUMS'
    for line in checksum.read_text(encoding='utf-8').splitlines():
        digest,name=line.split('  ',1)
        d.need(d.sha(d.DATA/name)==digest,'Prepared artifact hash mismatch: '+name)
    provenance=d.OUT/'run-provenance.json'
    guard={'dataset_checksums_sha256':d.sha(checksum),'dataset_manifest_sha256':d.sha(d.DATA/'dataset-manifest.json'),
           'core_code':d.code_hashes(),'entrypoint_sha256':d.sha(Path(__file__))}
    if provenance.exists():
        d.need(d.read(provenance)==guard,'Dataset/code changed since start; use a new output version')
    else:
        if args.command!='fit':
            model=d.read(d.OUT/'fitted.json')
            d.need(model['code']==guard['core_code'] and model['dataset_manifest_sha256']==guard['dataset_manifest_sha256'],'Cannot adopt existing fit')
            for rel,h in model['input_hashes'].items():d.need(d.sha(d.DATA/rel)==h,'Fit source mutated')
            d.need(d.sha(d.DATA/'baseline/train-normal-statistics.json')==model['train_statistics_sha256'],'Train statistics mutated')
        d.save(provenance,guard)
    {'fit':d.fit,'select':d.select,'test':d.test}[args.command]()


if __name__=='__main__':main()
