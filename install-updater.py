"""Install the Mac update agent for the running Compose project."""
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent
project = subprocess.check_output(["docker-compose","ps","-q","eos"],cwd=root,text=True).strip()
if not project:
    sys.exit("Start Compose first")
name = subprocess.check_output(["docker","inspect","--format",'{{index .Config.Labels "com.docker.compose.project"}}',project],text=True).strip()
context = subprocess.check_output(["docker","context","show"],text=True).strip()
folder = Path.home()/"Library/Application Support/Eos Autosave"
folder.mkdir(parents=True,exist_ok=True)
script = folder/"updater.py"
shutil.copyfile(root/"updater.py",script)
label = "is.eosautosave.updater"
plist = Path.home()/"Library/LaunchAgents"/(label+".plist")
plist.parent.mkdir(exist_ok=True)
env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           DOCKER_CONTEXT=context,EOS_STORAGE=str(root),EOS_PROJECT=name,GIT_TERMINAL_PROMPT="0")
plist.write_bytes(plistlib.dumps(dict(Label=label,ProgramArguments=[sys.executable,str(script)],
                    EnvironmentVariables=env,KeepAlive=True,StandardErrorPath=str(folder/"update.log"))))
domain = f"gui/{os.getuid()}"
subprocess.run(["launchctl","bootout",domain+"/"+label])
subprocess.run(["launchctl","bootstrap",domain,str(plist)],check=True)
