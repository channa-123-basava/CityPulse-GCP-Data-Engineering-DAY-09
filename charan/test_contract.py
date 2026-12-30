import unittest
from integration import validate, synthetic


class Contract(unittest.TestCase):
    def test_volume(self):
        result = synthetic(100)
        self.assertEqual(result['violations'], {})
        self.assertEqual(result['source_payment_amount'], '12500.00')
        self.assertEqual(result['rows']['gps_events'], 200)

    def test_dirty_exports(self):
        result = validate([dict(trip_id='1')]*2,
                          [dict(event_id='g',trip_id='1',latitude='91',longitude='0')],
                          [dict(payment_id='p',trip_id='9',amount='2.00')], [])
        self.assertEqual(result['violations'], {'trips.missing_or_duplicate_key':1,
                        'gps_events.coordinates':1,'payments.orphan':1,'trip_events.empty':1})
