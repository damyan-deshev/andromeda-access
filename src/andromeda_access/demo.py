"""A reusable sample installation backed by the local controller emulator."""
from contextlib import contextmanager
from .emulator import ControllerProfile, Module, Emulator
from .store import Store


@contextmanager
def workspace(root):
    root.mkdir(parents=True,exist_ok=True)
    store=Store(root/'access.sqlite')
    profiles=[
        ControllerProfile(address=1,hardware=12,firmware=739,serial=1001,readers=1,
                          outputs=3,max_cards=1526,time_schedules=0),
        ControllerProfile(address=2,hardware=6,serial=1002,readers=2,outputs=2,inputs=3),
        ControllerProfile(address=3,hardware=17,serial=1003,readers=4,outputs=4,inputs=6),
    ]
    module=Module(profiles,root/'controllers.json',root/'wire.jsonl')
    with Emulator(module) as emulator:
        old={c['bus_address']:c for c in store.state()['controllers']}
        names={1:'iCON50',2:'iCON110',3:'iCON130'}
        for p in profiles:
            store.save_controller({'id':old.get(p.address,{}).get('id'),
                'label':names[p.address],'host':'127.0.0.1','port':emulator.ports['tcp'],
                'bus_address':p.address,'network_hint':'Demo'})
        state=store.state()
        if not state['doors']:
            doors=[]
            for c in state['controllers']:
                p=module.controllers[c['bus_address']].config
                doors.append(store.save_door({'label':f'{names[p.address]} door',
                    'controller_id':c['id'],'reader_mask':1 if p.readers==1 else 3}))
            store.save_card({'number':'123','label':'Sample card','pin':'1234','door_ids':doors})
            for p in profiles:
                module.control('seed',{'address':p.address,'number':'123','pin':'1234',
                    'rights':1 if p.readers==1 else 3})
        yield store,module
