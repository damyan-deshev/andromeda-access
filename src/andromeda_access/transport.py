"""Polimex TCP/WebSDK sessions using recovered model/version codecs."""
from datetime import datetime
import json
import socket
import time
import urllib.request

from andromeda_protocols import icon200
from andromeda_protocols.events import EventState, dispatch_event, status_length
from . import fields
from .protocol import START, END, DeviceError, ProtocolError, frame, response, digits, decimal

READ_COMMANDS = {0xf0,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa,0xfb,0xfc,0xfd,0xff}


class TCPController:
    def __init__(self, host, port, address, timeout=5, source_address=None):
        self.address, self.timeout = address, timeout
        self.socket = socket.create_connection((host, port), timeout=timeout, source_address=source_address)
        self.socket.settimeout(timeout)
        self.buffer = bytearray()
        self.info = None

    def close(self):
        self.socket.close()

    def command(self, command, data=b''):
        if command not in READ_COMMANDS:
            raise ValueError('Use a named controller operation')
        return self._exchange(command, data)

    def _receive(self, command):
        deadline = time.monotonic() + self.timeout
        while True:
            while END in self.buffer:
                end = self.buffer.index(END)
                candidate = bytes(self.buffer[:end + 1])
                del self.buffer[:end + 1]
                start = candidate.rfind(bytes([START]))
                if start < 0: continue
                packet = candidate[start:]
                if len(packet) < 3 or packet[2]!=command:continue
                if packet[1]!=self.address and not (self.address==255 and command==0xf0):continue
                result = response(packet, packet[1], command)
                if self.address==255 and command==0xf0:self.address=packet[1]
                if result['error']: raise DeviceError(result['error'], command)
                return result['data']
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise TimeoutError('Controller response timeout')
            self.socket.settimeout(remaining)
            chunk = self.socket.recv(4096)
            if not chunk: raise ConnectionError('Controller closed the connection')
            self.buffer.extend(chunk)
            if len(self.buffer) > 65536: raise ProtocolError('Response exceeds 64 KiB')

    def _exchange(self, command, data=b''):
        self.socket.sendall(frame(self.address, command, data))
        return self._receive(command)

    def _packet(self, packet):
        if packet is None: raise ValueError('Operation does not apply to this controller profile')
        return self._exchange(packet[2],packet[3:-4])

    def information(self):
        self.info = fields.information(self.command(0xf0),self.address)
        return dict(self.info)

    @property
    def profile(self):
        if self.info is None: self.information()
        return fields.profile(self.info)

    def count(self):
        if self.info is None: self.information()
        result = self.command(0xf2, bytes(5))
        if len(result) not in (4,5): raise ProtocolError('Invalid card count response')
        value=int(decimal(result))
        if value > self.info.get('max_cards',99999): raise ProtocolError('Card count exceeds reported capacity')
        return value

    def _card_batches(self):
        p=self.profile
        count=self.count()
        width=fields.record_stride(p)
        position=1
        for packet in icon200.read_cards(p,count):
            payload=self._packet(packet)
            wanted=packet[-5]
            if len(payload)!=width*wanted:
                raise ProtocolError(f'Card batch at {position}: expected {width*wanted} bytes, got {len(payload)}')
            yield [fields.decode_card_row(p,payload[at:at+width],position+at//width)
                   for at in range(0,len(payload),width)]
            position+=wanted

    def cards(self):
        return [row for batch in self._card_batches() for row in batch]

    def card(self, number):
        number=decimal(digits(number,10))
        # F2 retains all four per-reader schedules. F1 only reports a subset.
        for batch in self._card_batches():
            for item in batch:
                if item['number']==number: return item
        raise DeviceError(9,0xf1)

    def write_card(self, payload):
        p=self.profile
        expected=(20 if p.firmware>=732 else 17 if p.firmware>=700 else 16)
        if p.model in (27,28): expected+=2
        if len(payload)!=expected or any(value>9 for value in payload[:14]):
            raise ValueError('Invalid card payload for this firmware')
        return self._exchange(0xd1,payload)

    def configuration(self):
        p=self.profile
        mode=fields.decode_mode(p,self.command(0xf5))
        self.info['mode']=mode['mode']
        reader=self.command(0xf6)
        if len(reader)==12:
            readers=[{'mode':reader[i]-1,'schedule_mode':reader[i+1]-1,'schedule':reader[i+2]} for i in range(0,12,3)]
        else:
            readers=[{'mode':v,'schedule_mode':0,'schedule':0} for v in reader]
        clock=self.command(0xf7)
        return {**mode,'readers':readers,'apb':self.command(0xfc)[0],
                'reader_count':self.info['readers'],
                'master_card_supported':self.info['master_card_supported'],
                'max_door_modes':self.info['max_door_modes'],
                'clock':icon200.decode_timestamp(clock).isoformat(),
                'input_mask':self.command(0xfb).hex(),
                'output_schedules':self.command(0xff).hex(),
                'duress':self.command(0xf8).hex()}

    def set_configuration(self, values):
        existing=self.configuration()
        p=self.profile
        if any(key in values for key in ('mode','master_card','time_factor','dual_person','event64')):
            mode=int(values.get('mode',existing['mode']))
            if not 1<=mode<=self.info['max_door_modes']:raise ValueError('Door mode is unavailable on this controller')
            if values.get('master_card') and not self.info['master_card_supported']:
                raise ValueError('Master card mode is unavailable on this controller')
            kwargs={key:int(bool(values.get(key,existing[key]))) for key in ('time_factor','dual_person','event64')}
            kwargs['master_card_mode']=int(bool(values.get('master_card',existing['master_card'])))
            if len(bytes.fromhex(existing['raw']))>=4:
                raw=bytes.fromhex(existing['raw'])
                for key,value in zip(('line_flags','dc_flags','line_enable'),raw[1:4]):
                    kwargs[key]=tuple((value>>i)&1 for i in range(4))
            self._packet(icon200.set_controller_mode(p,mode,**kwargs))
        if 'apb' in values:
            value=int(values['apb'])
            if not 0<=value<=3: raise ValueError('APB mode must be from 0 to 3')
            self._exchange(0xde,bytes([value]))
        if 'readers' in values:
            rows=values['readers']
            if not 1<=len(rows)<=4: raise ValueError('Supply up to four reader settings')
            merged=[dict(row) for row in existing['readers']]
            while len(merged)<4: merged.append({'mode':0,'schedule_mode':0,'schedule':0})
            for i,row in enumerate(rows):
                if not 0<=int(row['mode'])<=3 or not -1<=int(row.get('schedule_mode',0))<=3 or not 0<=int(row.get('schedule',0))<=16:
                    raise ValueError('Invalid reader setting')
                merged[i].update(row)
            self._packet(icon200.set_reader(p,modes=tuple(int(x['mode']) for x in merged),
                 ts_modes=tuple(int(x['schedule_mode']) for x in merged),
                 ts=tuple(int(x['schedule']) for x in merged)))
        result=self.configuration()
        for key in ('mode','master_card','time_factor','apb','dual_person','event64'):
            if key in values and result[key]!=values[key]: raise ProtocolError(f'Controller did not retain {key}')
        return result

    def set_clock(self, date=None):
        self._packet(icon200.set_clock(self.profile,date or datetime.now()))
        return icon200.decode_timestamp(self.command(0xf7)).isoformat()

    def open_relay(self, relay, duration=3, close=False):
        p=self.profile
        relay,duration=int(relay),int(duration)
        if not 1<=relay<=self.info['outputs'] or not 0<=duration<=255: raise ValueError('Invalid relay or duration')
        self._packet(icon200.open_relay(p,relay,duration,close=close))
        return {'relay':relay,'open':not close,'seconds':0 if close else duration}

    def read_schedule(self, index, holiday=False):
        p=self.profile
        index=int(index)
        limit=8 if holiday else self.info.get('time_schedules',16)
        if not 1<=index<=limit: raise ValueError('Invalid schedule index')
        data=self.command(0xf4 if holiday else 0xf3,bytes([index]))
        expected=65 if holiday else 130
        if len(data)!=expected or data[0]!=index: raise ProtocolError('Schedule response length or index mismatch')
        return {'index':index,'holiday':holiday,'values':[icon200.from_bcd(n) for n in data[1:65 if holiday else 129]],
                'holiday_index':0 if holiday else data[129]}

    def set_schedule(self, index, values, holiday=False):
        p=self.profile
        index=int(index)
        limit=8 if holiday else self.info.get('time_schedules',16)
        if not 1<=index<=limit: raise ValueError('Invalid schedule index')
        values=[int(v) for v in values]
        if holiday:
            if len(values)!=64: raise ValueError('Supply 32 day/month pairs')
            for day,month in zip(values[::2],values[1::2]):
                if not 0<=day<=31 or not 0<=month<=12: raise ValueError('Invalid holiday date')
            packet=icon200.set_holiday(p,index,list(zip(values[::2],values[1::2])))
        else:
            if len(values)!=128: raise ValueError('Supply 8 days with 4 time intervals per day')
            for i,value in enumerate(values):
                if not 0<=value<=(23 if i%2==0 else 59): raise ValueError('Invalid schedule time')
            packet=icon200.set_ts(p,index,values)
        self._packet(packet)
        result=self.read_schedule(index,holiday)
        if result['values']!=values: raise ProtocolError('Schedule readback mismatch')
        return result

    def poll(self, event_state=None):
        p=self.profile
        data=self.command(0xfa)
        if len(data)==status_length(p):
            return {'events':[],'acknowledge':False,'raw':data.hex(),
                    'status':{'input_bits':data[0],'output_bits':data[2]}}
        if len(data)<30: raise ProtocolError('Short event payload')
        result=dispatch_event(data,p,event_state or EventState(download_events=True),hardware=self.info['hardware'])
        return {'events':result['events'],'acknowledge':bool(result['queued_frames']),
                'raw':data.hex(),'state':result['state']}

    def acknowledge(self):
        self.socket.sendall(icon200.request(self.profile,'PoolConfirm'))


class HTTPController(TCPController):
    def __init__(self, host, port, address, timeout=5):
        self.host,self.port,self.address,self.timeout=host,port,address,timeout
        self.info=None

    def close(self): pass

    def _exchange(self, command, data=b''):
        body=json.dumps({'cmd':{'id':self.address,'c':f'{command:02X}','d':data.hex().upper()}},separators=(',',':')).encode()
        request=urllib.request.Request(f'http://{self.host}:{self.port}/sdk/cmd.json',data=body,headers={'Content-Type':'application/json'})
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(request,timeout=self.timeout) as result: payload=result.read(65537)
        if len(payload)>65536: raise ProtocolError('Controller response exceeds 64 KiB')
        result=json.loads(payload).get('response',{})
        if result.get('id')!=self.address or str(result.get('c','')).upper()!=f'{command:02X}':
            raise ProtocolError('Response belongs to another controller or command')
        if result.get('e')!=0: raise DeviceError(int(result.get('e',21)),command)
        return bytes.fromhex(result.get('d',''))

    def acknowledge(self): self._exchange(0xda)
