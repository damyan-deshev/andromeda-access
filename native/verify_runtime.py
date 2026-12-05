"""Match a native release build to its reviewed runtime and notice inventory."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import struct
import sys


def code_hash(path):
    data=path.read_bytes()
    if struct.unpack_from('<I',data)[0]!=0xfeedfacf:
        raise ValueError('Expected a 64-bit Mach-O Python library')
    at=32
    for _ in range(struct.unpack_from('<I',data,16)[0]):
        command,size=struct.unpack_from('<II',data,at)
        if command==0x19:
            for n in range(struct.unpack_from('<I',data,at+64)[0]):
                section=at+72+80*n
                name=data[section:section+16].split(b'\0')[0]
                segment=data[section+16:section+32].split(b'\0')[0]
                if (segment,name)==(b'__TEXT',b'__text'):
                    length=struct.unpack_from('<Q',data,section+40)[0]
                    offset=struct.unpack_from('<I',data,section+48)[0]
                    return hashlib.sha256(data[offset:offset+length]).hexdigest()
        at+=size
    raise ValueError('Python code section was not found')


def verify(root):
    manifest=json.loads((root/'third_party/manifest.json').read_text())
    expected=manifest['python']
    try:
        assert platform.system()=='Darwin' and platform.machine()=='arm64'
        assert platform.python_version()==expected['version']
        for package in ('psutil','pyinstaller'):
            assert importlib.metadata.version(package)==manifest[package]['version']
        library=Path(sys.base_prefix)/'lib/libpython3.12.dylib'
        assert code_hash(library)==expected['code_section_sha256']
        for name,digest in manifest['licenses'].items():
            assert hashlib.sha256((root/'third_party/licenses'/name).read_bytes()).hexdigest()==digest
    except (AssertionError,OSError,ValueError) as error:
        raise SystemExit('Native runtime or notices differ from the reviewed build. See docs/build-macos.md.') from error
