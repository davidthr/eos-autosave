import care, alerts, shutil
import uuid
import zipfile
from flask import Response
import json
import urllib.request
from datetime import datetime, timezone, timedelta
import ipaddress
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import smbclient
from flask import Flask, abort, jsonify, request, send_file
from waitress import serve
from backup import scan

app = Flask(__name__)
app.config.update(TRUSTED_HOSTS=["localhost","127.0.0.1"], MAX_CONTENT_LENGTH=8192)
data = Path("/data")
base = Path("/backups")


def query(sql, args=()):
    with closing(sqlite3.connect(data / "boards.db", isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args)]


def init():
    os.umask(0o077)
    care.init(query)
    query("CREATE TABLE IF NOT EXISTS receiver (id INTEGER PRIMARY KEY, port INTEGER, sender TEXT)")
    query("INSERT OR IGNORE INTO receiver VALUES(1,8790,'')")
    query("""CREATE TABLE IF NOT EXISTS boards (
        id INTEGER PRIMARY KEY, name TEXT, host TEXT UNIQUE, user TEXT, password TEXT,
        slots TEXT, state TEXT DEFAULT 'waiting',
        started REAL DEFAULT 0, success REAL DEFAULT 0)""")
    if "osc" not in {c["name"] for c in query("PRAGMA table_info(boards)")}:
        query("ALTER TABLE boards ADD COLUMN osc INTEGER DEFAULT 1")
    if "alias" not in {c["name"] for c in query("PRAGMA table_info(boards)")}:
        query("ALTER TABLE boards ADD COLUMN alias TEXT")
    query("CREATE UNIQUE INDEX IF NOT EXISTS osc_alias ON boards(alias)")
    query("UPDATE boards SET state='waiting' WHERE state='busy'")


@app.before_request
def protect():
    if request.method == "POST" and request.headers.get("X-Eos") != "1":
        abort(403)


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/")
def home():
    return send_file("index.html")


@app.get("/care-ui.js")
def care_script():
    return send_file("care-ui.js")


revision = os.getenv("EOS_REVISION","")
version = Path(__file__).with_name("VERSION").read_text().strip()
deploy_lock = threading.Lock()
agent_seen = 0
pending = ""
deploy_error = False
checked = 0
latest = ""
comparison = "unknown"
check_lock = threading.Lock()


def github(path):
    url = "https://api.github.com/repos/davidthr/eos-autosave/" + path
    with urllib.request.urlopen(url,timeout=7) as res:
        return json.load(res)


def check_version(force=False):
    global checked, latest, comparison
    with check_lock:
        if time.time()-checked < (15 if force else 900):
            return
        try:
            head = github("commits/main")["sha"]
            if not re.fullmatch("[0-9a-f]{40}",head):
                raise ValueError
            state = "unknown"
            if revision == head:
                state = "identical"
            elif re.fullmatch("[0-9a-f]{40}",revision):
                state = github(f"compare/{revision}...{head}")["status"]
            latest,comparison = head,state
        except (OSError,ValueError,KeyError,TypeError):
            latest,comparison = "","offline"
        checked = time.time()


def updating():
    return bool(pending and time.time()-agent_seen < 1200)


@app.get("/version")
def version_info():
    if "status" not in request.args:
        check_version("refresh" in request.args)
    return jsonify(version=version,current=revision,latest=latest,state=comparison,
                   enabled=time.time()-agent_seen<20,updating=updating(),target=pending,failed=deploy_error)


@app.post("/update")
def update():
    global pending,deploy_error
    check_version(True)
    with deploy_lock:
        if updating() or time.time()-agent_seen>=20 or comparison!="ahead" or request.get_json().get("sha")!=latest:
            return "Athugaðu útgáfuna og tengingu uppfærsluþjónsins.",409
        pending = latest
        deploy_error = False
    return "",202


@app.post("/_deploy")
def deploy():
    global pending,agent_seen,deploy_error
    with deploy_lock:
        agent_seen = time.time()
        if request.get_json().get("failed"):
            pending = ""
            deploy_error = True
        busy = query("SELECT id FROM boards WHERE state='busy'")
        return jsonify(target=pending if not busy else "",current=revision)


jobs = {}
bridge = {}
last_packet = 0


receipts = {}



def describe(row):
    opts,report,created=care.options(query,row['id'])
    disk=shutil.disk_usage(base if base.exists() else base.parent)
    return dict(options=opts,report=report,checking=row['id'] in care.running,
                disk=dict(free=disk.free,total=disk.total),
                alerts=care.alerts(row,opts,report,created,disk))


@app.route('/push',methods=['GET','POST'])
def push():
    if request.method=='GET': return jsonify(key=alerts.public(data))
    try: alerts.register(query,request.get_json())
    except (ValueError,KeyError,TypeError,AttributeError): abort(400)
    return jsonify(ok=True)


@app.post('/care/<int:bid>')
def policy(bid):
    rows=query("SELECT * FROM boards WHERE id=?",(bid,))
    if not rows: abort(404)
    d=request.get_json()
    try:
        if d.get('action')=='verify':
            start_audit(bid)
        elif d.get('action')=='mark':
            with care.lock:
                care.annotate(query,bid,d,inventory(bid))
        elif d.get('action')=='settings':
            if int(d.get('macro',0)) and (not rows[0]['osc'] or not care.local_ip(rows[0]['host'])): abort(400)
            care.configure(query,bid,d)
        else: abort(400)
    except (TypeError,ValueError,KeyError,AttributeError):
        abort(400)
    return jsonify(describe(rows[0]))


def start_audit(bid,prune=False):
    with care.lock:
        if bid in care.running: return False
        care.running.add(bid)
    def perform():
        try:
            care.audit(query,bid,base,inventory,prune)
        except Exception:
            logging.exception("Local audit failed for %s",bid)
            report=care.options(query,bid)[1]
            report.update(bad=1,verified=time.time(),maintenance=time.time())
            query('UPDATE care SET report=? WHERE id=?',(json.dumps(report),bid))
        finally:
            with care.lock: care.running.discard(bid)
    threading.Thread(target=perform,daemon=True).start()
    return True


def monitor():
    previous={}
    while True:
        try:
            for b in query("SELECT * FROM boards"):
                bid=b['id']
                status=describe(b)
                opts=status['options']
                if time.time()-status['report'].get('maintenance',0)>86400 and b['state']!='busy':
                    start_audit(bid,True)
                warnings=status['alerts']
                if warnings and warnings!=previous.get(bid):
                    threading.Thread(target=alerts.send,args=(query,data,dict(board=b['name'],alerts=warnings)),daemon=True).start()
                previous[bid]=warnings
                if b['state']!='busy':
                    state='error' if warnings and b['state'] in ('error','partial') else 'stale' if warnings else b['state']
                    care.feedback(b,opts,state)
        except Exception: logging.exception("Archive monitor failed")
        time.sleep(60)


def save_first(board,opts):
    from pythonosc.udp_client import SimpleUDPClient
    if not board['osc'] or not care.local_ip(board['host']):
        raise ValueError('OSC save disabled')
    bid=board['id']
    signal=threading.Event()
    receipts[bid]=signal
    try:
        with SimpleUDPClient(board['host'],opts['eosPort']) as client:
            client.send_message('/eos/macro/fire',opts['macro'])
        if not signal.wait(opts['wait']):
            raise TimeoutError('Missing /saved acknowledgement')
    finally: receipts.pop(bid,None)


def config():
    return query("SELECT port,sender FROM receiver WHERE id=1")[0]


@app.route("/osc",methods=["GET","POST"])
def osc_config():
    if request.method=="POST":
        d = request.get_json()
        try:
            port = int(str(d["port"]))
            sender = d.get("sender","").strip()
            if sender:
                sender = str(ipaddress.IPv4Address(sender))
            if not 1024 <= port <= 65535:
                raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError):
            return "Athugaðu port og IPv4-fang.",400
        query("UPDATE receiver SET port=?,sender=? WHERE id=1",(port,sender))
    return jsonify(**config(),status=bridge if time.time()-bridge.get("seen",0)<8 else {},last=last_packet)


@app.post("/bridge")
def heartbeat():
    global bridge
    bridge = dict(json.loads(request.data),seen=time.time())
    return jsonify(**config(),boards={str(b["alias"] or b["id"]):b["host"] for b in query("SELECT * FROM boards WHERE osc=1")})


@app.post("/packet")
def packet():
    global last_packet
    import struct
    data = request.data
    address = data.split(b"\0",1)[0]
    if re.fullmatch(rb"/(?:backup|autosave|saved)/[a-zA-Z0-9_-]{1,40}",address):
        padded = address + bytes(4-len(address)%4)
        if data in (padded,padded+b",\0\0\0",padded+b",i\0\0"+struct.pack(">i",1),
                    padded+b",f\0\0"+struct.pack(">f",1)):
            _,op,alias=address.decode().split('/')
            if op=='backup':
                trigger(address.decode(),1)
            else:
                rows=query("SELECT id FROM boards WHERE osc=1 AND coalesce(alias,cast(id as text))=? AND host=?",
                           (alias,request.headers.get('X-Osc-Source','')))
                if not rows: abort(403)
                bid=rows[0]['id']
                if op=='saved':
                    if bid in receipts: receipts[bid].set()
                else: trigger('/backup/'+alias,1)
            last_packet = time.time()
    return jsonify(True)


@app.get("/boards")
def boards():
    rows = query("SELECT id,name,host,user,osc,alias,slots,state,started,success FROM boards ORDER BY id")
    for row in rows:
        row["care"] = describe(row)
        row["job"] = jobs.get(row["id"])
        row["slots"] = json.loads(row["slots"])
        row["next"] = next_run(row["slots"], max(time.time(), row["started"]+60)) if row["slots"] else None
    return jsonify(rows)


def next_run(slots, now):
    dt = datetime.fromtimestamp(now, timezone.utc)
    start = dt.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=dt.weekday())
    return min(t if t >= int(now//60)*60 else t+604800
               for t in (start.timestamp()+slot*60 for slot in slots))


@app.post("/boards")
def save():
    d = request.get_json()
    try:
        times = sorted(set(d["slots"]))
        if any(type(t)!=int or not 0<=t<10080 for t in times):
            raise ValueError
        slots = json.dumps(times)
        name, user, password = d["name"].strip(), d.get("user","").strip() or "EOS", d.get("password","")
        host = str(ipaddress.IPv4Address(d["host"].strip()))
        if not (name and user and isinstance(password,str)):
            raise ValueError
        enabled = int(d.get("osc",True) is True)
        alias = d.get("alias","").strip() or None
        if alias and not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,39}",alias):
            return "OSC-heiti þarf að byrja á bókstaf. Notaðu A–Z, a–z, tölur, _ eða -.",400
        if d.get("id"):
            if not query("""UPDATE boards SET name=?,user=?,slots=?,osc=?,alias=?,
                password=coalesce(?,password) WHERE id=? RETURNING id""",
                (name,user,slots,enabled,alias,"" if d.get("clearPassword") is True else (password or None),int(d["id"]))):
                abort(404)
        else:
            query("INSERT INTO boards(name,host,user,password,slots,osc,alias) VALUES(?,?,?,?,?,?,?)",
                  (name,host,user,password,slots,enabled,alias))
    except sqlite3.IntegrityError:
        return "IP-fang eða OSC-heiti er þegar í notkun.", 409
    except (ValueError, TypeError, AttributeError, KeyError):
        return "Athugaðu IP-fang, innskráningu og vikuáætlun.", 400
    return "", 204


@app.post("/run/<int:bid>")
def run_now(bid):
    with deploy_lock:
        rows = query("SELECT state FROM boards WHERE id=?", (bid,))
        if not rows:
            abort(404)
        if rows[0]["state"] == "busy" or updating() or jobs.get(bid,{}).get("state") == "queued":
            return "Afritun eða uppfærsla í gangi.",409
        token = uuid.uuid4().hex
        jobs[bid] = dict(token=token, state="queued")
        events.setdefault(bid,threading.Event()).set()
    return jsonify(queued=True, token=token),202


def is_show(path):
    return Path(path).suffix.lower() in {".esf", ".esf2", ".esf3", ".esf3d"}


def finish_job(bid, state, snapshot):
    job = jobs.get(bid)
    if not job or job["state"] != "queued":
        return
    result = dict(token=job["token"], state=state)
    if state == "ok":
        # Only files present on the console during this exact scan qualify.
        candidates = [(mtime, str(path), size) for path, (size, mtime) in snapshot.items() if is_show(path)]
        if candidates:
            mtime, path, size = max(candidates)
            result["file"] = dict(path=path, version=f"{mtime}-{size}")
    jobs[bid] = result


def inventory(bid):
    folder = base / str(bid)
    rows = []
    for marker in folder.rglob(".sha256sum"):
        version = marker.parent
        match = re.fullmatch(r"(\d+)-(\d+)",version.name)
        file = version/"files"/version.parent.name
        if match and file.is_file() and file.resolve().is_relative_to(folder.resolve()):
            rows.append(dict(path=str(version.parent.relative_to(folder)),version=version.name,
                             modified=int(match[1])/1e9,size=int(match[2]),show=is_show(file)))
    for entry in rows:
        entry['saved']=(folder/entry['path']/entry['version']/'.sha256sum').stat().st_mtime
    return sorted(rows,key=lambda r:(int(r["version"].split("-")[0]),r["path"]),reverse=True)


@app.get("/versions/<int:bid>")
def versions(bid):
    with care.lock:
        return jsonify(care.enrich(query,bid,inventory(bid)))


class ZipBuffer:
    def __init__(self):
        self.buffer = bytearray()

    def write(self, data):
        self.buffer.extend(data)
        return len(data)

    def flush(self):
        pass

    def take(self):
        data = bytes(self.buffer)
        self.buffer.clear()
        return data


def zip_stream(bid, entries):
    sink = ZipBuffer()
    with zipfile.ZipFile(sink, "w", allowZip64=True) as archive:
        for entry in entries:
            path = Path(entry["path"])
            version = entry["version"]
            source = base / str(entry.get("bid",bid)) / path / version / "files" / path.name
            prefix="" if bid else f"board-{entry['bid']}/"
            with source.open("rb") as reader, archive.open(f"{prefix}{version}/{path.as_posix()}", "w", force_zip64=True) as writer:
                while chunk := reader.read(512 * 1024):
                    writer.write(chunk)
                    yield sink.take()
    yield sink.take()


@app.get("/download/<int:bid>")
def download(bid):
    with care.lock:
        care.readers[bid]=care.readers.get(bid,0)+1
    def done():
        with care.lock: care.readers[bid]-=1
    try:
        res=serve_file(bid)
        res.direct_passthrough=False
        res.call_on_close(done)
        return res
    except Exception:
        done()
        raise


def serve_file(bid):
    if request.args.get("archive") == "all":
        if bid:
            entries = inventory(bid)
        else:
            sid=request.args.get('showId',type=int)
            if not sid or sid<=0: abort(400)
            entries=[]
            for b in query('SELECT id FROM boards'):
                idx=b['id']
                entries.extend(dict(r,bid=idx) for r in care.enrich(query,idx,inventory(idx)) if r['showId']==sid)
        if not entries:
            abort(404)
        return Response(zip_stream(bid,entries), mimetype="application/zip", headers={
            "Content-Disposition": f'attachment; filename="Eos-{bid}.zip"',
            "X-Accel-Buffering": "no",
        })
    key = Path(request.args.get("path",""))
    version = request.args.get("version","")
    if not key.name or key.is_absolute() or ".." in key.parts or not re.fullmatch(r"\d+-\d+",version):
        abort(404)
    folder = base / str(bid) / key / version
    file = folder/"files"/key.name
    if not file.resolve().is_relative_to((base/str(bid)).resolve()) or not file.is_file() or not (folder/".sha256sum").is_file():
        abort(404)
    return send_file(file,as_attachment=True,mimetype="application/octet-stream")


from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer

events = {}


def trigger(address, *args):
    if args and args != (1,):
        return
    if not re.fullmatch(r"/backup/[a-zA-Z0-9_-]{1,40}",address):
        return
    for row in query("SELECT id FROM boards WHERE osc=1 AND coalesce(alias,cast(id as text))=?", (address[8:],)):
        events.setdefault(row["id"],threading.Event()).set()


def worker(bid):
    previous = {}
    while True:
        now = int(time.time()//60)*60
        board = query("SELECT * FROM boards WHERE id=?", (bid,))[0]
        manual = events[bid].is_set()
        if not manual and (board["started"] >= now or board["slots"] == "[]" or next_run(json.loads(board["slots"]), now) != now):
            events[bid].wait(5)
            continue
        with deploy_lock:
            paused = updating()
            if not paused:
                if not query("UPDATE boards SET started=?,state='busy' WHERE id=? AND slots=? RETURNING id",
                             (now,bid,board["slots"])):
                    continue
                events[bid].clear()
        if paused:
            time.sleep(2)
            continue
        opts=care.options(query,bid)[0]
        errors = []
        cache = {}
        try:
            care.feedback(board,opts,'busy')
            if not manual and opts['macro']: save_first(board,opts)
            host = board["host"]
            smbclient.register_session(host,username=board["user"],password=board["password"],
                                       connection_timeout=15,connection_cache=cache)
            from functools import partial
            from types import SimpleNamespace
            fs = SimpleNamespace(**{k:partial(getattr(smbclient,k),connection_cache=cache)
                                    for k in ("listdir","stat","open_file")})
            previous = scan(fs,rf"\\{host}\ShowArchive",base/str(bid),previous,errors=errors)
            report=care.audit(query,bid,base,inventory)
            state = "partial" if errors or report['bad'] or not report['mirrorOK'] else "ok"
        except Exception:
            logging.exception("Scan failed for board %s",bid)
            state = "error"
        finally:
            smbclient.reset_connection_cache(connection_cache=cache,fail_on_error=False)
        with deploy_lock:
            finish_job(bid, state, previous)
            events[bid].clear()
            query("""UPDATE boards SET state=?,success=CASE WHEN ?='ok' THEN ? ELSE success END
                     WHERE id=?""",(state,state,time.time(),bid))
        care.feedback(query("SELECT * FROM boards WHERE id=?",(bid,))[0],opts,state)


def schedule():
    threads = {}
    while True:
        for row in query("SELECT id FROM boards"):
            bid = row["id"]
            if bid not in threads or not threads[bid].is_alive():
                events.setdefault(bid,threading.Event())
                threads[bid] = threading.Thread(target=worker,args=(bid,),daemon=True)
                threads[bid].start()
        time.sleep(3)


if __name__ == "__main__":
    init()
    threading.Thread(target=schedule,daemon=True).start()
    threading.Thread(target=monitor,daemon=True).start()
    serve(app,host=os.getenv("EOS_LISTEN","0.0.0.0"),port=8787)
