"""Local-only deployment agent. Only install the verified upstream main tip."""
import http.client
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time

REMOTE = "https://github.com/davidthr/eos-autosave.git"
MAC = sys.platform == "darwin"
ROOT = Path(__file__).resolve().parent / "release" if MAC else Path("/opt/eos-autosave")


def poll(failed=False):
    client = http.client.HTTPConnection("127.0.0.1",8787,timeout=5)
    try:
        client.request("POST","/_deploy",json.dumps({"failed":failed}),
                       {"Content-Type":"application/json","X-Eos":"1"})
        response = client.getresponse()
        if response.status != 200:
            raise OSError(response.status)
        return json.load(response)
    finally:
        client.close()


def run(*cmd):
    subprocess.run(cmd,cwd=ROOT,check=True,timeout=600)


def install(target,current):
    if not all(re.fullmatch("[0-9a-f]{40}",sha) for sha in (target,current)):
        raise ValueError("Invalid revision")
    if MAC and not ROOT.exists():
        subprocess.run(["git","clone","--branch","main",REMOTE,str(ROOT)],check=True,timeout=120)
    run("git","diff","--quiet","HEAD")
    run("git","fetch","--no-tags",REMOTE,"refs/heads/main")
    tip = subprocess.check_output(["git","rev-parse","FETCH_HEAD"],cwd=ROOT,text=True).strip()
    if tip != target or current == target:
        raise ValueError("Upstream changed")
    run("git","merge-base","--is-ancestor",current,target)
    run("git","merge-base","--is-ancestor","HEAD",target)
    run("git","merge","--ff-only",target)
    if MAC:
        os.environ["EOS_REVISION"] = target
        run("docker-compose","-p",os.environ["EOS_PROJECT"],"up","-d","--build")
    else:
        run("bash","deploy/install.sh")
    for _ in range(30):
        try:
            if poll()["current"] == target:
                return
        except (OSError,http.client.HTTPException):
            pass
        time.sleep(2)
    raise RuntimeError("New revision did not start")


if __name__ == "__main__":
    failed = False
    while True:
        try:
            state = poll(failed)
            failed = False
            if state["target"]:
                try:
                    install(state["target"],state["current"])
                except Exception:
                    logging.exception("Deployment failed")
                    failed = True
        except (OSError,http.client.HTTPException,ValueError,KeyError):
            pass
        time.sleep(4)
