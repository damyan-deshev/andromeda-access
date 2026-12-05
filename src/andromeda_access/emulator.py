"""Persistent, loopback controller module for interoperability and end-to-end tests.

The wire parser and controller state machine are independent of the client codec.
Profiles describe firmware-visible behavior; tests additionally use frozen native
requests and run the original Windows application against this module.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import socketserver
import threading
import time

QUERY = b'Discovery: Who is out there?..'


def _digits(value, width):
    text=str(value).zfill(width)
    if len(text)!=width or not text.isascii() or not text.isdigit():
        raise ValueError('decimal field')
    return bytes(ord(c)-48 for c in text)


def _number(data):
    if any(n>9 for n in data):
        raise ValueError('decimal field')
    return int(''.join(str(n) for n in data) or '0')


def _crc(data):
    accumulator=0
    for octet in data:
        for bit in range(8):
            carry=(accumulator ^ (octet>>bit))&1
            accumulator>>=1
            if carry:accumulator^=0x8c
    return accumulator


def _reply(address, command, payload=b'', error=0):
    body=bytes((address,command))+payload+bytes((0xe0+error,))
    return b'\xcb'+body+_digits(_crc(body),3)+b'\xce'


def _bcd(n):
    return n//10*16+n%10


def _unbcd(n):
    return (n>>4)*10+(n&15)


@dataclass
class ControllerProfile:
    address:int=1
    hardware:int=12
    firmware:int=735
    serial:int=1001
    readers:int=1
    inputs:int=1
    outputs:int=1
    mode:int=1
    max_cards:int=1525
    max_events:int=3056
    time_schedules:int=16
    io_lines:int=28
    alarm_lines:int=0


class Controller:
    def __init__(self, config, saved=None):
        self.config=config
        self.cards={}
        self.settings={}
        self.events=[]
        self.event_sequence=0
        self.master_number=None
        self.master_presentations=0
        self.master_last=-100.0
        self.enrollment_mode='normal'
        self.enrollment_deadline=None
        self.relay_deadlines={}
        self.output_bits=0
        self.input_bits=0
        self.clock_base=datetime(2026,12,5,12,0,0)
        self.started=time.monotonic()
        self.time_offset=0
        if saved:
            for name in ('cards','settings','events','event_sequence','master_number',
                         'output_bits','input_bits'):
                if name in saved:setattr(self,name,saved[name])
            self.clock_base=datetime.fromisoformat(saved.get('clock',self.clock_base.isoformat()))

    @property
    def seconds(self):return time.monotonic()-self.started+self.time_offset

    @property
    def clock(self):return self.clock_base+timedelta(seconds=self.seconds)

    def export(self):
        return {'config':asdict(self.config),'cards':self.cards,'settings':self.settings,
                'events':self.events,'event_sequence':self.event_sequence,
                'master_number':self.master_number,'clock':self.clock.isoformat(),
                'output_bits':self.output_bits,'input_bits':self.input_bits,
                'enrollment_mode':self.enrollment_mode}

    def tick(self):
        current=self.seconds
        if self.enrollment_deadline is not None and current>=self.enrollment_deadline:
            self.enrollment_mode='normal'
            self.enrollment_deadline=None
        for relay,until in list(self.relay_deadlines.items()):
            if current>=until:
                self.output_bits&=~(1<<(relay-1));del self.relay_deadlines[relay]

    def information(self):
        p=self.config
        return (_digits(p.hardware,2)+_digits(p.serial,4)+_digits(p.firmware,3)+
                _digits(p.inputs,3)+_digits(p.outputs,3)+bytes([p.readers])+
                _digits(p.time_schedules,2)+_digits(p.io_lines,2)+bytes([p.alarm_lines,p.mode])+
                _digits(p.max_cards,5)+_digits(p.max_events,5))

    def card_row(self, number, item):
        p=self.config
        common=_digits(number,10)+_digits(item['pin'],4)
        if p.firmware>=732:
            return common+bytes(item['schedules'])+bytes([item['rights']|item.get('flags',0)])
        packed=(item['schedules'][0]|item['schedules'][1]<<4) if p.hardware in (6,11) else item['schedules'][0]
        if p.hardware==10:
            return common+b'\0'+bytes([packed,item['rights']|item.get('flags',0),0])
        return common+bytes([packed,item['rights']|item.get('flags',0)])

    def _status(self):
        p=self.config
        payload=bytes([self.input_bits&127,0,self.output_bits&127,0,0x08,0])
        if p.firmware>=732:return payload+bytes(8)
        n=6 if p.firmware>=708 else 12 if p.firmware>=600 else 10
        n+={10:4,11:1}.get(p.hardware,0)
        return (payload+bytes(n))[:n]

    def add_event(self, number, reader, granted, reason=None):
        p=self.config
        self.event_sequence+=1
        # Native-tested ordinary card events: wire3/4 for reader1,7/8 for reader2.
        wire={1:3,2:7,3:11,4:15}[reader]+(2 if reason=='schedule' else 0 if granted else 1)
        shift=2 if p.firmware>=732 else 0
        payload=bytearray(31 if shift else 30)
        payload[:6]=self._status()[:6]
        # Four header bytes distinguish repeated identical presentations.
        seq=self.event_sequence%10000
        payload[6:10 if shift else 8]=_digits(seq,4 if shift else 2)[-(4 if shift else 2):]
        payload[8+shift]=wire
        d=self.clock
        payload[9+shift:16+shift]=bytes(_bcd(x) for x in
             (d.second,d.minute,d.hour,d.isoweekday()%7+1,d.day,d.month,d.year-2000))
        payload[16+shift:26+shift]=_digits(number,10)
        payload[28 if shift else 27]=reader
        pin=self.cards.get(number,{}).get('pin','0000')
        at=29 if shift else 28
        payload[at:at+2]=bytes([_bcd(int(pin[:2])),_bcd(int(pin[2:]))])
        self.events.append({'sequence':self.event_sequence,'payload':payload.hex(),
                            'number':number,'reader':reader,'granted':granted})
        if len(self.events)>p.max_events:self.events.pop(0)

    def schedule_allows(self, item, reader):
        index=item['schedules'][reader-1]
        if not index:return True
        encoded=self.settings.get(f'f3:{index}')
        if not encoded:return False
        values=[_unbcd(n) for n in bytes.fromhex(encoded)]
        if len(values)!=128:return False
        current=self.clock;day=current.weekday()
        holiday_index=self.settings.get(f'holiday_index:{index}',0)
        dates=bytes.fromhex(self.settings.get(f'f4:{holiday_index}',''))
        if any((_unbcd(d),_unbcd(m))==(current.day,current.month) for d,m in zip(dates[::2],dates[1::2])):
            day=7
        minute=current.hour*60+current.minute
        for at in range(day*16,day*16+16,4):
            start=values[at]*60+values[at+1];end=values[at+2]*60+values[at+3]
            if start<end and start<=minute<end:return True
        return False

    def present(self, number, reader=1):
        self.tick()
        number=''.join(str(v) for v in _digits(number,10))
        if not 1<=reader<=self.config.readers:raise ValueError('Reader not present')
        master_enabled=bool(bytes.fromhex(self.settings.get('d5','01'))[0]&16)
        if master_enabled and number==self.master_number:
            self.master_presentations=(self.master_presentations+1 if self.seconds-self.master_last<8 else 1)
            self.master_last=self.seconds
            if self.master_presentations==1:
                self.enrollment_mode='add'
                self.enrollment_deadline=None
            elif self.master_presentations==2:
                self.enrollment_mode='delete'
                self.enrollment_deadline=None
            elif self.master_presentations>=4:
                self.cards={k:v for k,v in self.cards.items() if k==self.master_number}
                self.enrollment_mode='normal'
                self.master_presentations=0
            return {'mode':self.enrollment_mode,'master':True}
        if self.enrollment_mode=='add':
            if number not in self.cards and len(self.cards)>=self.config.max_cards:
                return {'mode':'add','error':'Cards memory full'}
            self.cards[number]={'pin':'0000','schedules':[0]*4,'rights':(1<<self.config.readers)-1,'flags':0}
            self.enrollment_deadline=self.seconds+4
            return {'mode':'add','added':number}
        if self.enrollment_mode=='delete':
            self.cards.pop(number,None)
            self.enrollment_mode='normal';self.enrollment_deadline=None
            return {'mode':'normal','deleted':number}
        item=self.cards.get(number)
        granted=bool(item and item['rights']&(1<<(reader-1)))
        reason=None
        if granted and not self.schedule_allows(item,reader):
            granted=False;reason='schedule'
        self.add_event(number,reader,granted,reason)
        if granted:
            relay=min(reader,self.config.outputs)
            self.output_bits|=1<<(relay-1)
            self.relay_deadlines[relay]=self.seconds+3
        return {'mode':'normal','granted':granted,'sequence':self.event_sequence}

    def execute(self, command, data):
        self.tick()
        p=self.config
        key=f'{command:02x}'
        if command==0xf0:return self.information(),0
        if command==0xf1:
            number=''.join(str(v) for v in data)
            if number not in self.cards:return b'',9
            item=self.cards[number]
            width=5 if p.firmware>=710 else 4
            position=list(self.cards).index(number)+1
            return _digits(position,width)+_digits(item['pin'],4)+bytes([item['schedules'][0],item['rights']|item.get('flags',0)]),0
        if command==0xf2:
            if data in (bytes(4),bytes(5)):return _digits(len(self.cards),5 if p.firmware>=710 else 4),0
            width=5 if p.firmware>=732 else 4
            if len(data)!=width+1:return b'',4
            start,count=_number(data[:width]),data[width]
            if start<1 or not 1<=count<=11:return b'',4
            rows=list(self.cards.items())[start-1:start-1+count]
            return b''.join(self.card_row(n,c) for n,c in rows),0 if rows else 10
        if command==0xd1:
            extra=2 if p.hardware in (10,11) else 0
            length=20+extra if p.firmware>=732 else 17+extra if p.firmware>=700 else 16
            if len(data)!=length:return b'',4
            number=''.join(str(v) for v in _digits(_number(data[:10]),10))
            pin=''.join(str(v) for v in _digits(_number(data[10:14]),4))
            old=self.cards.get(number,{'rights':0,'flags':0,'schedules':[0]*4})
            if p.firmware>=732:
                schedules=list(data[14:18]);value,mask=data[18:20]
            else:
                schedules=[data[14]&15,(data[14]>>4)&15,0,0] if p.hardware in (6,11) else [data[14]&15]*4
                value=data[15];mask=data[16] if p.firmware>=700 else 255
            rights=((old['rights']|old.get('flags',0))&~mask)|(value&mask)
            if rights&15:
                if number not in self.cards and len(self.cards)>=p.max_cards:return b'',7
                self.cards[number]={'pin':pin,'schedules':schedules,'rights':rights&15,'flags':rights&240}
            else:self.cards.pop(number,None)
            return _digits(len(self.cards),5 if p.firmware>=710 else 4),0
        if command==0xd2:
            self.cards.pop(''.join(str(v) for v in data),None)
            return _digits(len(self.cards),5 if p.firmware>=710 else 4),0
        if command==0xfa:return (bytes.fromhex(self.events[0]['payload']) if self.events else self._status()),0
        if command==0xda:
            if self.events:self.events.pop(0)
            return b'',0
        if command==0xfd:return self._status()[:3],0
        if command==0xf7:
            d=self.clock
            return bytes(_bcd(x) for x in (d.second,d.minute,d.hour,d.isoweekday()%7+1,d.day,d.month,d.year-2000)),0
        if command==0xd7:
            if len(data)!=7:return b'',4
            sec,minute,hour,weekday,day,month,year=map(_unbcd,data)
            self.clock_base=datetime(2000+year,month,day,hour,minute)+timedelta(seconds=sec-self.seconds)
            return b'',0
        if command in (0xf3,0xf4):
            if len(data)!=1:return b'',4
            n=128 if command==0xf3 else 64
            payload=data+bytes.fromhex(self.settings.get(f'{command:02x}:{data[0]}','00'*n))
            if command==0xf3:payload+=bytes([self.settings.get(f'holiday_index:{data[0]}',0)])
            return payload,0
        if command in (0xd3,0xd4):
            n=128 if command==0xd3 else 64
            if len(data) not in (n+1,n+2):return b'',4
            self.settings[f'{command+32:02x}:{data[0]}']=data[1:1+n].hex()
            if command==0xd3:self.settings[f'holiday_index:{data[0]}']=data[-1] if len(data)==130 else 0
            return b'',0
        pairs={0xf5:0xd5,0xf6:0xd6,0xf8:0xd8,0xfc:0xde,0xfb:0xdd,0xff:0xdf}
        if command in pairs:
            op=pairs[command]
            defaults={0xd5:bytes([p.mode]),0xd6:b'\1\1\0'*4 if p.firmware>=732 else b'\0\0',
                      0xd8:bytes(5 if p.firmware>=732 else 4),0xde:b'\0',0xdd:b'\7\3' if p.hardware==6 else b'\0',
                      0xdf:bytes(8 if p.firmware>=732 else 2)}
            return bytes.fromhex(self.settings.get(f'{op:02x}',defaults[op].hex())),0
        if command in pairs.values():
            if not data:return b'',4
            self.settings[key]=data.hex()
            if command==0xd5:p.mode=data[0]&7
            return b'',0
        if command==0xf9:
            return bytes.fromhex(self.settings.get('d9','00'*(p.io_lines*8))),0
        if command==0xd9:
            self.settings['d9']=data.hex();return b'',0
        if command==0xdb:
            if len(data)<2:return b'',4
            relay,enabled=data[:2]
            if not 1<=relay<=p.outputs:return b'',4
            if enabled:
                self.output_bits|=1<<(relay-1)
                duration=data[2] if len(data)>2 else 3
                if duration:self.relay_deadlines[relay]=self.seconds+duration
                else:self.relay_deadlines.pop(relay,None)
            else:
                self.output_bits&=~(1<<(relay-1));self.relay_deadlines.pop(relay,None)
            return b'',0
        if command==0xdc:
            if data==b'\3\3':self.cards.clear()
            elif data==b'\4\4':self.events.clear()
            elif data==b'\1\1':
                self.cards.clear();self.events.clear();self.settings.clear();self.master_number=None
            elif data not in (b'\5\5',bytes([61,74])):return b'',4
            return b'',0
        if command==0xd0:
            new=_number(data)
            if not 1<=new<=254 or new in (203,206):return b'',4
            p.address=new
            return data,0
        return b'',14


class Module:
    def __init__(self, profiles=None, path=None, log=None):
        self.path=Path(path) if path else None
        self.log=Path(log) if log else None
        self.lock=threading.RLock()
        self.faults={}
        self.fragment_bytes=0
        self.delay=0
        self.requests=0
        self.control_token=secrets.token_urlsafe(24)
        self.controllers={}
        if self.path and self.path.exists():
            for value in json.loads(self.path.read_text())['controllers']:
                p=ControllerProfile(**value['config'])
                self.controllers[p.address]=Controller(p,value)
        else:
            for p in profiles or [ControllerProfile()]:self.controllers[p.address]=Controller(p)

    def save(self):
        if self.path:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temporary=self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(self.state(),indent=2)+'\n')
            temporary.chmod(0o600);temporary.replace(self.path)

    def state(self):
        with self.lock:
            for c in self.controllers.values():c.tick()
            return {'controllers':[c.export() for c in self.controllers.values()],'requests':self.requests}

    def record(self, **row):
        if self.log:
            self.log.parent.mkdir(parents=True,exist_ok=True)
            with self.log.open('a') as f:f.write(json.dumps({'time':time.time(),**row})+'\n')

    def handle(self, packet, peer=''):
        with self.lock:
            if len(packet)<7 or packet[0]!=203 or packet[-1]!=206:return None
            address,command=packet[1:3]
            c=next(iter(self.controllers.values()),None) if address==255 and command==0xf0 else self.controllers.get(address)
            if c is None:
                self.record(kind='request',peer=peer,request=packet.hex(),reply=None)
                return None
            self.requests+=1
            error=0
            try:
                if packet[-4:-1]!=_digits(_crc(packet[1:-4]),3):
                    payload,error=b'',5
                else:
                    old_address=c.config.address
                    payload,error=c.execute(command,packet[3:-4])
                    if c.config.address!=old_address:
                        self.controllers[c.config.address]=self.controllers.pop(old_address)
            except (ValueError,IndexError,OverflowError):
                payload,error=b'',4
            reply_address=c.config.address if address==255 else address
            result=_reply(reply_address,command,payload,error)
            fault=self.faults.pop(f'{command:02x}',None)
            if fault=='drop':result=None
            elif fault=='crc' and result:
                result=result[:-4]+bytes([(result[-4]+1)%10])+result[-3:]
            elif isinstance(fault,int):result=_reply(address,command,b'',fault)
            if command<0xf0 or command==0xfa:self.save()
            self.record(kind='request',peer=peer,request=packet.hex(),reply=result.hex() if result else None)
            return result

    def control(self, action, values):
        with self.lock:
            c=self.controllers[int(values.get('address',1))]
            if action=='present':result=c.present(str(values['number']),int(values.get('reader',1)))
            elif action=='advance':
                seconds=float(values['seconds'])
                if seconds<0:raise ValueError('Time must move forwards')
                c.time_offset+=seconds;c.tick();result=c.export()
            elif action=='master':
                c.master_number=''.join(str(v) for v in _digits(values['number'],10))
                result={'master_number':c.master_number}
            elif action=='fault':
                self.faults[str(values['command']).lower()]=values['fault'];result={'queued':True}
            elif action=='seed':
                number=''.join(str(v) for v in _digits(values['number'],10))
                c.cards[number]={'pin':str(values.get('pin','0000')).zfill(4),
                                'schedules':values.get('schedules',[0]*4),
                                'rights':int(values.get('rights',1)),'flags':0}
                result={'seeded':number}
            else:raise ValueError('Unknown emulator action')
            self.save();return result


class TCPHandler(socketserver.BaseRequestHandler):
    def handle(self):
        buffer=bytearray()
        self.request.settimeout(1)
        while not self.server.stopping.is_set():
            try:chunk=self.request.recv(4096)
            except TimeoutError:continue
            except OSError:return
            if not chunk:return
            buffer.extend(chunk)
            if len(buffer)>65536:return
            while 206 in buffer:
                end=buffer.index(206)
                packet=bytes(buffer[:end+1]);del buffer[:end+1]
                start=packet.find(b'\xcb')
                if start<0:continue
                result=self.server.module.handle(packet[start:],peer=str(self.client_address))
                if result:
                    if self.server.module.delay:time.sleep(self.server.module.delay)
                    n=self.server.module.fragment_bytes or len(result)
                    try:
                        for at in range(0,len(result),n):self.request.sendall(result[at:at+n])
                    except OSError:return


class TCPServer(socketserver.ThreadingTCPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self,module,port=0):
        self.module=module;self.stopping=threading.Event()
        super().__init__(('127.0.0.1',port),TCPHandler)
    def server_close(self):
        self.stopping.set();super().server_close()


class HTTPHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def output(self,status,data):
        raw=json.dumps(data).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path!='/emulator/state':return self.output(404,{'error':'Unknown endpoint'})
        if self.headers.get('X-Emulator-Key')!=self.server.module.control_token:
            return self.output(401,{'error':'Emulator key required'})
        self.output(200,self.server.module.state())
    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=65536:raise ValueError('Request size')
            values=json.loads(self.rfile.read(size))
            if self.path=='/sdk/cmd.json':
                cmd=values['cmd'];address=int(cmd['id']);opcode=int(cmd['c'],16)
                body=bytes([address,opcode])+bytes.fromhex(cmd.get('d',''))
                packet=b'\xcb'+body+_digits(_crc(body),3)+b'\xce'
                result=self.server.module.handle(packet,peer='WebSDK')
                if result is None:return self.output(504,{'error':'Controller timeout'})
                return self.output(200,{'convertor':100001,'response':{'id':address,
                    'c':f'{opcode:02X}','e':result[-5]-224,'d':result[3:-5].hex().upper()}})
            if not self.path.startswith('/emulator/'):return self.output(404,{'error':'Unknown endpoint'})
            if self.headers.get('X-Emulator-Key')!=self.server.module.control_token:
                return self.output(401,{'error':'Emulator key required'})
            self.output(200,self.server.module.control(self.path.rsplit('/',1)[1],values))
        except (ValueError,KeyError,IndexError) as error:self.output(400,{'error':str(error)})


class UDPHandler(socketserver.BaseRequestHandler):
    def handle(self):
        data,sock=self.request
        if data!=QUERY:return
        server=self.server
        reply=f'Polimex emulator\r\n02-00-00-00-00-01\r\n50.1\r\n1.0\r\n100001\r\n{server.bridge_port}\r\n'.encode()
        sock.sendto(reply,self.client_address)


class Emulator:
    def __init__(self,module=None,tcp_port=0,http_port=0,discovery_port=0):
        self.module=module or Module()
        self.tcp=TCPServer(self.module,tcp_port)
        self.http=ThreadingHTTPServer(('127.0.0.1',http_port),HTTPHandler)
        self.http.daemon_threads=True;self.http.module=self.module
        self.udp=socketserver.ThreadingUDPServer(('127.0.0.1',discovery_port),UDPHandler)
        self.udp.bridge_port=self.tcp.server_address[1]
        self.threads=[]
    def __enter__(self):
        for server in (self.tcp,self.http,self.udp):
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start();self.threads.append(t)
        return self
    def __exit__(self,*args):
        self.tcp.stopping.set()
        for server in (self.tcp,self.http,self.udp):server.shutdown();server.server_close()
        for t in self.threads:t.join(timeout=2)
    @property
    def ports(self):
        return {'tcp':self.tcp.server_address[1],'http':self.http.server_address[1],
                'discovery':self.udp.server_address[1],'control_token':self.module.control_token}


def main(argv=None):
    parser=argparse.ArgumentParser(description='Local Polimex controller emulator')
    parser.add_argument('--state',type=Path)
    parser.add_argument('--log',type=Path)
    parser.add_argument('--tcp-port',type=int,default=15101)
    parser.add_argument('--http-port',type=int,default=0)
    parser.add_argument('--discovery-port',type=int,default=0)
    parser.add_argument('--launch-info',type=Path)
    parser.add_argument('--profiles',type=Path)
    args=parser.parse_args(argv)
    profiles=[ControllerProfile(**x) for x in json.loads(args.profiles.read_text())] if args.profiles else None
    module=Module(profiles,args.state,args.log)
    stop=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:stop.set())
    with Emulator(module,args.tcp_port,args.http_port,args.discovery_port) as emulator:
        if args.launch_info:
            args.launch_info.parent.mkdir(parents=True,exist_ok=True)
            args.launch_info.write_text(json.dumps({**emulator.ports,'pid':os.getpid()})+'\n')
            args.launch_info.chmod(0o600)
        print(f'Emulator TCP 127.0.0.1:{emulator.ports["tcp"]}',flush=True)
        stop.wait()


if __name__=='__main__':main()
