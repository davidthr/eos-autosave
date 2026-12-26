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
