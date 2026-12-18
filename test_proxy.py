"""Regression tests for the release binary, with an in-memory VPN endpoint."""
import os
import socket
import struct
import subprocess
import time
from pathlib import Path


def checksum(data):
    total = sum(x[0] for x in struct.iter_unpack('!H', data))
    while total >> 16:
        total = (total >> 16) + (total & 65535)
    return struct.pack('!H', 65535 - total)


def syn_ack(syn):
    # Complete only the handshake emitted by the local lwIP stack on the socketpair.
    src, dst = syn[16:20], syn[12:16]
    port, service, seq = struct.unpack_from('!HHI', syn, 20)
    ip = struct.pack('!BBHHHBBH', 0x45, 0, 40, 1, 0, 64, 6, 0) + src + dst
    tcp = struct.pack('!HHIIHHHH', service, port, 1, (seq+1) & 0xffffffff, 0x5012, 32768, 0, 0)
    pseudo = src + dst + struct.pack('!HH', 6, len(tcp))
    return ip[:10] + checksum(ip) + ip[12:] + tcp[:16] + checksum(pseudo + tcp) + tcp[18:]


def test_proxy():
    root = Path('/tmp/labvpn-%d' % os.getuid())
    root.mkdir(0o700)
    path = str(root / 'ssh.sock')
    vpn, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    vpn.settimeout(3)
    proc = subprocess.Popen(['./labvpn-unix', '-D', '1'], pass_fds=[child.fileno()],
                            env=dict(os.environ, VPNFD=str(child.fileno()),
                                     INTERNAL_IP4_ADDRESS='192.0.2.2', INTERNAL_IP4_MTU='1350',
                                     INTERNAL_IP4_DNS='192.0.2.1'))
    child.close()

    def count():
        assert proc.poll() is None
        return len(os.listdir('/proc/%d/fd' % proc.pid))

    def request(addr):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(20)
        s.connect(path)
        s.sendall(bytes([5, 1, 0]))
        assert s.recv(2) == bytes([5, 0])
        s.sendall(bytes([5, 1, 0]) + addr + bytes([0, 22]))
        return s

    try:
        for _ in range(100):
            if Path(path).is_socket():
                break
            time.sleep(.03)
        baseline = count()
        for cancel in (True, False):
            with request(bytes([1, 192, 0, 2, 10])) as client:
                syn = vpn.recv(4096)
                assert syn[9] == 6 and syn[33] == 2
                if cancel:
                    client.close()
                vpn.send(syn_ack(syn))
                if cancel:
                    assert vpn.recv(4096)[33] & 1  # FIN, even when local SSH has gone
                else:
                    assert client.recv(10)[:2] == bytes([5, 0])
        print('PASS: late connect after cancellation, then another successful connection')
        for batch in range(2):
            clients = []
            for i in range(5):
                host = ('lab%d.example.org' % (batch * 5 + i)).encode()
                clients.append(request(bytes([3, len(host)]) + host))
            for client in clients:
                with client:
                    assert client.recv(10)[:2] == bytes([5, 4])
            time.sleep(.1)
            assert count() == baseline, (baseline, count())
        print('PASS: ten DNS failures, descriptor count stable at', baseline)
    finally:
        proc.terminate()
        proc.wait(timeout=3)
        vpn.close()


if __name__ == '__main__':
    assert Path('/.dockerenv').is_file()
    test_proxy()
