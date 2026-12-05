"""Controller operations, staged card changes, and read-after-write verification."""
import json
import hashlib
import threading
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from andromeda_protocols.events import EventState

from .discovery import discover
from . import fields
from .protocol import DeviceError, ProtocolError, frame
from .store import now
from .transport import HTTPController, TCPController


class Service:
    def __init__(self, store):
        self.store = store
        self._locks = {}
        self._guard = threading.Lock()
        self._discovery_lock = threading.Lock()
        self._stop = threading.Event()
        self._worker = None
        self.communication_errors = {}
        self._selected = set()

    @contextmanager
    def connection(self, profile):
        key = (profile['host'], profile['port'])
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            transport = HTTPController if profile['transport'] == 'http' else TCPController
            with closing(transport(profile['host'], profile['port'], profile['bus_address'])) as controller:
                yield controller

    @staticmethod
    def identity(information):
        if 'hardware' not in information or 'serial' not in information:
            raise ProtocolError('Unexpected controller identification format')
        return {key:information[key] for key in ('hardware','serial','firmware','readers','mode')}

    def discover(self, duration=2):
        with self._discovery_lock:
            result = discover(duration)
            result['address_changes'] = self.store.refresh_discovered_addresses(result['modules'])
            return result

    def probe(self, controller_id):
        profile = self.store.controller(controller_id)
        with self.connection(profile) as controller:
            information = controller.information()
            self.identity(information)
            information['card_count'] = controller.count()
        self.store.update_information(controller_id, information)
        self.store.infer_doors(controller_id,information)
        return information

    def snapshot(self, controller_id):
        profile = self.store.controller(controller_id)
        with self.connection(profile) as controller:
            information = controller.information()
            self.identity(information)
            cards = controller.cards()
            information['card_count']=len(cards)
        self.store.save_snapshot(controller_id, information, cards)
        return {'information':information,'cards':cards}

    @staticmethod
    def read_card(controller, number):
        try:
            return controller.card(number)
        except DeviceError as error:
            if error.code == 9:
                return None
            raise

    def plan(self, controller_id, card_id):
        profile = self.store.controller(controller_id)
        with self.store.connect() as connection:
            unmapped=connection.execute('SELECT 1 FROM doors WHERE controller_id=? AND reader_mask IS NULL',[controller_id]).fetchone()
        if unmapped:self.probe(controller_id)
        with self.store.connect() as connection:
            card = connection.execute('SELECT * FROM cards WHERE id=?', [card_id]).fetchone()
            if not card:
                raise ValueError('Card not found')
            doors = connection.execute('SELECT id,label,reader_mask FROM doors WHERE controller_id=?', [controller_id]).fetchall()
            if not doors:
                raise ValueError('Add a door and select its readers first')
            granted = {row[0] for row in connection.execute('SELECT door_id FROM access WHERE card_id=?', [card_id])}
            rights, mask = 0, 0
            for door in doors:
                if door['reader_mask'] is None:
                    raise ValueError(f'Select the readers for {door["label"]}')
                mask |= door['reader_mask']
                if card['active'] and door['id'] in granted:
                    rights |= door['reader_mask']
        with self.connection(profile) as controller:
            information = controller.information()
            identity = self.identity(information)
            if mask >= (1 << information['readers']):
                raise ValueError('Door mapping references a reader missing from this controller')
            before = self.read_card(controller, card['number'])
        p = fields.profile(information)
        schedules = list(bytes.fromhex(before['schedules'])) if before else [0]*4
        desired = [int(n,16) for n in card['schedules']]
        if any(desired[i]>information['time_schedules'] for i in range(4) if mask&(1<<i)):
            raise ValueError('Selected time schedule is unavailable on this controller')
        for i in range(4):
            if mask & (1<<i):
                schedules[i] = desired[i]
        payload = fields.card_payload(p,card['number'],card['pin'],schedules,rights,mask,before)
        packet = {'address':p.address,'command':'D1','number':card['number'],
                  'rights':rights,'mask':mask,'data':payload.hex(),
                  'packet':frame(p.address,0xd1,payload).hex()}
        request = {'identity':identity,'number':card['number'],'before':before,'packet':packet,
                   'expected_pin':card['pin'],'expected_schedules':bytes(schedules).hex(),
                   'expected_rights': ((before['rights'] if before else 0) & ~mask) | rights}
        identifier = str(uuid.uuid4())
        with self.store.connect() as connection:
            connection.execute('INSERT INTO operations(id,controller_id,card_id,created_at,state,request) VALUES(?,?,?,?,?,?)',
                               [identifier,controller_id,card_id,now(),'planned',json.dumps(request)])
        return {'id':identifier,'number':card['number'],'controller':profile['label'],'state':'planned',
                'reader_mask':mask,'reader_rights':rights,'previous_rights':before['rights'] if before else None}

    def apply(self, operation_id):
        with self.store.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT * FROM operations WHERE id=?', [operation_id]).fetchone()
            if not row or row['state'] != 'planned':
                raise ValueError('Select a new planned change')
            connection.execute('UPDATE operations SET state=? WHERE id=?', ['checking',operation_id])
        request = json.loads(row['request'])
        profile = self.store.controller(row['controller_id'])
        sent = False
        try:
            with self.connection(profile) as controller:
                information = controller.information()
                if self.identity(information) != request['identity']:
                    raise ValueError('Controller identity or reader configuration changed; prepare a new change')
                before = self.read_card(controller,request['number'])
                # Memory positions may change after another card is removed.
                clean = lambda item: {k:v for k,v in item.items() if k not in ('position','raw')} if item else None
                if clean(before) != clean(request['before']):
                    raise ValueError('Card state changed; prepare a new change')
                if before is not None or request['expected_rights']:
                    with self.store.connect() as connection:
                        connection.execute('UPDATE operations SET state=? WHERE id=?', ['sending',operation_id])
                    sent = True
                    controller.write_card(bytes.fromhex(request['packet']['data']))
                after = self.read_card(controller,request['number'])
                expected = request['expected_rights']
                if (after is None and expected) or (after is not None and after['rights'] != expected):
                    raise ProtocolError('Card rights do not match the requested change')
                after_schedules=bytes.fromhex(after['schedules'])[:information['readers']] if after else b''
                expected_schedules=bytes.fromhex(request['expected_schedules'])[:information['readers']]
                if after is not None and (after['pin'],after_schedules) != (request['expected_pin'],expected_schedules):
                    raise ProtocolError('Card PIN or schedules changed unexpectedly')
                information['card_count']=controller.count()
                self.store.update_information(row['controller_id'],information)
            result = {'state':'verified','number':request['number'],'rights':expected}
        except (OSError,ValueError) as error:
            result = {'state':'unknown' if sent else 'rejected','error':str(error)}
        with self.store.connect() as connection:
            connection.execute('UPDATE operations SET state=?,result=? WHERE id=?', [result['state'],json.dumps(result),operation_id])
        return result

    def configuration(self, controller_id, values=None):
        profile=self.store.controller(controller_id)
        with self.connection(profile) as controller:
            controller.information()
            result=controller.set_configuration(values) if values is not None else controller.configuration()
            information=controller.information()
        self.store.update_information(controller_id,information)
        self.store.infer_doors(controller_id,information)
        if values is not None:self.store.audit('configuration',controller_id,result)
        return result

    def schedule(self, controller_id, index, values=None, holiday=False):
        with self.connection(self.store.controller(controller_id)) as controller:
            controller.information()
            result=controller.read_schedule(index,holiday) if values is None else controller.set_schedule(index,values,holiday)
        if values is not None:self.store.audit('schedule',controller_id,{'index':index,'holiday':holiday})
        return result

    def set_clock(self, controller_id):
        with self.connection(self.store.controller(controller_id)) as controller:
            result=controller.set_clock()
        self.store.audit('clock',controller_id,{'clock':result})
        return {'clock':result}

    def relay(self, controller_id, relay=1, seconds=3, close=False):
        with self.connection(self.store.controller(controller_id)) as controller:
            result=controller.open_relay(relay,seconds,close)
        self.store.audit('relay',controller_id,result)
        return result

    def poll(self, controller_id, limit=100):
        limit=int(limit)
        if not 1<=limit<=1000:raise ValueError('Event limit must be from 1 to 1000')
        profile=self.store.controller(controller_id)
        state=self.store.poll_state(controller_id)
        state['download_events']=True
        added=0
        status={}
        with self.connection(profile) as controller:
            controller.information()
            for _ in range(limit):
                result=controller.poll(EventState(**state))
                if not result['events']:
                    status=result.get('status',{})
                    break
                state=asdict(result.get('state',EventState(**state)))
                added+=self.store.record_events(controller_id,result['raw'],result['events'],state)
                if result['acknowledge']:
                    controller.acknowledge()
                else:
                    break
            information=controller.info
            information.update(status)
            self.store.update_information(controller_id,information)
        return {'received':added,'status':status}

    def start_communication(self, controller_ids=None):
        selected=set(controller_ids or [])
        if not selected<={c['id'] for c in self.store.state()['controllers']}:
            raise ValueError('Unknown controller')
        self._selected=selected
        if self._worker and self._worker.is_alive():return {'running':True}
        self._stop.clear()
        def worker():
            while not self._stop.is_set():
                for profile in self.store.state()['controllers']:
                    if self._stop.is_set():break
                    if self._selected and profile['id'] not in self._selected:continue
                    try:
                        self.poll(profile['id'],limit=50)
                        self.communication_errors.pop(profile['id'],None)
                    except (ValueError,OSError) as error:
                        self.communication_errors[profile['id']]=str(error)
                self._stop.wait(1)
        self._worker=threading.Thread(target=worker,daemon=True,name='controller-communication')
        self._worker.start()
        return {'running':True}

    def stop_communication(self):
        self._stop.set()
        if self._worker:self._worker.join(timeout=6)
        return {'running':bool(self._worker and self._worker.is_alive())}

    def communication_state(self):
        return {'running':bool(self._worker and self._worker.is_alive()),
                'controller_ids':sorted(self._selected),
                'errors':dict(self.communication_errors)}
