"""Jibo Avatar bridge: the Windows half, for a Sapphire that runs inside WSL (v1 code, unchanged since 2026-12-09).

WSL (NAT networking) shows its ports to Windows on localhost only, and its
broadcasts never reach the house network, so a Jibo can neither hear the hub's
beacon nor reach it. This runs on WINDOWS (started by the plugin through WSL
interop; Python standard library only) and:

  * sends the beacon on every Windows IPv4 network: {"sapphirebody": 1, "port": 8798}
  * accepts Jibo's connections on 0.0.0.0:8798 and pipes each one, byte for
    byte, to 127.0.0.1:8797 (WSL's localhost relay -> the hub inside WSL).
    The first line it sends inward is "JIBOBRIDGE <robot ip>" so the hub knows
    the robot's real address.
  * exits by itself when the hub has been unreachable for 30 s (Sapphire stopped),
    or at once when another bridge already holds the port.

    py bridge.py [--listen 8798] [--hub 8797]
"""
import json
import socket
import sys
import threading
import time

LISTEN = 8798            # was 8796: Jibo's own AI server (llama-server) has that port since 2026-12-14
HUB = 8797
BEACON_PORT = 47474
GIVE_UP_S = 30


def local_ipv4():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(('127.', '169.254.', '172.'))]   # 172.x: WSL/Hyper-V switches


def beacon(stop):
    msg = json.dumps({'sapphirebody': 1, 'port': LISTEN, 'via': 'bridge'}).encode()
    while not stop.is_set():
        for ip in local_ipv4():
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((ip, 0))
                s.sendto(msg, (ip.rsplit('.', 1)[0] + '.255', BEACON_PORT))
                s.close()
            except OSError:
                pass
        stop.wait(2.0)


def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            s.close()
        except OSError:
            pass


def serve(conn, addr):
    try:
        up = socket.create_connection(('127.0.0.1', HUB), timeout=5)
    except OSError:
        conn.close()
        return
    up.settimeout(None)
    for s in (conn, up):
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    up.sendall(f'JIBOBRIDGE {addr[0]}\n'.encode())
    threading.Thread(target=pipe, args=(conn, up), daemon=True).start()
    threading.Thread(target=pipe, args=(up, conn), daemon=True).start()


def hub_alive():
    try:
        socket.create_connection(('127.0.0.1', HUB), timeout=2).close()
        return True
    except OSError:
        return False


def main():
    global LISTEN, HUB
    args = sys.argv[1:]
    if '--listen' in args:
        LISTEN = int(args[args.index('--listen') + 1])
    if '--hub' in args:
        HUB = int(args[args.index('--hub') + 1])
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(('0.0.0.0', LISTEN))      # no SO_REUSEADDR: a second bridge must fail here and leave
    except OSError:
        print('bridge already running', flush=True)
        return
    srv.listen(16)
    stop = threading.Event()
    threading.Thread(target=beacon, args=(stop,), daemon=True).start()

    def accept():
        while not stop.is_set():
            try:
                conn, addr = srv.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(conn, addr), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    print(f'bridge on {LISTEN} -> 127.0.0.1:{HUB}, beacon on {local_ipv4()}', flush=True)
    missing_since = None
    while True:
        time.sleep(5)
        if hub_alive():
            missing_since = None
        elif missing_since is None:
            missing_since = time.time()
        elif time.time() - missing_since > GIVE_UP_S:
            break
    stop.set()
    srv.close()


if __name__ == '__main__':
    main()
