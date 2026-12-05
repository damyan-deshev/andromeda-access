import argparse
import json
import sys
from pathlib import Path

from .service import Service
from .store import Store, default_data_dir


def main(argv=None):
    parser = argparse.ArgumentParser(prog='andromeda-access')
    parser.add_argument('--data-dir',type=Path,default=default_data_dir())
    sub = parser.add_subparsers(dest='command',required=True)
    sub.add_parser('state')
    command = sub.add_parser('import-tool')
    command.add_argument('export',type=Path)
    command = sub.add_parser('discover')
    command.add_argument('--duration',type=float,default=2)
    for action in ('probe','snapshot'):
        command = sub.add_parser(action)
        command.add_argument('controller_id')
    for action in ('poll','configuration','clock','relay'):
        command = sub.add_parser(action)
        command.add_argument('controller_id')
        if action=='relay':
            command.add_argument('--relay',type=int,default=1)
            command.add_argument('--seconds',type=int,default=3)
            command.add_argument('--close',action='store_true')
    command = sub.add_parser('backup')
    command.add_argument('destination',type=Path)
    command = sub.add_parser('export')
    command.add_argument('destination',type=Path)
    command = sub.add_parser('save-controller')
    command.add_argument('profile',help='JSON profile or @file.json')
    command = sub.add_parser('save-card')
    command.add_argument('card',help='JSON card or @file.json')
    command = sub.add_parser('save-door')
    command.add_argument('door',help='JSON door or @file.json')
    command = sub.add_parser('plan')
    command.add_argument('controller_id')
    command.add_argument('card_id')
    command = sub.add_parser('apply')
    command.add_argument('operation_id')
    command.add_argument('--execute',action='store_true',required=True)
    command = sub.add_parser('serve')
    command.add_argument('--port',type=int,default=0)
    command.add_argument('--launch-info',type=Path)
    command.add_argument('--open',action='store_true',dest='open_browser')
    command.add_argument('--demo',action='store_true')
    args = parser.parse_args(argv)
    if args.command=='serve' and args.demo:
        from .demo import workspace
        from .server import run
        with workspace(args.data_dir/'demo') as (store,module):
            return run(store,args.port,args.launch_info,demo=module,open_browser=args.open_browser)
    store = Store(args.data_dir / 'access.sqlite')
    service = Service(store)
    def argument(value):
        return json.loads(Path(value[1:]).read_text() if value.startswith('@') else value)
    try:
        if args.command == 'serve':
            from .server import run
            return run(store,args.port,args.launch_info,open_browser=args.open_browser)
        if args.command == 'state':
            result = store.state()
        elif args.command == 'import-tool':
            result = store.import_tool(args.export)
        elif args.command == 'discover':
            result = service.discover(args.duration)
        elif args.command == 'probe':
            result = service.probe(args.controller_id)
        elif args.command == 'snapshot':
            result = service.snapshot(args.controller_id)
        elif args.command == 'save-controller':
            result = {'id':store.save_controller(argument(args.profile))}
        elif args.command == 'save-card':
            result = {'id':store.save_card(argument(args.card))}
        elif args.command == 'save-door':
            result = {'id':store.save_door(argument(args.door))}
        elif args.command == 'poll':
            result = service.poll(args.controller_id)
        elif args.command == 'configuration':
            result = service.configuration(args.controller_id)
        elif args.command == 'clock':
            result = service.set_clock(args.controller_id)
        elif args.command == 'relay':
            result = service.relay(args.controller_id,args.relay,args.seconds,args.close)
        elif args.command == 'backup':
            result = store.backup(args.destination)
        elif args.command == 'export':
            args.destination.write_text(json.dumps(store.export(),ensure_ascii=False,indent=2)+'\n')
            args.destination.chmod(0o600)
            result = {'path':str(args.destination)}
        elif args.command == 'plan':
            result = service.plan(args.controller_id,args.card_id)
        else:
            result = service.apply(args.operation_id)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError) as error:
        print(str(error),file=sys.stderr)
        return 1
    return 0
