import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from andromeda_access.emulator import ControllerProfile, Module, Emulator
from andromeda_access.server import LocalServer
from andromeda_access.service import Service
from andromeda_access.store import Store


class Device:
    def __init__(self,module):
        self.module=module
        self.writes=0
        self.drop_write_reply=False
    @property
    def serial(self):return self.module.controllers[17].config.serial
    @serial.setter
    def serial(self,value):self.module.controllers[17].config.serial=value
    @property
    def card(self):return next(iter(self.module.controllers[17].cards.values()),None)


@contextmanager
def fake_device():
    module=Module([ControllerProfile(address=17,hardware=6,serial=400,readers=2,inputs=3,outputs=2,mode=2)])
    device=Device(module)
    original=module.handle
    def handle(packet,peer=''):
        if len(packet)>2 and packet[2]==0xd1:
            device.writes+=1
            if device.drop_write_reply:module.faults['d1']='drop'
        return original(packet,peer)
    module.handle=handle
    module.fragment_bytes=2
    with Emulator(module) as emulator:yield device,emulator.ports['tcp']


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temporary.name)/'access.sqlite')
        self.service=Service(self.store)

    def tearDown(self):self.temporary.cleanup()

    def installation(self,port):
        controller=self.store.save_controller({'label':'Any device','host':'127.0.0.1','port':port,'bus_address':17})
        door=self.store.save_door({'label':'Any door','controller_id':controller,'reader_mask':1})
        card=self.store.save_card({'label':'Example','number':'0000000007','pin':'0012','door_ids':[door]})
        return controller,door,card

    def test_plan_write_and_readback_once(self):
        with fake_device() as (device,port):
            controller,door,card=self.installation(port)
            plan=self.service.plan(controller,card)
            self.assertEqual(device.writes,0)
            result=self.service.apply(plan['id'])
            self.assertEqual(result['state'],'verified')
            self.assertEqual(device.writes,1)
            with self.assertRaises(ValueError):self.service.apply(plan['id'])
            self.assertEqual(device.writes,1)
            # Revoking the final reader deletes the card and F1 returns error9.
            self.store.save_card({'id':card,'label':'Example','number':'0000000007','door_ids':[]})
            revoke=self.service.plan(controller,card)
            self.assertEqual(self.service.apply(revoke['id'])['state'],'verified')
            self.assertIsNone(device.card)

    def test_identity_change_and_stale_plan_prevent_writes(self):
        with fake_device() as (device,port):
            controller,door,card=self.installation(port)
            plan=self.service.plan(controller,card)
            device.serial=401
            self.assertEqual(self.service.apply(plan['id'])['state'],'rejected')
            self.assertEqual(device.writes,0)
            device.serial=400
            plan=self.service.plan(controller,card)
            self.store.save_card({'id':card,'label':'Edited','number':'0000000007','door_ids':[door]})
            with self.assertRaises(ValueError):self.service.apply(plan['id'])
            self.assertEqual(device.writes,0)

    def test_lost_write_reply_is_journaled_without_retry(self):
        with fake_device() as (device,port):
            controller,door,card=self.installation(port)
            plan=self.service.plan(controller,card)
            device.drop_write_reply=True
            result=self.service.apply(plan['id'])
            self.assertEqual(result['state'],'unknown')
            self.assertEqual(device.writes,1)
            self.assertEqual(self.store.state()['operations'][0]['state'],'unknown')

    def test_api_authorization_origin_and_card_storage(self):
        with LocalServer(self.store) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{server.server_port}'
            try:
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    urllib.request.urlopen(url+'/api/state')
                self.assertEqual(failure.exception.code,401)
                headers={'Authorization':'Bearer '+server.token,'Content-Type':'application/json'}
                evil=urllib.request.Request(url+'/api/cards',data=b'{}',headers={**headers,'Origin':'https://example.org'})
                with self.assertRaises(urllib.error.HTTPError) as failure:urllib.request.urlopen(evil)
                self.assertEqual(failure.exception.code,403)
                request=urllib.request.Request(url+'/api/cards',data=json.dumps({'number':'0000000042','label':'Test','door_ids':[]}).encode(),headers=headers)
                with urllib.request.urlopen(request) as result:self.assertEqual(result.status,200)
                request=urllib.request.Request(url+'/api/state',headers=headers)
                with urllib.request.urlopen(request) as result:state=json.load(result)
                self.assertEqual(state['cards'][0]['number'],'0000000042')
                with urllib.request.urlopen(url+'/') as result:
                    self.assertIn("frame-ancestors 'none'",result.headers['Content-Security-Policy'])
            finally:server.shutdown();thread.join(timeout=2)

