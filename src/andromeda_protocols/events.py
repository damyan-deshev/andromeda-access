"""Decode controller event records into the local access data model."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass, field, asdict
from datetime import datetime
from .icon200 import Profile, ACCESS_MODELS, event_wire_code, decode_timestamp, decimal_value, request

OUTPUT_LABELS={0:'Unused',1:'Supply voltage',2:'Exit request',3:'Door output',4:'Door sensor',5:'Alarm output',6:'Auxiliary output',7:'Auxiliary input',8:'Emergency signal',9:'Alarm input',10:'Alarm partition',11:'Sounder',12:'Fire input',13:'Temperature sensor',14:'Humidity sensor',15:'Programmable output',16:'Carbon monoxide',17:'Gas sensor'}
ACTION_LABELS={0:'Unspecified',1:'Off',2:'On',3:'Short circuit',4:'Open circuit',5:'Restored',6:'Prepared',7:'Alert',8:'Disarmed',9:'Armed'}

@dataclass
class EventState:
    flags: list[int] = field(default_factory=lambda:[0]*128)
    line_states: list[int] = field(default_factory=lambda:[0]*8)
    last_card: str = ''
    input_functions: list[int] = field(default_factory=lambda:[0]*32)
    output_functions: list[int] = field(default_factory=lambda:[0]*32)
    input_count: int = 32
    output_count: int = 32
    sensor_ids: dict[str,int] = field(default_factory=dict)
    temperature_min: int = 0
    temperature_max: int = 0
    co_limit: int = 0
    lpg_limit: int = 0
    calibration_lpg: int = 0
    calibration_co: int = 0
    download_events: bool = False
    undefined_emergency_input: int = 0
    output_function_labels: dict[int,str] = field(default_factory=lambda:dict(OUTPUT_LABELS))
    action_labels: dict[int,str] = field(default_factory=lambda:dict(ACTION_LABELS))

    def __post_init__(self):
        # JSON object keys become strings when prior state is persisted.
        self.output_function_labels={int(k):v for k,v in self.output_function_labels.items()}
        self.action_labels={int(k):v for k,v in self.action_labels.items()}

def status_length(p:Profile)->int:
    n=10 if p.firmware<600 else 12 if p.firmware<708 else 6
    if p.model==25:n=13
    n+={27:4,28:1,30:6,29:-1}.get(p.model,0)
    return 14 if p.firmware>=732 else n

def reader_door(p:Profile,reader:int,fallback:int=0)->int:
    """Map reader lanes to doors; return the fallback for an unknown lane."""
    if reader==0:return 0
    r=reader&7
    if p.model in (13,14,15,16,17,28) and 1<=r<=2:
        if p.mode==1:return 1
        if p.mode==2:return r
    elif p.model in (18,26,27) and 1<=r<=4:
        if p.mode==1:return 1
        if p.mode==2:return 1 if r<3 else 2
        if p.mode==3:return 1 if r<3 else r-1
        if p.mode==4:return r
    elif p.model in (21,31):return 1
    return fallback

def event_reader_door(p:Profile,r:int)->int:
    """Normalize the reader field carried by controller event records."""
    r&=255
    if p.model in (13,28):return 1 if r==2 and p.mode==1 else r
    if p.model in (18,26,27):
        return {1:1,2:1+(p.mode==4),3:2+(p.mode==4),4:p.mode}.get(r,r)
    if p.model==21:return r
    return 2-(p.mode==1)

def door_reader(p:Profile,d:int)->int:
    if p.model in (13,14,15,16,17,28) and 1<=d<=2:return 1 if p.mode==1 else d
    if p.model in (18,26,27) and 1<=d<=4:
        if p.mode==1:return 1
        if p.mode==2:return 1 if d==1 else 3
        if p.mode==3:return {1:1,2:3,3:4}.get(d,d)
    if p.model==21 and 0<d<512:
        if p.mode in (1,3):return 1
        if p.mode==2:return 1 if d<17 else 2
    if p.model==31:return 1
    return d

def reader_input(p:Profile,r:int)->int:
    if r==0:return 0
    if p.model in (15,16,17,28):return 3 if r==2 else r
    if p.model in (26,27):return ((door_reader(p,r)-1)*2+1)&255
    return r&255

def _function(values,index,count):return values[index] if 0<=index<count and index<len(values) else 0

def input_door(p:Profile,s:EventState,i:int,fallback=0)->int:
    i&=255; f=_function(s.input_functions,i,s.input_count)
    if f in (2,4):return sum(v==f for v in s.input_functions[:i+1])
    if f in (9,10):
        if p.model==28:return 1
        if p.model==27:return reader_door(p,i-9 if f==9 else int((i-14)/2)+1,fallback)
    return 0

def output_door(p:Profile,s:EventState,i:int)->int:
    i&=255; f=_function(s.output_functions,i,s.output_count)
    d=sum(v==f for v in s.output_functions[:i+1]) if f&127 in (3,5,9) else 0
    if p.model==27 and p.mode in (2,3) and i in (12,13,14):d={12:1,13:2,14:2 if p.mode==2 else 3}[i]
    return d&255

def _signed32(value):return value if value<0x80000000 else value-0x100000000

def dispatch_event(data:bytes,p:Profile,state:EventState|None=None,*,hardware:int=0,
                   now:datetime|None=None,canonical:int|None=None)->dict:
    """Decode an FA event payload and return all notifications plus new state.

    ``state`` is not modified. ``state_changes`` includes only changed fields.
    ``canonical`` accepts an already-translated enum for offline investigations.
    Status-only FA payloads use the separate poll-status field model.
    """
    if p.model not in ACCESS_MODELS:
        raise ValueError('Event decoding is unavailable for this controller model')
    s=deepcopy(state or EventState()); before=asdict(s); events=[]
    shift=2 if p.firmware>=732 else 0
    def adjust(at):return at+(2 if at<27 else 1) if shift else at
    def ts(at=None):return decode_timestamp(data,9+shift if at is None else at).isoformat(timespec='milliseconds')
    def card(at=None):return ''.join(str(v) for v in data[adjust(16) if at is None else at:(adjust(16) if at is None else at)+10])
    def pin(at=None):return ''.join(str(v>>4)+str(v&15) for v in data[adjust(28) if at is None else at:(adjust(28) if at is None else at)+2])
    def user(evt,door,reader=0,c='',code='',at=None,time=None):events.append(dict(kind='user',door=door,generic_event_type=evt,timestamp=time or ts(at),pin=code,card=c,reader=reader))
    def inp(evt,index,value=2,door=0,at=None):events.append(dict(kind='input',input=index&255,value=_signed32(value&0xffffffff),generic_event_type=evt,timestamp=ts(at),door=door&255))
    def error(category,code):events.append(dict(kind='error',category=category,code=code))
    if len(data)==status_length(p):raise ValueError('status-only poll payload')
    raw=data[0 if p.model==25 else 8+shift]
    e=canonical if canonical is not None else (6 if raw==1 else 5 if 2<=raw<=10 else 0) if p.model==25 else event_wire_code(p.model,p.firmware,raw)&127
    fallback=0
    r=data[adjust(27)] if len(data)>adjust(27) else 0
    if e in (1,2,3,4,32,33,38):
        reader={1:1,2:1,3:2,4:2,32:3,33:4,38:4}[e]
        label=f'Duress signal on reader {reader}'
        user(10,1 if e in (1,2) else event_reader_door(p,reader),reader,label)
    elif e in (5,6,7,8,9,10,11,12,46,47,48,49,50,51,52,53):
        reader=1 if e<9 else 2 if e<46 else 3 if e<50 else 4
        evt={5:3,6:4,7:5,8:6,9:3,10:4,11:5,12:7,46:3,47:4,48:5,49:6,50:3,51:4,52:5,53:6}[e]
        old=p.firmware<600 and e<46
        rr=data[27] if old else r
        if e in (5,9) and not old:
            rr&=7
            if hardware==9:evt=3 if r&64 else 1
        if e in (46,47,48,49,50,51,52,53):door=event_reader_door(p,reader)
        elif e==5:door=1
        elif e==9:door=event_reader_door(p,2)
        elif e in (6,7):door=reader_door(p,1,fallback) if old else 1
        elif e==8:door=1 if old else reader_door(p,1,fallback)
        else:door=reader_door(p,2,fallback)
        user(evt,door,rr,card(16) if old else card(),'' if old else pin(28+shift if e in (8,12) else None),at=9 if old else None)
        if e in (5,9,46,50):s.last_card=card()
    elif e in (13,14):
        user(14,1 if e==13 and p.firmware<711 else reader_door(p,r,fallback) if e==13 else 2,0,s.last_card)
        if e==13 and p.firmware>=711:s.flags[(r+3)&127]=2
    elif e in (15,16,36,37):
        d=reader_door(p,r,fallback); inp(17,reader_input(p,d),door=d)
    elif e==17:
        d=reader_door(p,r,fallback)
        if p.firmware<711:inp(16,2,door=input_door(p,s,2),at=9)
        else:inp(16,reader_input(p,d)+1,door=d);s.flags[(r-1)&127]=2
    elif e==18:inp(16,4,door=input_door(p,s,4))
    elif e==19:inp(21,3 if p.model in (13,14) else 9 if p.model in (26,27) else 5 if p.model in (15,16,17,18,28) else 0)
    elif 21<=e<=25:inp(e+17,data[29+shift])
    elif e==26:
        kind,value=data[28+shift],data[29+shift]
        if kind in (1,2,3):error(1,33+(value!=1) if kind==1 else 35+(value!=1) if kind==2 else 37)
    elif e in (27,28):inp(20,e-24,door=input_door(p,s,e-24))
    elif e==30:user(23,1,c='Power On',code='0000' if p.firmware>=600 else '')
    elif e==31:
        relay=data[adjust(26)]&15 if p.firmware>=732 else data[adjust(26)]
        action=data[adjust(26)]>>4 if p.firmware>=732 else r
        events.append(dict(kind='output',output=relay,action=action,
                           generic_event_type=24 if action==1 else 54,
                           timestamp=ts(),door=output_door(p,s,relay)))
    elif e==45:error(1,45)
    elif e==67:user(49 if p.firmware<713 or r&16 else 53,event_reader_door(p,r),r,card())
    else:events.append(dict(kind='unmapped',wire_event=raw,payload=data.hex(),timestamp=ts()))
    n=status_length(p)
    if p.model==21:n=20-6*(p.firmware>707)-6*(p.firmware>734)
    elif p.model==23:n=22-6*(p.firmware>707)
    elif p.model==25:n=3
    confirm=(6*(p.firmware>707)+n+18-4*(p.model==27)+(p.model==29)-4*(p.model==30)-(p.model==28)==len(data)
             or p.firmware>=732 and len(data)==31 or 20<p.model<128 and p.firmware>=736 and len(data)==39) and s.download_events
    changes={k:v for k,v in asdict(s).items() if v!=before[k]}
    return dict(wire_event=raw,canonical_event=e,events=events,state=s,state_changes=changes,
                next_command_gap_ms=0 if confirm else 333 if p.model in (24,25) else 1000,
                command_complete=True,queued_frames=[request(p,'PoolConfirm').hex()] if confirm else [])

