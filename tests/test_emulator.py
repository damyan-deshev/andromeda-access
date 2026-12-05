import json
from pathlib import Path
import socket
import tempfile
import unittest
from contextlib import closing
from datetime import datetime

from andromeda_access.discovery import Interface, discover, QUERY
from andromeda_access.emulator import ControllerProfile, Controller, Module, Emulator
from andromeda_access.fields import card_payload
from andromeda_access.protocol import ProtocolError, DeviceError
from andromeda_access.service import Service
from andromeda_access.store import Store
from andromeda_access.transport import TCPController, HTTPController


class EmulatorTests(unittest.TestCase):
    def test_native_framing_vectors_and_crc_rejection(self):
        module=Module()
        # Original native GetVersion request, CRC helper independently recovered.
        reply=module.handle(bytes.fromhex('cb01f0010706ce'))
        self.assertEqual(reply[1:3],bytes.fromhex('01f0'))
        self.assertEqual(reply[3:5],bytes([1,2]))
        self.assertEqual(reply[-5],0xe0)
        self.assertEqual(module.handle(bytes.fromhex('cb01f0010707ce'))[-5],0xe5)
        self.assertIsNone(module.handle(bytes.fromhex('cb02f0010007ce')))

    def test_tcp_and_http_card_layout_matrix(self):
        cases=[(12,735,1),(6,735,2),(17,735,4),(11,735,2),(10,735,4),(6,710,2)]
        for hw,fw,readers in cases:
            with self.subTest(hardware=hw,firmware=fw):
                module=Module([ControllerProfile(hardware=hw,firmware=fw,readers=readers,outputs=readers)])
                module.fragment_bytes=1
                with Emulator(module) as emulator:
                    for cls,kind in ((TCPController,'tcp'),(HTTPController,'http')):
                        with closing(cls('127.0.0.1',emulator.ports[kind],1)) as client:
                            info=client.information()
                            self.assertEqual(info['hardware'],hw)
                            for n in range(1,26):
                                payload=card_payload(client.profile,str(n),'0012',[1,2,0,0],(1<<readers)-1,(1<<readers)-1)
                                client.write_card(payload)
                            cards=client.cards()
                            self.assertEqual(len(cards),25)
                            selected=next(row for row in cards if row['number']=='0000000015')
                            self.assertEqual(selected['pin'],'0012')
                            self.assertEqual(selected['rights'],(1<<readers)-1)
                            self.assertEqual(selected['schedules'],'01020000')
                            before=client.card('15')
                            client.write_card(card_payload(client.profile,'15','0012',[1,2,0,0],0,(1<<readers)-1,before))
                            with self.assertRaises(DeviceError):client.card('15')
                            self.assertEqual(client.count(),24)

    def test_configuration_clock_relay_and_schedule_roundtrip(self):
        module=Module()
        with Emulator(module) as emulator, closing(TCPController('127.0.0.1',emulator.ports['tcp'],1)) as client:
            client.information()
            config=client.set_configuration({'master_card':True,'apb':2,'readers':[{'mode':1,'schedule_mode':0,'schedule':2}]})
            self.assertTrue(config['master_card'])
            self.assertEqual(config['apb'],2)
            self.assertEqual(config['readers'][0]['mode'],1)
            clock=datetime(2026,12,7,9,10,20)
            self.assertEqual(client.set_clock(clock),'2026-12-07T09:10:21')
            values=[0]*128
            values[:4]=[8,30,17,45]
            self.assertEqual(client.set_schedule(2,values)['values'],values)
            holidays=[25,12]+[0]*62
            self.assertEqual(client.set_schedule(1,holidays,True)['values'],holidays)
            client.open_relay(1,3)
            self.assertEqual(client.poll()['status']['output_bits'],1)
            module.control('advance',{'seconds':4})
            self.assertEqual(client.poll()['status']['output_bits'],0)

    def test_card_memory_and_busy_errors(self):
        module=Module([ControllerProfile(max_cards=1)])
        with Emulator(module) as emulator, closing(TCPController('127.0.0.1',emulator.ports['tcp'],1)) as client:
            client.write_card(card_payload(client.profile,'1','0000',[0]*4,1,1))
            with self.assertRaises(DeviceError) as error:client.write_card(card_payload(client.profile,'2','0000',[0]*4,1,1))
            self.assertEqual(error.exception.code,7)
            module.faults['f0']=12
            with self.assertRaises(DeviceError) as error:client.information()
            self.assertEqual(error.exception.code,12)
            module.faults['f0']='crc'
            with self.assertRaises(ProtocolError):client.information()

    def test_master_card_documented_transitions_and_persistence(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'controller.json'
            module=Module(path=path)
            module.control('seed',{'number':'999','rights':1})
            module.control('master',{'number':'999'})
            with Emulator(module) as emulator, closing(TCPController('127.0.0.1',emulator.ports['tcp'],1)) as client:
                client.set_configuration({'master_card':True})
                self.assertEqual(module.control('present',{'number':'999'})['mode'],'add')
                module.control('present',{'number':'123'})
                module.control('advance',{'seconds':4.1})
                self.assertEqual(module.controllers[1].enrollment_mode,'normal')
                module.control('advance',{'seconds':8.1})
                module.control('present',{'number':'999'})
                self.assertEqual(module.control('present',{'number':'999'})['mode'],'delete')
                module.control('present',{'number':'123'})
                self.assertNotIn('0000000123',module.controllers[1].cards)
                module.control('seed',{'number':'456'})
                module.control('advance',{'seconds':8.1})
                for _ in range(4):module.control('present',{'number':'999'})
                self.assertEqual(list(module.controllers[1].cards),['0000000999'])
            restored=Module(path=path)
            self.assertEqual(list(restored.controllers[1].cards),['0000000999'])
            self.assertEqual(restored.controllers[1].master_number,'0000000999')

    def test_event_ack_deduplication_and_workspace_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            store=Store(Path(temporary)/'workspace.sqlite')
            service=Service(store)
            module=Module()
            module.control('seed',{'number':'123','pin':'0012'})
            with Emulator(module) as emulator:
                controller=store.save_controller({'label':'Example','host':'127.0.0.1','port':emulator.ports['tcp'],'bus_address':1})
                module.control('present',{'number':'123'})
                module.control('present',{'number':'456'})
                self.assertEqual(service.poll(controller)['received'],2)
                self.assertEqual(service.poll(controller)['received'],0)
                rows=store.events()['events']
                self.assertEqual([x['kind'] for x in rows],['4','3'])
                self.assertEqual(rows[1]['number'],'0000000123')
                self.assertEqual(module.controllers[1].events,[])
                # Persist the same payload twice: only the first callback reaches EVENTS.
                raw='00000000080000000001030000120705122600000000000000010203011234'
                events=[{'kind':'user','generic_event_type':3,'card':'0000000123'}]
                first=store.record_events(controller,raw,events,{})
                second=store.record_events(controller,raw,events,{})
                self.assertEqual(second,0)
                backup=store.backup(Path(temporary)/'backup.sqlite')
                self.assertEqual(Store(backup['path']).state()['event_count'],store.state()['event_count'])

    def test_discovery_uses_original_query_and_advertised_port(self):
        with Emulator() as emulator:
            result=discover(duration=.2,selected=[Interface('loopback','127.0.0.1','127.0.0.1','255.0.0.0')],port=emulator.ports['discovery'])
            self.assertEqual(len(result['modules']),1)
            self.assertEqual(result['modules'][0]['port'],emulator.ports['tcp'])
            self.assertEqual(QUERY,b'Discovery: Who is out there?..')


if __name__=='__main__':unittest.main()

class CommunicationSelectionTests(unittest.TestCase):
    def test_only_selected_controller_is_polled(self):
        import time
        with tempfile.TemporaryDirectory() as temporary, Emulator(Module([ControllerProfile(address=1),ControllerProfile(address=2)])) as emulator:
            store=Store(Path(temporary)/'access.sqlite')
            first=store.save_controller({'label':'First','host':'127.0.0.1','port':emulator.ports['tcp'],'bus_address':1})
            second=store.save_controller({'label':'Second','host':'127.0.0.1','port':emulator.ports['tcp'],'bus_address':2})
            service=Service(store)
            seen=[];record=emulator.module.record
            emulator.module.record=lambda **row:seen.append(bytes.fromhex(row['request'])[1])
            try:
                service.start_communication([second])
                deadline=time.monotonic()+2
                while not seen and time.monotonic()<deadline:time.sleep(.02)
            finally:service.stop_communication()
            self.assertTrue(seen)
            self.assertEqual(set(seen),{2})

class AccessDecisionTests(unittest.TestCase):
    def test_schedule_changes_grant_to_time_schedule_denial(self):
        module=Module([ControllerProfile(hardware=6,readers=2,mode=2)])
        with Emulator(module) as emulator, closing(TCPController('127.0.0.1',emulator.ports['tcp'],1)) as client:
            client.set_clock(datetime(2026,12,7,9,0,0))
            values=[0]*128;values[:4]=[8,0,18,0]
            client.set_schedule(1,values)
            client.write_card(card_payload(client.profile,'123','0000',[1,0,0,0],1,1))
            self.assertTrue(module.control('present',{'number':'123'})['granted'])
            self.assertEqual(client.poll()['events'][0]['generic_event_type'],3)
            client.acknowledge()
            module.control('advance',{'seconds':10*3600})
            self.assertFalse(module.control('present',{'number':'123'})['granted'])
            self.assertEqual(client.poll()['events'][0]['generic_event_type'],5)

    def test_reader_three_and_four_use_native_wire_event_numbers(self):
        module=Module([ControllerProfile(hardware=17,readers=4,mode=4,outputs=4)])
        with Emulator(module) as emulator, closing(TCPController('127.0.0.1',emulator.ports['tcp'],1)) as client:
            module.control('seed',{'number':'123','rights':7})
            module.control('present',{'number':'123','reader':3})
            row=client.poll()['events'][0]
            self.assertEqual((row['generic_event_type'],row['reader'],row['door']),(3,3,3))
            client.acknowledge()
            module.control('present',{'number':'123','reader':4})
            row=client.poll()['events'][0]
            self.assertEqual((row['generic_event_type'],row['reader'],row['door']),(4,4,4))
