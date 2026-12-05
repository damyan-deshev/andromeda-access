"""Polimex UDP discovery, with independent sockets for every IPv4 interface."""
import ipaddress
import re
import selectors
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass

import psutil

QUERY = b'Discovery: Who is out there?..'


@dataclass(frozen=True)
class Interface:
    name: str
    address: str
    broadcast: str
    netmask: str


def interfaces():
    state = psutil.net_if_stats()
    output = []
    for name, addresses in psutil.net_if_addrs().items():
        if name not in state or not state[name].isup:
            continue
        for item in addresses:
            if item.family != socket.AF_INET or not item.netmask:
                continue
            address = ipaddress.IPv4Address(item.address)
            network = ipaddress.IPv4Network(f'{item.address}/{item.netmask}', strict=False)
            if address.is_loopback or address.is_link_local or network.prefixlen >= 31:
                continue
            output.append(Interface(name, item.address, str(network.broadcast_address), item.netmask))
    return output


def parse_beacon(data, source_ip, interface=''):
    if len(data) > 4096:
        raise ValueError('Discovery response exceeds 4096 bytes')
    rows = [line.strip() for line in data.decode('utf-8', errors='strict').splitlines()]
    while rows and not rows[-1]:
        rows.pop()
    if len(rows) < 5 or len(rows) > 32:
        raise ValueError('Incomplete discovery response')
    name, mac, hardware, firmware, serial = rows[:5]
    mac = mac.replace('-', ':').upper()
    if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', mac):
        raise ValueError('Discovery response has an invalid MAC address')
    if not serial or len(serial) > 80 or any(ord(char) < 32 for char in serial):
        raise ValueError('Discovery response has an invalid serial number')
    address = str(ipaddress.IPv4Address(source_ip))
    bridge_port = int(rows[5]) if len(rows)>5 and rows[5].isdigit() else 5000
    if not 1<=bridge_port<=65535:raise ValueError('Invalid bridge port')
    return {'identity': f'polimex:{mac}:{serial}', 'name': name[:200], 'mac': mac, 'serial': serial,
            'hardware': hardware[:80], 'firmware': firmware[:80], 'host': address, 'port': bridge_port,
            'interface': interface}


def identify_module(host, port=5000, interface=None, timeout=.5):
    from .transport import TCPController
    with closing(TCPController(host,port,255,timeout,
            (interface.address,0) if interface else None)) as controller:
        info=controller.information()
    return {'identity':f'polimex-controller:{info["hardware"]}:{info["serial"]}',
            'name':info['model_name'],'mac':'','serial':str(info['serial']),
            'hardware':str(info['hardware']),'firmware':str(info['firmware']),
            'host':host,'port':port,'bus_address':info['address'],'information':info,
            'interface':interface.name if interface else ''}


def discover(duration=2.0, selected=None, port=30303, probe_gateways=True):
    if not 0.1 <= duration <= 15:
        raise ValueError('Discovery duration must be from 0.1 to 15 seconds')
    available = selected if selected is not None else interfaces()
    found, errors = {}, []
    candidates={}
    sockets = []
    with selectors.DefaultSelector() as selector:
        try:
            for interface in available:
                connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    connection.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    connection.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    connection.bind((interface.address, 0))
                    connection.setblocking(False)
                    selector.register(connection, selectors.EVENT_READ, interface)
                    sockets.append(connection)
                    connection.sendto(QUERY, (interface.broadcast, port))
                except OSError as error:
                    errors.append({'interface': interface.name, 'error': str(error)})
                    if connection in sockets:
                        selector.unregister(connection)
                        sockets.remove(connection)
                    connection.close()
            deadline = time.monotonic() + duration
            while sockets and time.monotonic() < deadline:
                for event, _ in selector.select(max(0, deadline - time.monotonic())):
                    try:
                        data, peer = event.fileobj.recvfrom(4097)
                        if data.strip()==b'Discovery:':
                            candidates[peer[0]]=event.data
                            continue
                        module = parse_beacon(data, peer[0], event.data.name)
                        # Do not accept packets spoofing a different interface's subnet.
                        subnet = ipaddress.IPv4Network(f'{event.data.address}/{event.data.netmask}', strict=False)
                        if ipaddress.IPv4Address(peer[0]) in subnet:
                            found[module['identity']] = module
                    except (OSError, ValueError, UnicodeError):
                        continue
        finally:
            for connection in sockets:
                connection.close()
    if probe_gateways:
        for interface in available:
            network=ipaddress.IPv4Network(f'{interface.address}/{interface.netmask}',strict=False)
            host=str(network.network_address+1)
            if network.is_private and network.prefixlen>=16 and host!=interface.address:
                candidates.setdefault(host,interface)
        known={item['host'] for item in found.values()}
        jobs=[(host,interface) for host,interface in candidates.items() if host not in known]
        def identify(job):
            try:return identify_module(job[0],interface=job[1],timeout=min(duration,.5))
            except (OSError,ValueError):return None
        with ThreadPoolExecutor(max_workers=4) as executor:
            for item in executor.map(identify,jobs):
                if item:found[item['identity']]=item
    return {'modules': list(found.values()), 'interfaces': [asdict(item) for item in available], 'errors': errors}
