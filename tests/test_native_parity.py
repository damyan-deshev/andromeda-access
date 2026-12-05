"""Frozen packets and Firebird rows from the original application on Windows7."""
import collections
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from andromeda_access.discovery import identify_module
from andromeda_access.emulator import ControllerProfile, Module, Emulator
from andromeda_access.fields import information
from andromeda_access.service import Service
from andromeda_access.store import Store

FIXTURE=Path(__file__).parent/'fixtures'/'native-e2e.json'


class NativeParityTests(unittest.TestCase):
    def test_native_windows_card_packets_and_persisted_events(self):
        fixture=json.loads(FIXTURE.read_text())
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            wire=root/'mac-wire.jsonl'
            module=Module([ControllerProfile(**p) for p in fixture['profiles']],log=wire)
            with Emulator(module) as emulator:
                rows=[{'_table':'PORTS','P_ID':1,'P_ADDRESS':f'127.0.0.1:{emulator.ports["tcp"]}'}]
                for n in (1,2,3):
                    rows.extend([
                        {'_table':'CONTROLLERS','C_ID':n,'C_NAME':f'Controller {n}','C_ADDRESS':n,'C_TYPE':11,'C_CFG':'','PORTS_P_ID':1},
                        {'_table':'DOORS','D_ID':n,'D_NAME':f'Door {n}','D_NUMB':1,'CONTROLLERS_C_ID':n},
                        {'_table':'USERS_DOORS','USERS_CD_ID':1,'DOORS_D_ID':n,'SOTACTIVE':0},
                    ])
                rows.append({'_table':'USERS','CD_ID':1,'CD_NUMBER':'0000000123','CD_NAME':'Synthetic user','CD_PASS':'1234','CD_TS':0,'CD_ACTIVE':1})
                export=root/'tool.jsonl';export.write_text('\n'.join(json.dumps(row) for row in rows))
                store=Store(root/'mac.sqlite');store.import_tool(export)
                service=Service(store)
                state=store.state();card_id=state['cards'][0]['id']
                for controller in state['controllers']:
                    plan=service.plan(controller['id'],card_id)
                    self.assertEqual(service.apply(plan['id'])['state'],'verified')
                requests=[json.loads(line)['request'] for line in wire.read_text().splitlines()]
                actual=[value for value in requests if bytes.fromhex(value)[2]==0xd1]
                self.assertEqual(sorted(actual),sorted(fixture['native_d1_requests']))
                # Deliver the exact archived payloads seen by the Windows application.
                for event in fixture['event_payloads']:
                    c=module.controllers[event['address']]
                    c.events.append({'sequence':len(c.events)+1,'payload':event['payload']})
                address_by_id={c['id']:c['bus_address'] for c in state['controllers']}
                for controller in state['controllers']:
                    self.assertEqual(service.poll(controller['id'])['received'],4)
                    self.assertEqual(service.poll(controller['id'])['received'],0)
                actual_rows=[]
                for row in store.events()['events']:
                    data=row['data']
                    actual_rows.append({'controller_address':address_by_id[row['controller_id']],
                        'event_type':int(row['kind']),'card':row['number'],'reader':data['reader'],
                        'timestamp':data['timestamp'].split('.')[0], 'known_card':data['card_id'] is not None})
                    self.assertIsNotNone(data['door_id'])
                canonical=lambda rows:collections.Counter(json.dumps(row,sort_keys=True) for row in rows)
                self.assertEqual(canonical(actual_rows),canonical(fixture['native_events']))
                self.assertEqual(len(actual_rows),12)
                # A local revoke uses the same state model and removes the final permissions.
                store.save_card({'id':card_id,'number':'123','label':'Synthetic user','active':0,'door_ids':[]})
                for controller in state['controllers']:
                    plan=service.plan(controller['id'],card_id)
                    self.assertEqual(service.apply(plan['id'])['state'],'verified')
                    self.assertNotIn('0000000123',module.controllers[controller['bus_address']].cards)

    def test_observed_icon50_firmware739_identification(self):
        fixture=json.loads((FIXTURE.parent/'icon50-739.json').read_text())
        info=information(bytes.fromhex(fixture['version']),35)
        self.assertEqual((info['hardware'],info['model'],info['firmware']),(12,31,739))
        self.assertEqual((info['readers'],info['max_cards'],info['max_events']),(1,1526,3056))
        self.assertEqual(info['time_schedules'],0)

    def test_broadcast_identification_adopts_controller_address(self):
        module=Module([ControllerProfile(address=35,firmware=739)])
        with Emulator(module) as emulator:
            found=identify_module('127.0.0.1',emulator.ports['tcp'])
            self.assertEqual(found['bus_address'],35)
            self.assertEqual(found['firmware'],'739')


if __name__=='__main__':unittest.main()
