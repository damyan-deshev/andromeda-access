"""Local installation model. All names, addresses and reader maps are data."""
import hashlib
import json
import os
import re
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .protocol import decimal, digits


def now():
    return datetime.now(timezone.utc).isoformat()


def default_data_dir():
    if root := os.environ.get('ANDROMEDA_ACCESS_DATA'):
        return Path(root).expanduser()
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/Andromeda Access'
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Andromeda Access'
    return Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share'))) / 'andromeda-access'


class Store:
    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with self.connect() as connection:
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS controllers(
                  id TEXT PRIMARY KEY, label TEXT NOT NULL, host TEXT NOT NULL,
                  port INTEGER NOT NULL, bus_address INTEGER NOT NULL,
                  transport TEXT NOT NULL DEFAULT 'tcp', module_identity TEXT,
                  network_hint TEXT NOT NULL DEFAULT '', information TEXT,
                  last_seen TEXT, legacy_id INTEGER);
                CREATE TABLE IF NOT EXISTS doors(
                  id TEXT PRIMARY KEY, label TEXT NOT NULL,
                  controller_id TEXT NOT NULL REFERENCES controllers(id),
                  reader_mask INTEGER, legacy_id INTEGER);
                CREATE TABLE IF NOT EXISTS cards(
                  id TEXT PRIMARY KEY, number TEXT NOT NULL UNIQUE,
                  label TEXT NOT NULL, pin TEXT NOT NULL DEFAULT '0000',
                  schedules TEXT NOT NULL DEFAULT '0000',
                  active INTEGER NOT NULL DEFAULT 1, metadata TEXT NOT NULL DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS access(
                  card_id TEXT NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
                  door_id TEXT NOT NULL REFERENCES doors(id),
                  metadata TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(card_id,door_id));
                CREATE TABLE IF NOT EXISTS events(
                  id INTEGER PRIMARY KEY, occurred_at TEXT, kind TEXT, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS imports(
                  fingerprint TEXT PRIMARY KEY, created_at TEXT NOT NULL, counts TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS snapshots(
                  id TEXT PRIMARY KEY, controller_id TEXT NOT NULL REFERENCES controllers(id),
                  created_at TEXT NOT NULL, information TEXT NOT NULL, cards TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operations(
                  id TEXT PRIMARY KEY, controller_id TEXT NOT NULL REFERENCES controllers(id),
                  card_id TEXT NOT NULL REFERENCES cards(id), created_at TEXT NOT NULL,
                  state TEXT NOT NULL, request TEXT NOT NULL, result TEXT);
                CREATE TABLE IF NOT EXISTS event_batches(
                  controller_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                  PRIMARY KEY(controller_id,fingerprint));
                CREATE TABLE IF NOT EXISTS poll_states(
                  controller_id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit(
                  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, action TEXT NOT NULL,
                  controller_id TEXT, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS event_types(
                  id INTEGER PRIMARY KEY, name TEXT NOT NULL, alarm INTEGER NOT NULL);
            ''')
            from .event_types import EVENT_TYPES
            connection.executemany('INSERT OR IGNORE INTO event_types VALUES(?,?,?)',
                [(value,name,alarm) for value,(name,alarm) in EVENT_TYPES.items()])
            for table, additions in {
                'controllers':{'metadata':"TEXT NOT NULL DEFAULT '{}'"},
                'doors':{'number':'INTEGER','reader_mask_auto':'INTEGER NOT NULL DEFAULT 0'},
                'events':{'controller_id':'TEXT'},
            }.items():
                existing={row['name'] for row in connection.execute(f'PRAGMA table_info({table})')}
                for column,kind in additions.items():
                    if column not in existing:connection.execute(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')
            connection.execute('PRAGMA user_version=2')
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def state(self):
        with self.connect() as connection:
            controllers = [dict(row) for row in connection.execute('SELECT * FROM controllers ORDER BY label')]
            for controller in controllers:
                controller['information'] = json.loads(controller['information']) if controller['information'] else None
            cards = [dict(row) for row in connection.execute('SELECT id,number,label,active,schedules,metadata FROM cards ORDER BY label,number')]
            access = {}
            for row in connection.execute('SELECT card_id,door_id FROM access'):
                access.setdefault(row['card_id'], []).append(row['door_id'])
            for card in cards:
                card['door_ids'] = access.get(card['id'], [])
                card['metadata'] = json.loads(card['metadata'])
            doors = [dict(row) for row in connection.execute('SELECT * FROM doors ORDER BY label')]
            operations = [dict(row) for row in connection.execute('SELECT id,controller_id,card_id,created_at,state,result FROM operations ORDER BY created_at DESC LIMIT 50')]
            for operation in operations:
                request = json.loads(connection.execute('SELECT request FROM operations WHERE id=?',[operation['id']]).fetchone()[0])
                operation.update({'number':request['number'],'reader_mask':request['packet']['mask'],
                                  'reader_rights':request['packet']['rights'],'expected_rights':request['expected_rights']})
            return {'controllers': controllers, 'doors': doors, 'cards': cards, 'operations': operations,
                    'event_types':{str(row['id']):row['name'] for row in connection.execute('SELECT * FROM event_types')},
                    'audit':[dict(row) for row in connection.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 50')],
                    'event_count': connection.execute('SELECT COUNT(*) FROM events').fetchone()[0]}

    def controller(self, controller_id):
        with self.connect() as connection:
            row = connection.execute('SELECT * FROM controllers WHERE id=?', [controller_id]).fetchone()
            if not row:
                raise ValueError('Controller not found')
            result = dict(row)
            result['information'] = json.loads(result['information']) if result['information'] else None
            return result

    def save_controller(self, values):
        import ipaddress
        identifier = values.get('id') or str(uuid.uuid4())
        label = str(values['label']).strip()
        host = str(ipaddress.IPv4Address(values['host']))
        port, address = int(values.get('port', 5000)), int(values['bus_address'])
        transport = values.get('transport', 'tcp')
        if not label or len(label) > 200 or not 1 <= port <= 65535 or not 0 <= address <= 254 or address in (203, 206) or transport not in ('tcp', 'http'):
            raise ValueError('Invalid controller profile')
        with self.connect() as connection:
            connection.execute('''INSERT INTO controllers(id,label,host,port,bus_address,transport,module_identity,network_hint)
              VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
              label=excluded.label,host=excluded.host,port=excluded.port,bus_address=excluded.bus_address,
              transport=excluded.transport,module_identity=excluded.module_identity,network_hint=excluded.network_hint,
              information=NULL,last_seen=NULL''', [identifier,label,host,port,address,transport,values.get('module_identity'),str(values.get('network_hint',''))[:200]])
            connection.execute("UPDATE operations SET state='superseded' WHERE controller_id=? AND state='planned'", [identifier])
        return identifier

    def update_information(self, controller_id, information):
        with self.connect() as connection:
            row=connection.execute('SELECT information FROM controllers WHERE id=?',[controller_id]).fetchone()
            previous=json.loads(row[0]) if row and row[0] else {}
            if any(previous.get(k)!=information.get(k) for k in ('hardware','serial')):
                previous={}
            connection.execute('UPDATE controllers SET information=?,last_seen=? WHERE id=?',
                               [json.dumps({**previous,**information}), now(), controller_id])

    def refresh_discovered_addresses(self, modules):
        with self.connect() as connection:
            changes = []
            for module in modules:
                matched = connection.execute('SELECT id,host FROM controllers WHERE module_identity=?', [module['identity']]).fetchall()
                for item in matched:
                    if item['host'] != module['host']:
                        connection.execute('UPDATE controllers SET host=?,information=NULL,last_seen=NULL WHERE id=?', [module['host'],item['id']])
                        changes.append({'id':item['id'],'from':item['host'],'to':module['host']})
            return changes

    def save_door(self, values):
        identifier = values.get('id') or str(uuid.uuid4())
        mask = values.get('reader_mask')
        if mask is not None and not 1 <= int(mask) <= 15:
            raise ValueError('Choose at least one of the four readers')
        if not str(values['label']).strip():
            raise ValueError('Door name is required')
        with self.connect() as connection:
            previous=connection.execute('SELECT number FROM doors WHERE id=?',[identifier]).fetchone()
            used={r[0] for r in connection.execute('SELECT number FROM doors WHERE controller_id=?',[values['controller_id']])}
            number=int(values.get('number',previous[0] if previous and previous[0] else next(n for n in range(1,513) if n not in used)))
            if not 1<=number<=512:raise ValueError('Invalid door number')
            connection.execute('''INSERT INTO doors(id,label,controller_id,reader_mask,number) VALUES(?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET label=excluded.label,controller_id=excluded.controller_id,reader_mask=excluded.reader_mask,number=excluded.number,reader_mask_auto=0''',
              [identifier,values['label'],values['controller_id'],mask,number])
            connection.execute("UPDATE operations SET state='superseded' WHERE controller_id=? AND state='planned'", [values['controller_id']])
        return identifier

    def save_card(self, values):
        identifier = values.get('id') or str(uuid.uuid4())
        number = decimal(digits(values['number'], 10))
        label = str(values.get('label','')).strip()
        if len(label) > 200:
            raise ValueError('Card name is too long')
        doors = set(values.get('door_ids', []))
        with self.connect() as connection:
            old = connection.execute('SELECT * FROM cards WHERE id=?', [identifier]).fetchone()
            if old and old['number']!=number:
                raise ValueError('Create a new card record to use a different card number')
            pin = decimal(digits(values.get('pin', old['pin'] if old else '0000'), 4))
            schedules = values.get('schedules', old['schedules'] if old else '0000')
            if len(schedules) != 4 or any(char not in '0123456789abcdefABCDEF' for char in schedules):
                raise ValueError('Four schedule nibbles are required')
            if not doors <= {row[0] for row in connection.execute('SELECT id FROM doors')}:
                raise ValueError('Unknown door')
            active = int(values.get('active', old['active'] if old else 1))
            if active not in (0,1):
                raise ValueError('Invalid activation value')
            metadata = old['metadata'] if old else json.dumps(values.get('metadata', {}))
            connection.execute('''INSERT INTO cards(id,number,label,pin,schedules,active,metadata) VALUES(?,?,?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET number=excluded.number,label=excluded.label,pin=excluded.pin,schedules=excluded.schedules,active=excluded.active''',
              [identifier,number,label,pin,schedules.upper(),active,metadata])
            previous = {row['door_id']:row['metadata'] for row in connection.execute('SELECT * FROM access WHERE card_id=?', [identifier])}
            connection.execute('DELETE FROM access WHERE card_id=?', [identifier])
            connection.executemany('INSERT INTO access(card_id,door_id,metadata) VALUES(?,?,?)', [(identifier,door,previous.get(door,'{}')) for door in doors])
            connection.execute("UPDATE operations SET state='superseded' WHERE card_id=? AND state='planned'", [identifier])
        return identifier

    def save_snapshot(self, controller_id, information, cards):
        with self.connect() as connection:
            connection.execute('INSERT INTO snapshots VALUES(?,?,?,?,?)', [str(uuid.uuid4()),controller_id,now(),json.dumps(information),json.dumps(cards)])
        self.update_information(controller_id, information)

    def infer_doors(self, controller_id, information):
        from .fields import profile
        p=profile(information)
        with self.connect() as connection:
            for row in connection.execute('SELECT * FROM doors WHERE controller_id=?',[controller_id]).fetchall():
                if row['number'] is None or row['reader_mask'] is not None and not row['reader_mask_auto']:
                    continue
                d=row['number']
                mask=0
                if p.model==31 and d==1:mask=1
                elif p.model in (13,14,15,16,17,28):
                    if p.mode==1 and d in (1,2):mask=3
                    elif p.mode==2 and d in (1,2):mask=1<<(d-1)
                elif p.model in (18,26,27):
                    mask={1:{1:3},2:{1:3,2:12},3:{1:3,2:4,3:8},4:{1:1,2:2,3:4,4:8}}.get(p.mode,{}).get(d,0)
                mask&=(1<<information['readers'])-1
                if mask:connection.execute('UPDATE doors SET reader_mask=?,reader_mask_auto=1 WHERE id=?',[mask,row['id']])

    def poll_state(self, controller_id):
        with self.connect() as connection:
            row=connection.execute('SELECT data FROM poll_states WHERE controller_id=?',[controller_id]).fetchone()
            return json.loads(row[0]) if row else {}

    def record_events(self, controller_id, raw, events, state):
        fingerprint=hashlib.sha256(bytes.fromhex(raw)[6:]).hexdigest()
        with self.connect() as connection:
            cursor=connection.execute('INSERT OR IGNORE INTO event_batches VALUES(?,?)',[controller_id,fingerprint])
            if not cursor.rowcount:return 0
            for item in events:
                item=dict(item)
                user=connection.execute('SELECT id FROM cards WHERE number=?',[item.get('card','')]).fetchone()
                item['card_id']=user[0] if user else None
                door=connection.execute('SELECT id FROM doors WHERE controller_id=? AND number=?',
                                        [controller_id,item.get('door',0)]).fetchone()
                item['door_id']=door[0] if door else None
                connection.execute('INSERT INTO events(occurred_at,kind,data,controller_id) VALUES(?,?,?,?)',
                    [item.get('timestamp',now()),str(item.get('generic_event_type',item['kind'])),
                     json.dumps(item,ensure_ascii=False),controller_id])
            connection.execute('INSERT INTO poll_states VALUES(?,?) ON CONFLICT(controller_id) DO UPDATE SET data=excluded.data',
                               [controller_id,json.dumps(state)])
        return len(events)

    def events(self, limit=100, offset=0, controller_id=None, search=''):
        limit,offset=int(limit),int(offset)
        if not 1<=limit<=1000 or offset<0:raise ValueError('Invalid event page')
        conditions=[];params=[]
        if controller_id:conditions.append('controller_id=?');params.append(controller_id)
        if search:conditions.append('data LIKE ?');params.append('%'+str(search)[:200]+'%')
        where=' WHERE '+' AND '.join(conditions) if conditions else ''
        with self.connect() as connection:
            count=connection.execute('SELECT COUNT(*) FROM events'+where,params).fetchone()[0]
            rows=[dict(row) for row in connection.execute('SELECT * FROM events'+where+' ORDER BY id DESC LIMIT ? OFFSET ?',params+[limit,offset])]
            labels={row['number']:row['label'] for row in connection.execute('SELECT number,label FROM cards')}
            doors={row['id']:row['label'] for row in connection.execute('SELECT id,label FROM doors')}
            for row in rows:
                row['data']=json.loads(row['data'])
                row['number']=row['data'].get('card',row['data'].get('E_MORE',''))
                row['label']=labels.get(row['number'],'')
                row['door_label']=doors.get(row['data'].get('door_id'),'')
        return {'events':rows,'total':count,'offset':offset,'limit':limit}

    def audit(self, action, controller_id, values):
        with self.connect() as connection:
            connection.execute('INSERT INTO audit(created_at,action,controller_id,data) VALUES(?,?,?,?)',
                               [now(),action,controller_id,json.dumps(values,ensure_ascii=False)])

    def backup(self, destination):
        destination=Path(destination).expanduser().resolve()
        if destination==self.path:raise ValueError('Choose a separate backup file')
        destination.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as source, sqlite3.connect(destination) as target:
            source.backup(target)
        destination.chmod(0o600)
        return {'path':str(destination),'sha256':hashlib.sha256(destination.read_bytes()).hexdigest()}

    def export(self):
        with self.connect() as connection:
            tables={}
            for table in ('controllers','doors','cards','access','events','event_types','imports','snapshots','operations','audit','poll_states','event_batches'):
                tables[table]=[dict(row) for row in connection.execute('SELECT * FROM '+table)]
        return {'format':'andromeda-access','version':2,'exported_at':now(),'tables':tables}

    def export_file(self, directory=None):
        directory=Path(directory) if directory is not None else Path.home()/'Downloads'
        directory.mkdir(parents=True,exist_ok=True)
        path=directory/('andromeda-workspace-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
        descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(descriptor,'w',encoding='utf-8') as file:
            json.dump(self.export(),file,ensure_ascii=False,indent=2)
            file.write('\n')
        return {'path':str(path),'bytes':path.stat().st_size}

    def import_tool(self, path):
        """Import a JSON-lines export; retain original records in metadata."""
        raw = Path(path).read_bytes()
        fingerprint = hashlib.sha256(raw).hexdigest()
        tables = {}
        for line in raw.decode('utf-8-sig').splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            tables.setdefault(row['_table'], []).append({key:value for key,value in row.items() if key != '_table'})
        def key(table, identifier):
            return str(uuid.uuid5(uuid.NAMESPACE_URL, f'andromeda-tool:{fingerprint}:{table}:{identifier}'))
        with self.connect() as connection:
            if connection.execute('SELECT 1 FROM imports WHERE fingerprint=?', [fingerprint]).fetchone():
                return {'already_imported': True}
            ports = {row['P_ID']: row for row in tables.get('PORTS', [])}
            for row in tables.get('CONTROLLERS', []):
                port = ports[row['PORTS_P_ID']]
                host, number = port['P_ADDRESS'].rsplit(':',1)
                connection.execute('INSERT INTO controllers(id,label,host,port,bus_address,legacy_id,metadata) VALUES(?,?,?,?,?,?,?)',
                  [key('CONTROLLERS',row['C_ID']),row['C_NAME'],host,int(number),row['C_ADDRESS'],row['C_ID'],
                   json.dumps({'andromeda_tool':row,'port':port},ensure_ascii=False)])
            for row in tables.get('DOORS', []):
                connection.execute('INSERT INTO doors(id,label,controller_id,legacy_id,number) VALUES(?,?,?,?,?)',
                  [key('DOORS',row['D_ID']),row['D_NAME'] or str(row['D_NUMB']),key('CONTROLLERS',row['CONTROLLERS_C_ID']),row['D_ID'],row['D_NUMB']])
            for row in tables.get('USERS', []):
                ts=int(row.get('CD_TS') or 0)
                schedules=''.join(str((ts>>(i*2))&3) for i in range(4))
                connection.execute('INSERT INTO cards(id,number,label,pin,schedules,active,metadata) VALUES(?,?,?,?,?,?,?)',
                  [key('USERS',row['CD_ID']),decimal(digits(row['CD_NUMBER'],10)),row['CD_NAME'] or '',decimal(digits(row['CD_PASS'] or '0',4)),schedules,int(bool(row['CD_ACTIVE'])),json.dumps({'andromeda_tool':row},ensure_ascii=False)])
            for row in tables.get('USERS_DOORS', []):
                connection.execute('INSERT INTO access VALUES(?,?,?)', [key('USERS',row['USERS_CD_ID']),key('DOORS',row['DOORS_D_ID']),json.dumps({'andromeda_tool':row})])
            for row in tables.get('EVENTS', []):
                connection.execute('INSERT INTO events(occurred_at,kind,data) VALUES(?,?,?)', [row['E_TIME'],str(row['E_TYPE']),json.dumps(row,ensure_ascii=False)])
            for row in tables.get('EVENT_TYPES',[]):
                connection.execute('INSERT INTO event_types VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,alarm=excluded.alarm',
                                   [row['ET_ID'],row['ET_NAME'],int(bool(row.get('ET_ALARM')))])
            counts = {table:len(rows) for table,rows in tables.items()}
            connection.execute('INSERT INTO imports VALUES(?,?,?)', [fingerprint,now(),json.dumps(counts)])
        return counts
