"""UDP listener for macOS and Linux. Only forward OSC backup messages to localhost."""
import http.client
import ipaddress
import json
import select
import socket
import subprocess
import time
import sys


def post(path, data, source=""):
    conn = http.client.HTTPConnection("127.0.0.1",8787,timeout=2)
    try:
        conn.request("POST",path,data,{"X-Eos":"1","X-Osc-Source":source,"Content-Type":"application/octet-stream"})
        res = conn.getresponse()
        if res.status != 200:
            raise OSError(res.status)
        return json.loads(res.read())
    finally:
        conn.close()


def interface():
    if sys.platform.startswith("linux"):
        info = json.loads(subprocess.check_output(
            ["ip","-j","-4","addr","show","dev","eth0"]))
        for iface in info:
            for addr in iface["addr_info"]:
                ip = ipaddress.IPv4Address(addr["local"])
                if ip.is_private and not ip.is_link_local:
                    return str(ip), ipaddress.ip_network((ip,addr["prefixlen"]),strict=False)
        return "",None
    output = subprocess.check_output(["/sbin/ifconfig","en0"],text=True)
    for line in output.splitlines():
        fields = line.split()
        if fields and fields[0]=="inet":
            addr = ipaddress.IPv4Address(fields[1])
            if addr.is_private and not addr.is_link_local:
                mask = int(fields[3],16).bit_count()
                return str(addr),ipaddress.ip_network((addr,mask),strict=False)
    return "",None


def bind(host,port):
    sockets = []
    try:
        for addr in (["127.0.0.1",host] if host else ["127.0.0.1"]):
            sock = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
            sockets.append(sock)
            sock.bind((addr,port))
        return sockets
    except OSError:
        for sock in sockets:
            sock.close()
        raise


def main():
    sockets = []
    active = ("",0)
    network = None
    error = ""
    while True:
        try:
            host,net = interface()
            status = dict(host=active[0],active=active[1],error=error)
            cfg = post("/bridge",json.dumps(status).encode())
            desired = (host,cfg["port"])
            if desired != active:
                try:
                    new = bind(*desired) if desired[1]!=active[1] else sockets[:1]+(
                        [bind_lan(host,desired[1])] if host else [])
                except OSError:
                    error = "Ekki tókst að opna portið. Athugaðu hvort það sé í notkun."
                else:
                    for sock in sockets:
                        if sock not in new:
                            sock.close()
                    sockets,active,network,error = new,desired,net,""
            else:
                error = ""
            end = time.monotonic()+2
            while sockets and time.monotonic()<end:
                for sock in select.select(sockets,[],[],max(0,end-time.monotonic()))[0]:
                    packet,(src,_) = sock.recvfrom(1024)
                    if packet.startswith((b"/autosave/",b"/saved/")):
                        alias=packet.split(b"\0",1)[0].split(b"/")[-1].decode("ascii",errors="ignore")
                        if cfg.get("boards",{}).get(alias)==src:
                            post("/packet",packet,src)
                        continue
                    if sock is sockets[0]:
                        if src!="127.0.0.1":
                            continue
                    elif not network or ipaddress.ip_address(src) not in network or (cfg["sender"] and src!=cfg["sender"]):
                        continue
                    if packet.startswith(b"/backup/"):
                        post("/packet",packet)
            if not sockets:
                time.sleep(2)
        except (OSError,subprocess.SubprocessError,ValueError,http.client.HTTPException,KeyError):
            for sock in sockets:
                sock.close()
            sockets,active = [],("",0)
            time.sleep(3)


def bind_lan(host,port):
    sock = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    sock.bind((host,port))
    return sock


if __name__=="__main__":
    main()
