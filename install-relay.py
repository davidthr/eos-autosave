import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

label = 'is.eosautosave.relay'
lib = Path.home()/'Library'
folder = lib/'Application Support'/'Eos Autosave'
folder.mkdir(parents=True,exist_ok=True)
script = folder/'relay.py'
shutil.copyfile(Path(__file__).with_name('relay.py'),script)
plist = lib/'LaunchAgents'/(label+'.plist')
plist.parent.mkdir(exist_ok=True)
plist.write_bytes(plistlib.dumps(dict(Label=label,ProgramArguments=[sys.executable,str(script)],KeepAlive=True,StandardErrorPath=str(folder/'relay.log'))))
domain = f'gui/{os.getuid()}'
subprocess.run(['launchctl','bootout',domain+'/'+label],check=False)
subprocess.run(['launchctl','bootstrap',domain,str(plist)],check=True)
