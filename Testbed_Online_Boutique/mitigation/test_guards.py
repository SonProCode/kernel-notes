import copy,unittest
from unittest.mock import patch
from gd6_common import target_guard,delete_policy,OWNER,SUBJECT,OPTIN

class Guards(unittest.TestCase):
    def pod(self):return {'metadata':{'uid':'uid1','name':'source','namespace':'boutique','labels':{SUBJECT:'token'},'annotations':{OPTIN:'true'}},'spec':{'serviceAccountName':'default'}}
    def test_valid_source(self):target_guard(self.pod(),'uid1','token')
    def test_uid_reuse_rejected(self):
        with self.assertRaises(ValueError):target_guard(self.pod(),'different','token')
    def test_no_optin_rejected(self):
        p=self.pod();p['metadata']['annotations']={}
        with self.assertRaises(ValueError):target_guard(p,'uid1','token')
    def test_selector_change_rejected(self):
        with self.assertRaises(ValueError):target_guard(self.pod(),'uid1','other')
    def test_protected_identity_rejected_even_if_opted_in(self):
        for sa in ['checkoutservice','paymentservice','frontend']:
            p=self.pod();p['spec']['serviceAccountName']=sa
            with self.assertRaises(ValueError):target_guard(p,'uid1','token')
    def test_managed_pod_rejected(self):
        p=self.pod();p['metadata']['ownerReferences']=[{'uid':'owner'}]
        with self.assertRaises(ValueError):target_guard(p,'uid1','token')
    def test_host_network_rejected(self):
        p=self.pod();p['spec']['hostNetwork']=True
        with self.assertRaises(ValueError):target_guard(p,'uid1','token')
    def test_delete_wrong_owner_never_sends_delete(self):
        with patch('gd6_common.get',return_value={'metadata':{'uid':'uid1','annotations':{OWNER:'different'}}}),patch('gd6_common.k') as command:
            with self.assertRaises(ValueError):delete_policy('gd6-test','uid1','owner')
            command.assert_not_called()
    def test_delete_uses_atomic_api_uid_condition(self):
        with patch('gd6_common.get',return_value={'metadata':{'uid':'uid1','annotations':{OWNER:'owner'}}}),patch('gd6_common.k',return_value='ok') as command:
            self.assertEqual(delete_policy('gd6-test','uid1','owner'),'ok')
            self.assertEqual(command.call_args.kwargs['body']['preconditions'],{'uid':'uid1'})

if __name__=='__main__':unittest.main()
