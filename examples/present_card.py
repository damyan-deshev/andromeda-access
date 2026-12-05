"""Present a synthetic card to the local emulator using its private launch file."""
import argparse
import json
from pathlib import Path
import urllib.request

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('launch_file',type=Path)
parser.add_argument('number')
parser.add_argument('--address',type=int,default=1)
parser.add_argument('--reader',type=int,default=1)
args=parser.parse_args()
info=json.loads(args.launch_file.read_text())
request=urllib.request.Request(
    f'http://127.0.0.1:{int(info["http"])}/emulator/present',
    data=json.dumps({'address':args.address,'number':args.number,'reader':args.reader}).encode(),
    headers={'Content-Type':'application/json','X-Emulator-Key':info['control_token']})
with urllib.request.urlopen(request,timeout=5) as response:
    print(json.dumps(json.load(response),indent=2))
