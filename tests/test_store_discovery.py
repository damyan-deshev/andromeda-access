import json
import tempfile
import unittest
from pathlib import Path

from andromeda_access.discovery import parse_beacon
from andromeda_access.store import Store


class StoreDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory()
        self.root=Path(self.temporary.name)
        self.store=Store(self.root/'access.sqlite')

    def tearDown(self):
        self.temporary.cleanup()

    def test_identity_survives_dhcp_change_and_shared_gateway(self):
        packet=b'Module A\r\n00-04-A3-01-02-03\r\n10.3\r\n1.32\r\n123456\r\n'
        first=parse_beacon(packet,'192.0.2.10','en0')
        second=parse_beacon(packet,'192.0.2.82','en0')
        self.assertEqual(first['identity'],second['identity'])
        for address in range(1,5):
            self.store.save_controller({'label':f'Device {address}','host':first['host'],'bus_address':address,'module_identity':first['identity']})
        other=self.store.save_controller({'label':'Other module','host':'192.0.2.10','bus_address':1})
        changes=self.store.refresh_discovered_addresses([second])
        self.assertEqual(len(changes),4)
        self.assertEqual(self.store.controller(other)['host'],'192.0.2.10')
        self.assertEqual(len(self.store.state()['controllers']),5)
        for malformed in (b'Discovery:',b'a\nb\nc\nd\ne\n',b'x'*4097):
            with self.assertRaises(ValueError):parse_beacon(malformed,'192.0.2.1')

    def test_card_edit_preserves_metadata_and_unknown_doors_roll_back(self):
        controller=self.store.save_controller({'label':'Example','host':'192.0.2.1','bus_address':17})
        door=self.store.save_door({'label':'Door','controller_id':controller,'reader_mask':3})
        card=self.store.save_card({'number':'0012345678','label':'Test','pin':'0012','active':0,'door_ids':[door],'metadata':{'legacy_flag':7}})
        self.store.save_card({'id':card,'number':'0012345678','label':'Updated','door_ids':[door]})
        with self.store.connect() as connection:
            row=connection.execute('SELECT * FROM cards WHERE id=?',[card]).fetchone()
            self.assertEqual((row['pin'],row['active'],json.loads(row['metadata'])),('0012',0,{'legacy_flag':7}))
        with self.assertRaises(ValueError):
            self.store.save_card({'id':card,'number':'0012345678','label':'bad','door_ids':['missing']})
        self.assertEqual(self.store.state()['cards'][0]['label'],'Updated')

    def test_import_idempotence_and_transactional_validation(self):
        rows=[{'_table':'PORTS','P_ID':42,'P_ADDRESS':'192.0.2.10:5000'},
          {'_table':'CONTROLLERS','C_ID':777,'C_NAME':'Example device','C_ADDRESS':23,'PORTS_P_ID':42},
          {'_table':'DOORS','D_ID':999,'D_NAME':'Example door','D_NUMB':1,'CONTROLLERS_C_ID':777},
          {'_table':'USERS','CD_ID':88,'CD_NAME':'Example card','CD_NUMBER':'0000000007','CD_PASS':'0012','CD_ACTIVE':1,'CD_PRIVILEGES':9},
          {'_table':'USERS_DOORS','USERS_CD_ID':88,'DOORS_D_ID':999,'SOTACTIVE':1},
          {'_table':'EVENTS','E_TIME':'2026-01-01 10:00:00','E_TYPE':3}]
        path=self.root/'export.txt';path.write_text('\n'.join(json.dumps(row) for row in rows))
        self.store.import_tool(path)
        self.assertEqual(self.store.import_tool(path),{'already_imported':True})
        state=self.store.state()
        self.assertEqual((len(state['controllers']),len(state['cards']),state['event_count']),(1,1,1))
        self.assertEqual(state['cards'][0]['metadata']['andromeda_tool']['CD_PRIVILEGES'],9)
        with self.store.connect() as connection:
            self.assertEqual(json.loads(connection.execute('SELECT metadata FROM access').fetchone()[0])['andromeda_tool']['SOTACTIVE'],1)
        rows[-1]={'_table':'USERS_DOORS','USERS_CD_ID':88,'DOORS_D_ID':123456,'SOTACTIVE':0}
        bad=Store(self.root/'bad.sqlite');path.write_text('\n'.join(json.dumps(row) for row in rows))
        with self.assertRaises(Exception):bad.import_tool(path)
        self.assertEqual(bad.state()['cards'],[])

    def test_edit_cannot_leave_permissions_on_a_previous_physical_card(self):
        card=self.store.save_card({'number':'123','label':'Original'})
        with self.assertRaisesRegex(ValueError,'different card number'):
            self.store.save_card({'id':card,'number':'456','label':'Replacement'})
        saved=self.store.state()['cards'][0]
        self.assertEqual((saved['number'],saved['label']),('0000000123','Original'))

    def test_workspace_exports_are_private_and_never_overwrite_an_export(self):
        self.store.save_card({'number':'123','label':'Test','pin':'0012'})
        exports=[self.store.export_file(self.root/'Downloads') for _ in range(2)]
        self.assertNotEqual(exports[0]['path'],exports[1]['path'])
        for result in exports:
            path=Path(result['path'])
            data=json.loads(path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(data['tables']['cards'][0]['pin'],'0012')


class InformationPersistenceTests(unittest.TestCase):
    def test_poll_retains_card_count_and_new_identity_clears_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            store=Store(Path(temporary)/'access.sqlite')
            c=store.save_controller({'label':'Controller','host':'127.0.0.1','bus_address':1})
            store.update_information(c,{'hardware':12,'serial':1001,'card_count':7})
            store.update_information(c,{'hardware':12,'serial':1001,'output_bits':1})
            self.assertEqual(store.controller(c)['information']['card_count'],7)
            store.update_information(c,{'hardware':12,'serial':1002})
            self.assertNotIn('card_count',store.controller(c)['information'])
