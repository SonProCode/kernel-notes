"""Remove one owned mesh policy using an API UID precondition (also TTL reaper)."""
import json,sys,time
from pathlib import Path
from mesh_policy import delete
from gd6_common import NS,get,save

if __name__=='__main__':
    path=Path(sys.argv[1]);lease=json.loads(path.read_text())
    if any(p['metadata']['name']==lease['name'] for p in get('-n',NS,'get',lease['kind'])['items']):
        delete(lease['kind'],lease['plural'],lease['name'],lease['uid'],lease['owner'])
        save(path.with_name(path.stem+'-expired.json'),{'deleted_ns':time.time_ns(),'lease':lease})
