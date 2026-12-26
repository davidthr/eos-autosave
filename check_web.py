import server as s
from pythonosc.udp_client import SimpleUDPClient
import tempfile
sandbox = tempfile.TemporaryDirectory()
s.data = s.Path(sandbox.name)
s.base = s.data / "backups"
s.init()
client=s.app.test_client()
for i,slots in enumerate(([0,1380],[]),1):
    r=client.post('/boards',headers={'X-Eos':'1'},json=dict(host=f'10.0.0.{i}',name='Test',user='test',password='pw',slots=slots))
    assert r.status_code==204,r.data
rows=client.get('/boards').json
assert len(rows)==2 and rows[1]['next'] is None and 'password' not in rows[0]
assert s.next_run([0],345660)==345600+604800
d=s.Dispatcher()
d.map('/backup/*',s.trigger)
osc=s.BlockingOSCUDPServer(('127.0.0.1',0),d)
osc.timeout=1
s.events[1]=s.threading.Event()
for n in (0,1):
    SimpleUDPClient(*osc.server_address).send_message('/backup/1',n)
    osc.handle_request()
    assert s.events[1].is_set()==bool(n)
p=s.base/'1/test.esf3d/123-3'
(p/'files').mkdir(parents=True)
(p/'.sha256sum').touch()
(p/'files/test.esf3d').write_bytes(b'abc')
assert len(client.get('/versions/1').json)==1
assert client.get('/download/1?path=test.esf3d&version=123-3').data==b'abc'
print("OK")

def save_board(**changes):
    board = dict(host='10.0.0.3', name='Eos', slots=[])
    board.update(changes)
    assert client.post('/boards',headers={'X-Eos':'1'},json=board).status_code == 204
    return s.query('SELECT user,password FROM boards WHERE id=3')[0]

assert save_board(password='') == dict(user='EOS',password='')
assert save_board(id=3,user='Custom',password='pw')['password']=='pw'
assert save_board(id=3,user='Custom',password='') == dict(user='Custom',password='pw')
assert save_board(id=3,clearPassword=True)['password']==''
print('Credentials OK')
s.events[3]=s.threading.Event()
save_board(id=3,alias='salur',osc=False)
s.trigger('/backup/salur',1)
assert not s.events[3].is_set()
save_board(id=3,alias='salur',osc=True)
s.trigger('/backup/3',1)
assert not s.events[3].is_set()
s.trigger('/backup/salur',1)
assert s.events[3].is_set()
print('OSC OK')
headers={'X-Eos':'1'}
assert client.post('/osc',headers=headers,json={'port':65536}).status_code==400
assert client.post('/osc',headers=headers,json={'port':9010}).json['port']==9010
s.events[3].clear()
from pythonosc.osc_message_builder import OscMessageBuilder
msg=OscMessageBuilder(address='/backup/salur')
msg.add_arg(1)
client.post('/packet',headers=headers,data=msg.build().dgram)
assert s.events[3].is_set()

from unittest.mock import patch
s.revision = 'a'*40
target = 'b'*40
with patch.object(s,'github',side_effect=[{'sha':target},{'status':'ahead'}]):
    assert client.get('/version').json['state']=='ahead'
assert client.post('/update',json={'sha':target}).status_code==403
def agent(failed=False):
    return client.post('/_deploy',json={'failed':failed},headers=headers).json
assert not agent()['target']
assert client.post('/update',json={'sha':'wrong'},headers=headers).status_code==409
assert client.post('/update',json={'sha':target},headers=headers).status_code==202
s.query("UPDATE boards SET state='busy'")
assert not agent()['target']
s.query("UPDATE boards SET state='ok'")
assert agent()['target']==target
assert not agent(True)['target']
assert client.get('/version?status').json['failed']
print("Update OK")
assert client.post('/run/1').status_code==403
s.events[1].clear()
assert client.post('/run/1',headers=headers).status_code==202
assert s.events[1].is_set()
assert client.post('/run/999',headers=headers).status_code==404

import io
import zipfile
from pathlib import Path
job=s.jobs[1]['token']
s.finish_job(1,'ok',{Path('Æfing.esf3d'):(3,123),Path('notes.pdf'):(9,456)})
result=client.get('/boards').json[0]['job']
assert result==dict(token=job,state='ok',file=dict(path='Æfing.esf3d',version='123-3'))
assert client.post('/run/1',headers=headers).status_code==202
assert client.post('/run/1',headers=headers).status_code==409
s.finish_job(1,'partial',{Path('old.esf3d'):(3,123)})
assert 'file' not in s.jobs[1]
p=s.base/'1/test.esf3d/124-3'
(p/'files').mkdir(parents=True)
(p/'.sha256sum').touch()
(p/'files/test.esf3d').write_bytes(b'def')
r=client.get('/download/1?archive=all')
assert r.mimetype=='application/zip'
with zipfile.ZipFile(io.BytesIO(r.data)) as z:
    assert z.read('123-3/test.esf3d')==b'abc'
    assert z.read('124-3/test.esf3d')==b'def'
assert client.get('/download/2?archive=all').status_code==404
assert client.get('/versions/1').json[0]['version']=='124-3'
print('ZIP and scan receipts OK')

# New archive workflows use isolated disk data and no live console.
import hashlib, os, time, care
payload=dict(action='settings',prune=True,days=7,daily=30,macro=29)
assert client.post('/care/2',json=payload,headers=headers).status_code==400
assert client.post('/care/2',json=dict(payload,confirm=True),headers=headers).status_code==200
assert client.get('/care-ui.js').status_code==200
assert client.get('/push').json['key']==client.get('/push').json['key']
assert client.post('/push',json=dict(subscription=dict(endpoint='https://localhost/')),headers=headers).status_code==400
care.MIRROR=s.data/'testmirror'
care.MIRROR.mkdir()
(care.MIRROR/'.eos-mirror').touch()
assert client.post('/care/2',json=dict(payload,mirror=True,confirm=True),headers=headers).status_code==200
for n in range(1,5):
    path=s.base/'2/demo.esf3d'/f'{n}-3'
    (path/'files').mkdir(parents=True)
    (path/'files/demo.esf3d').write_bytes(b'abc')
    marker=path/'.sha256sum'
    marker.write_text(hashlib.sha256(b'abc').hexdigest()+'  files/demo.esf3d\n')
    then=time.time()-(50-n)*86400
    os.utime(marker,(then,then))
mark=dict(action='mark',path='demo.esf3d',version='1-3',showId=47,link=True,pinned=True,label='Frumsýning',note='OK')
assert client.post('/care/2',json=mark,headers=headers).status_code==200
assert client.get('/versions/2').json[0]['showId']==47
with client.get('/download/0?archive=all&showId=47') as resp:
    with zipfile.ZipFile(io.BytesIO(resp.data)) as z:
        assert len(z.namelist())==4
        assert z.read('board-2/1-3/demo.esf3d')==b'abc'
        assert care.audit(s.query,2,s.base,s.inventory,True)['removed']==0
bad=s.base/'2/demo.esf3d/2-3/files/demo.esf3d'
bad.unlink()
assert care.audit(s.query,2,s.base,s.inventory,True)['bad']==1
assert len(s.inventory(2))==3
bad.write_bytes(b'bad')
assert care.audit(s.query,2,s.base,s.inventory,True)['bad']==1
assert len(s.inventory(2))==4
bad.write_bytes(b'abc')
assert care.audit(s.query,2,s.base,s.inventory,True)['removed']==2
assert [v['version'] for v in s.inventory(2)]==['4-3','1-3']
assert len(list(care.MIRROR.rglob('.sha256sum')))==4
s.events[2]=s.threading.Event()
def signal(op,source):
    msg=OscMessageBuilder(address='/'+op+'/2')
    msg.add_arg(1)
    return client.post('/packet',data=msg.build().dgram,headers={**headers,'X-Osc-Source':source})
assert signal('autosave','10.0.0.1').status_code==403
assert not s.events[2].is_set()
assert signal('autosave','10.0.0.2').status_code==200 and s.events[2].is_set()
s.events[2].clear()
board=s.query("SELECT * FROM boards WHERE id=2")[0]
opts=care.options(s.query,2)[0]
with patch('pythonosc.udp_client.SimpleUDPClient') as transport:
    sender=transport.return_value.__enter__.return_value.send_message
    sender.side_effect=lambda *args:signal('saved','10.0.0.2')
    s.save_first(board,opts)
    sender.assert_called_once_with('/eos/macro/fire',29)
    assert not s.events[2].is_set()
    sender.side_effect=None
    care.feedback(board,dict(opts,feedback='10.0.0.9'),'ok')
    assert sender.call_args_list[-2].args==('/autosave/status/2',2)
print('Retention, protection, corruption, NAS, OSC, Web Push key and show ZIP OK')

# Verify a signed, encrypted push request without delivering anything.
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import base64,alerts
enc=lambda raw:base64.urlsafe_b64encode(raw).rstrip(b'=').decode()
sub={'endpoint':'https://fcm.googleapis.com/fcm/send/test','keys':dict(auth=enc(os.urandom(16)),p256dh=enc(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)))}
assert client.post('/push',json={'subscription':sub,'contact':'admin@example.org'},headers=headers).status_code==200
with patch('requests.sessions.Session.request') as post:
    post.return_value.status_code=201
    alerts.send(s.query,s.data,dict(board='test',alerts=['disk']))
    assert post.called, 'push request missing'
assert client.post('/push',json={'subscription':sub,'remove':True},headers=headers).status_code==200
assert not s.query('SELECT * FROM subscriptions')
print('Encrypted push request OK')
