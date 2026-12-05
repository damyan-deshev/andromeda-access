import json
from pathlib import Path
import unittest

from andromeda_protocols.events import dispatch_event
from andromeda_protocols.icon200 import Profile


class EventBoundaryTests(unittest.TestCase):
    def payload(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/native-e2e.json').read_text())
        return bytearray.fromhex(fixture['event_payloads'][0]['payload'])

    def test_unknown_lane_has_no_fabricated_door_and_unmapped_records_survive(self):
        data=self.payload();data[28]=7
        result=dispatch_event(bytes(data),Profile(model=13,firmware=735),canonical=13)
        self.assertEqual(result['events'][0]['door'],0)
        result=dispatch_event(bytes(data),Profile(model=13,firmware=735),canonical=42)
        self.assertEqual(result['events'][0]['kind'],'unmapped')
        self.assertEqual(result['events'][0]['payload'],data.hex())

    def test_specialized_models_are_rejected_before_access_record_decoding(self):
        for model in (21,25,30):
            with self.subTest(model=model),self.assertRaisesRegex(ValueError,'unavailable'):
                dispatch_event(bytes(self.payload()),Profile(model=model,firmware=735))
