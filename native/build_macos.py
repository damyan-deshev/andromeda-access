"""Build self-contained Cocoa/WebKit applications with a bundled Python server."""
from pathlib import Path
import plistlib
import platform
import shutil
import subprocess
import sys
from verify_runtime import verify

ROOT=Path(__file__).resolve().parents[1]
verify(ROOT)
BUILD=ROOT/'build'/'macos'
DIST=ROOT/'dist'
BUILD.mkdir(parents=True,exist_ok=True)
subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',
    '--name','andromeda-server','--distpath',str(BUILD/'server-dist'),
    '--workpath',str(BUILD/'pyinstaller'),'--specpath',str(BUILD),
    '--paths',str(ROOT/'src'),'--collect-data','andromeda_access',
    '--collect-data','andromeda_protocols',str(ROOT/'native/server_entry.py')],check=True,cwd=ROOT)
launcher=BUILD/'AndromedaLauncher'
subprocess.run(['xcrun','swiftc','-O','-target',platform.machine()+'-apple-macos12.0',
    '-framework','AppKit','-framework','WebKit',
    str(ROOT/'native/Launcher.swift'),'-o',str(launcher)],check=True)
for name,identifier in [('Andromeda Access','org.andromeda.access'),('Andromeda Access Demo','org.andromeda.access.demo')]:
    app=DIST/(name+'.app')
    if app.exists():shutil.rmtree(app)
    contents=app/'Contents';resources=contents/'Resources';binaries=contents/'MacOS'
    resources.mkdir(parents=True);binaries.mkdir()
    shutil.copy2(launcher,binaries/'AndromedaLauncher')
    shutil.copytree(BUILD/'server-dist/andromeda-server',resources/'server',symlinks=True)
    shutil.copy2(ROOT/'LICENSE',resources/'LICENSE.txt')
    shutil.copy2(ROOT/'THIRD_PARTY_NOTICES.md',resources/'THIRD_PARTY_NOTICES.md')
    shutil.copytree(ROOT/'third_party',resources/'third_party')
    info={'CFBundleName':name,'CFBundleDisplayName':name,'CFBundleIdentifier':identifier,
          'CFBundleExecutable':'AndromedaLauncher','CFBundlePackageType':'APPL',
          'CFBundleShortVersionString':'0.1.0','CFBundleVersion':'1','NSHighResolutionCapable':True,
          'LSMinimumSystemVersion':'12.0',
          'NSLocalNetworkUsageDescription':'Find and connect to access controllers on your local network.'}
    with (contents/'Info.plist').open('wb') as f:plistlib.dump(info,f)
    subprocess.run(['codesign','--force','--deep','--sign','-',str(app)],check=True)
    print(app)
