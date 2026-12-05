"""Polimex iCON binary framing and card codecs."""
START, END = 0xCB, 0xCE


class ProtocolError(ValueError):
    pass


class DeviceError(ProtocolError):
    def __init__(self, code, command):
        self.code, self.command = code, command
        super().__init__(f'Controller error {code} for {command:02X}')


def crc8(data):
    value = 0
    for octet in data:
        value ^= octet
        for _ in range(8):
            value = (value >> 1) ^ (0x8C if value & 1 else 0)
    return value


def digits(value, width):
    text = str(value)
    if not text.isascii() or not text.isdigit() or len(text) > width:
        raise ValueError(f'Expected at most {width} decimal digits')
    return bytes(int(c) for c in text.zfill(width))


def decimal(data):
    if not data or any(c > 9 for c in data):
        raise ProtocolError('Invalid decimal digit data')
    return ''.join(str(c) for c in data)


def frame(controller, command, data=b''):
    if not 0 <= controller <= 255 or controller in (START, END):
        raise ValueError('Invalid controller address')
    if not 0 <= command <= 255 or command in (START, END):
        raise ValueError('Invalid command')
    if START in data or END in data:
        raise ValueError('Reserved framing byte in payload')
    body = bytes([controller, command]) + bytes(data)
    return bytes([START]) + body + digits(crc8(body), 3) + bytes([END])


def response(packet, controller, command):
    if len(packet) < 8 or packet[0] != START or packet[-1] != END:
        raise ProtocolError('Invalid response framing')
    if packet[1:3] != bytes([controller, command]):
        raise ProtocolError('Response belongs to another controller or command')
    if packet[-4:-1] != digits(crc8(packet[1:-4]), 3):
        raise ProtocolError('Invalid response CRC')
    status = packet[-5]
    if not 0xE0 <= status <= 0xEF:
        raise ProtocolError('Invalid controller status')
    return {'error': status - 0xE0, 'data': packet[3:-5], 'packet': packet}


def card_plan(address, number, pin, schedules, rights, mask):
    if len(schedules) != 4 or any(value > 15 for value in schedules):
        raise ValueError('Four time schedule nibbles required')
    if not 0 <= rights <= 15 or not 1 <= mask <= 15 or rights & ~mask:
        raise ValueError('Reader rights must be a subset of the reader mask, from 1 to 4')
    payload = digits(number, 10) + digits(pin, 4) + schedules + bytes([rights, mask])
    return {'address': address, 'command': 'D1', 'number': decimal(digits(number, 10)), 'rights': rights, 'mask': mask, 'data': payload.hex(), 'packet': frame(address, 0xD1, payload).hex()}
