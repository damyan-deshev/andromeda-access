"""iCON200 field encoding for independent controller interoperability."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from calendar import monthrange
import json
from functools import lru_cache
from pathlib import Path

@dataclass(frozen=True)
class Profile:
    model: int = 0x0d
    firmware: int = 800
    address: int = 1
    mode: int = 1

ACCESS_MODELS = frozenset((13,14,15,16,17,18,26,27,28,31))

OPCODES={'GetCtrTime':0xf7,'GetVersion':0xf0,'GetControllerMode':0xf5,'GetReaderMode':0xf6,
         'GetDurresMode':0xf8,'GetAPBMode':0xfc,'GetInputMask':0xfb,'GetOutTS':0xff,
         'GetStatus':0xfd,'Pool':0xfa,'PoolConfirm':0xda,'ReadIOTable':0xf9,
         'ReadCard':0xf1,'ReadRegisteredCards':0xf2,'ReadRegisteredCardsCount':0xf2,
         'ReadTS':0xf3,'ReadHoliday':0xf4,'SetTS':0xd3,'SetHoliday':0xd4,
         'ChangeID':0xd0,'SetAPBMode':0xde,'SetControllerMode':0xd5,'SetInputMask':0xdd,
         'SetIOTable':0xd9,'SetReaderMode':0xd6,'SetDurresMode':0xd8,'SetOutTS':0xdf,
         'SystemInit':0xdc,'OpenRelay':0xdb,'CloseRelay':0xdb,'SetCtrTime':0xd7}
STATUS={0xe0:'OK',0xe1:'I2C Error(E1)',0xe2:'I2C Error(E2)',0xe3:'RS485 Error(E3)',
        0xe4:'Wrong Value/Parameter (E4)',0xe5:'CRC Error(E5)',0xe6:'Unknown (E6)',
        0xe7:'Cards memory full(E7)',0xe8:'Unknown (E8)',0xe9:'Card not found (E9)',
        0xea:'No Cards(EA)',0xeb:'Unknown (EB)',0xec:'Controller Busy / Program mode (EC)',
        0xed:'1W Error (ED)',0xee:'Error Unknown Command'}

def crc8(data:bytes)->int:
    crc=0
    for value in data:
        crc^=value
        for _ in range(8):crc=(crc>>1)^(0x8c if crc&1 else 0)
    return crc

def decimal(value:int,width:int)->bytes:
    """Fixed-width raw numeric decimal digits, 123 -> 01 02 03."""
    if not 0<=value<10**width:raise ValueError((value,width))
    return bytes(map(int,str(value).zfill(width)))

def decimal_value(data:bytes)->int:
    value=0
    for b in data:value=value*10+b
    return value


def bcd(value:int)->int:
    if not 0<=value<=99:raise ValueError(value)
    return value//10*16+value%10

def from_bcd(value:int)->int:return (value>>4)*10+(value&15)

def frame(body:bytes)->bytes:return b'\xcb'+body+decimal(crc8(body),3)+b'\xce'

def request(p:Profile,command:str,payload:bytes=b'')->bytes:
    name=command.removeprefix('cmd')
    if name=='ReadIOTable' and p.firmware>=732:payload=b'\0'+payload
    if name=='ReadRegisteredCardsCount':payload=bytes(5)
    return frame(bytes([p.address,OPCODES[name]])+payload)

def response(p:Profile,opcode:int,payload:bytes=b'',status:int=0xe0)->bytes:
    return frame(bytes([p.address,opcode])+payload+bytes([status]))

def parse_response(packet:bytes,firmware:int=800)->dict:
    if len(packet)<8 or packet[0]!=0xcb or packet[-1]!=0xce:raise ValueError('frame')
    valid=packet[-4:-1]==decimal(crc8(packet[1:-4]),3)
    if firmware>707 and not valid:raise ValueError('checksum')
    status=packet[-5]
    return {'address':packet[1],'opcode':packet[2],'payload':packet[3:-5],
            'status':status,'status_name':STATUS.get(status,'Unknown'),'crc_valid':valid}

def set_clock(p:Profile,date:datetime)->bytes:
    # Increment seconds before encoding for controller compatibility.
    values=(date.second+1,date.minute,date.hour,date.isoweekday()%7+1,date.day,date.month,date.year-2000)
    return request(p,'SetCtrTime',bytes(bcd(v) for v in values))


def decode_timestamp(data:bytes,offset:int=0)->datetime:
    s,m,h,_,day,month,year=map(from_bcd,data[offset:offset+7]);year+=2000
    month=month if 1<=month<=12 else 12
    day=day if 1<=day<=monthrange(year,month)[1] else monthrange(year,month)[1]
    return datetime(year,month,day,min(h,23),min(m,59),min(s,59))



def set_controller_mode(p:Profile,mode:int,master_card_mode:int=0,time_factor:int=0,
                        dual_person:int=0,event64:int=0,default_open_time:int=1,
                        line_flags=(0,0,0,0),dc_flags=(0,0,0,0),line_enable=(0,0,0,0))->bytes:
    if p.model==21:payload=bytes([(mode+time_factor*8)&255])+decimal(default_open_time,3)
    elif p.model==24:payload=bytes([(mode-5)&255])
    elif p.model==25:payload=bytes([(mode-8)&255])
    else:
        if p.model in (26,27) and p.firmware>=737:value=mode+64*time_factor+32*event64+8*dual_person
        elif p.model in (26,27) and p.firmware>=705:value=mode+64*time_factor
        elif p.firmware>=700:value=mode+16*master_card_mode+64*time_factor
        elif p.firmware>=602:value=mode+16*master_card_mode
        else:value=mode
        payload=bytes([value&255])
        if p.firmware>713 and p.model in (27,28):
            n=4 if p.model==27 else 1
            payload+=bytes(sum(int(a[i])*(1<<i) for i in range(n))&255 for a in (line_flags,dc_flags,line_enable))
    return request(p,'SetControllerMode',payload)

def reader_payload(p:Profile,modes=(0,0,0,0),ts_modes=(0,0,0,0),ts=(0,0,0,0))->bytes:
    if p.firmware>=732:return bytes(v&255 for i in range(4) for v in (modes[i]+1,ts_modes[i]+1,ts[i]))
    if p.model==18:return bytes([(modes[0]|modes[1]<<4)&255,(modes[2]|modes[3]<<4)&255])
    if p.model in (26,27):
        if p.model==26 and p.firmware>714:return bytes(v&255 for i in range(4) for v in (modes[i],ts_modes[i],ts[i]))
        return bytes(modes[:4])
    return bytes(modes[:2])

def set_reader(p:Profile,**kw)->bytes:return request(p,'SetReaderMode',reader_payload(p,**kw))



def set_ts(p:Profile,index:int,values)->bytes:
    flat=bytes(bcd(v) for v in values)
    if len(flat)!=128:raise ValueError('8 days x 4 intervals x 4 components')
    return request(p,'SetTS',bytes([index])+flat+b'\0')

def set_holiday(p:Profile,index:int,day_month_pairs)->bytes:
    flat=bytes(bcd(v) for pair in day_month_pairs for v in pair)
    if len(flat)!=64:raise ValueError('32 day/month pairs')
    return request(p,'SetHoliday',bytes([index])+flat)





def open_relay(p:Profile,relay:int,time:int=0,close=False)->bytes:
    if p.model==27 and p.firmware<712 and relay>10:relay+=10
    if p.model==21 and not close:payload=lift_mask(relay)
    else:payload=bytes([relay&255,0 if close else 1])+ (bytes([time&255]) if p.firmware>=704 else b'')
    return request(p,'CloseRelay' if close else 'OpenRelay',payload)


def read_cards(p:Profile,count:int)->list[bytes]:
    per_batch=8 if p.model==21 else 11
    return [request(p,'ReadRegisteredCards',decimal(start,5 if p.firmware>=732 else 4)+bytes([min(per_batch,count-start+1)])) for start in range(1,count+1,per_batch)]





@lru_cache(maxsize=1)
def _event_profiles():
    return json.loads((Path(__file__).with_name('event-wire-map.json')).read_text())['profiles']

def event_wire_code(model:int,firmware:int,raw:int)->int:
    profiles=_event_profiles()
    sample=600 if firmware<713 else 713 if firmware<736 else 736
    return next(v['wire_to_canonical'][raw] for v in profiles if v['controller_type']==model and sample in v['firmware_samples'])










