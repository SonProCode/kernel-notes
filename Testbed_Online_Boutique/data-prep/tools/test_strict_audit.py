import unittest
import numpy as np
import strict_audit as a


class StrictAuditTests(unittest.TestCase):
    def test_prefix_half_open_nanosecond_boundary(self):
        times=np.array([0,5*a.NS-1,5*a.NS,10*a.NS],dtype=np.int64)
        ends=np.array([5*a.NS,10*a.NS],dtype=np.int64)
        lo=np.searchsorted(times,ends-5*a.NS,side='left')
        hi=np.searchsorted(times,ends,side='left')
        self.assertEqual(a.interval_sum(np.ones(4),lo,hi).tolist(),[2,1])

    def test_distinct_excludes_missing_and_expired_values(self):
        self.assertEqual(a.distinct(['a','a',None,'b'],np.array([0,2]),np.array([2,4])).tolist(),[1,1])

    def test_corrupted_value_rejected(self):
        with self.assertRaises(ValueError):a.same([10,999],[10,20],'corrupt bytes')
        with self.assertRaises(ValueError):a.same([float('nan')],[0],'nonfinite')
        with self.assertRaises(ValueError):a.same([None],[0],'missing is not zero')
        with self.assertRaises(ValueError):a.same([1,2],[1],'length')

    def test_offset_preserves_nanoseconds(self):
        self.assertEqual(a.timestamp('2026-12-01T00:00:00.123456789Z'),a.timestamp('2026-12-01T07:00:00.123456789+07:00'))
        self.assertEqual(a.timestamp('2026-12-01T00:00:00.123456790Z')-a.timestamp('2026-12-01T00:00:00.123456789Z'),1)


if __name__=='__main__':unittest.main()
