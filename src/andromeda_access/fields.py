"""Typed controller fields, with model/version layouts recovered from the client."""
from dataclasses import replace

from andromeda_protocols import icon200
from .protocol import ProtocolError, digits, decimal

HARDWARE_MODELS = {
    1:16, 2:16, 3:16, 4:15, 5:14, 6:13, 7:17, 8:18, 9:26,
    10:27, 11:28, 12:31, 15:23, 16:24, 17:26, 18:19, 19:19,
    20:20, 21:20, 22:20, 23:20, 24:29, 25:30, 26:20, 27:20,
    28:20, 29:20, 30:21, 31:21, 32:22,
    **{n:25 for n in range(40,50)},
}
HARDWARE_NAMES = {
    1:'iCON200', 2:'iCON150', 3:'iCON150', 4:'iCON140', 5:'iCON120',
    6:'iCON110', 7:'iCON160', 8:'iCON170', 9:'Turnstile',
    10:'iCON180', 11:'iCON115', 12:'iCON50', 17:'iCON130',
    30:'Relay controller', 31:'Relay controller',
}
CARD_MODELS = frozenset((13,14,15,16,17,18,26,27,28,31))


def information(data, address):
    if len(data) not in (9,32):
        raise ProtocolError(f'Unexpected controller information length: {len(data)}')
    hw = int(decimal(data[:2]))
    result = {'address':address, 'hardware':hw, 'model':HARDWARE_MODELS.get(hw),
              'model_name':HARDWARE_NAMES.get(hw, f'Hardware {hw}'),
              'serial':int(decimal(data[2:6])), 'firmware':int(decimal(data[6:9])),
              'raw':data.hex()}
    if len(data) == 32:
        at = 9
        for key,width in [('inputs',3),('outputs',3),('readers',1),
                          ('time_schedules',2),('io_lines',2),('alarm_lines',1),
                          ('mode',1),('max_cards',5),('max_events',5)]:
            block = data[at:at+width]
            result[key] = block[0] if width == 1 else int(decimal(block))
            at += width
    else:
        result.update(readers=1 if hw==12 else 4 if result['model'] in (18,26,27) else 2,
                      mode=1, time_schedules=16, io_lines=28,
                      inputs=1 if hw==12 else 3, outputs=1 if hw==12 else 2,
                      max_cards=99999, max_events=99999, alarm_lines=0)
    if result['model'] is None:
        raise ProtocolError(f'Unknown controller hardware code {hw}')
    result['reported_time_schedules']=result.get('time_schedules',0)
    m=result['model']
    maximum=(15 if m in (13,28) and result['firmware']>=720 else
             8 if m in (11,13,14,15,16,17,28,31) else
             4 if m in (26,27) else 1)
    result['time_schedules']=min(result['reported_time_schedules'],maximum) if len(data)==32 else maximum
    result['master_card_supported']=m in (11,12,13,14,15,17,19,20,25,29,31) and result['firmware']>=602
    result['max_door_modes']=1 if m==31 else 2 if m in (13,14,15,16,17,28) else 4
    return result


def profile(info):
    return icon200.Profile(model=info['model'], firmware=info['firmware'],
                           address=info['address'], mode=info['mode'])


def record_stride(p):
    if p.firmware >= 732:
        return 19
    return {21:22, 23:24, 27:18}.get(p.model, 16)


def decode_card_row(p, row, position):
    if p.model not in CARD_MODELS:
        raise ProtocolError(f'Card record profile {p.model} requires its specialized codec')
    if len(row) != record_stride(p):
        raise ProtocolError('Card record length does not match the controller profile')
    schedules = list(row[14:18]) if p.firmware >= 732 else (
        [row[15]&15]*4 if p.model==27 else
        [row[14]&15,(row[14]>>4)&15,0,0] if p.model in (13,28) else [row[14]&15]*4)
    rights_at = 18 if p.firmware>=732 else 16 if p.model==27 else 15
    return {'number':decimal(row[:10]), 'pin':decimal(row[10:14]),
            'schedules':bytes(schedules).hex(), 'rights':row[rights_at]&15,
            'flags':row[rights_at]&0xf0, 'position':position, 'raw':row.hex()}


def card_payload(p, number, pin, schedules, rights, mask, previous=None):
    if p.model not in CARD_MODELS:
        raise ProtocolError(f'Card writes for model {p.model} require its specialized codec')
    if len(schedules)!=4 or any(n>15 for n in schedules):
        raise ValueError('Four schedule values from 0 to 15 are required')
    if not 0<=rights<=15 or not 1<=mask<=15 or rights&~mask:
        raise ValueError('Reader rights must be a subset of the reader mask')
    # Keep permission flags outside the selected readers. The mask only addresses readers.
    flags = (previous or {}).get('flags',0)
    payload = digits(number,10) + digits(pin,4)
    if p.firmware>=732:
        payload += bytes(schedules)
    elif p.model in (13,28):
        payload += bytes([schedules[0] | schedules[1]<<4])
    else:
        active = {schedules[i] for i in range(4) if mask&(1<<i)}
        if len(active)>1:
            raise ValueError('This firmware uses one shared time schedule')
        payload += bytes([next(iter(active),0)])
    if p.firmware>=700:
        payload += bytes([rights|flags, mask])
        if p.model in (27,28):
            payload += b'\0\0'
    else:
        merged = ((previous or {}).get('rights',0)&~mask)|rights|flags
        payload += bytes([merged])
    return payload


def decode_mode(p, data):
    if not data:
        raise ProtocolError('Empty controller mode response')
    value=data[0]
    return {'mode':value&7,'master_card':bool(value&16),'time_factor':bool(value&64),
            'dual_person':bool(value&8) if p.model in (26,27) else False,
            'event64':bool(value&32) if p.model in (26,27) else False,
            'raw':data.hex()}
