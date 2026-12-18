"""Offline integration test in a disposable, network-disabled Linux container."""
import os
import pwd
import socket
import stat
import subprocess as sp
import sys
import time
from pathlib import Path

assert Path('/.dockerenv').is_file() and os.getuid() == 0
sp.run(['adduser', '-D', 'tester'], check=True)
user = pwd.getpwnam('tester')
uid = user.pw_uid
home = Path(user.pw_dir)
folder = Path('/tmp/labvpn-%d' % uid)
sock = folder / 'ssh.sock'
config = home / '.ssh/config'
env = dict(os.environ, HOME=str(home), USER='tester', LOGNAME='tester', TERM='xterm',
           PATH=str(home / '.local/bin') + ':/mock:' + os.environ['PATH'])


def run(*args, check=True):
    return sp.run(args, user=uid, group=user.pw_gid, extra_groups=[], env=env, cwd=home,
                  stdin=sp.DEVNULL, stdout=sp.PIPE, text=True, check=check, timeout=12).stdout


def wait_for(predicate):
    for _ in range(100):
        if predicate():
            return
        time.sleep(.1)
    print(run('tmux','capture-pane','-pt','check:vpn',check=False))
    raise AssertionError('timeout')


def uses_vpn(host):
    return 'labvpn-ssh connect ' in run('ssh', '-G', '-T', host)


# The test double owns the other end of the datagram socket, in place of a VPN gateway.
Path('/mock').mkdir()
fake = Path('/mock/openconnect')
fake.write_text(r"""#!/usr/bin/env python3
import sys, os, shlex, socket, subprocess, signal
assert '--no-external-auth' in sys.argv
if '--authenticate' in sys.argv:
    import termios, time
    assert '--script-tun' not in sys.argv and os.isatty(0)
    def prompt(label, answer):
        tty = termios.tcgetattr(0)
        hidden = termios.tcgetattr(0)
        hidden[3] &= ~termios.ECHO
        try:
            os.write(2, label[:3])
            time.sleep(.04)
            os.write(2, label[3:])
            termios.tcsetattr(0, termios.TCSANOW, hidden)
            assert sys.stdin.readline().strip() == answer
        finally:
            termios.tcsetattr(0, termios.TCSANOW, tty)
            os.write(2, b'\n')
    if os.getenv('MOCK_FAIL') == 'auth':
        sys.exit(1)
    if not os.getenv('MOCK_FAIL'):
        print('Please enter your username and password.', file=sys.stderr)
        prompt(b'Password:', 'dummy-input')
        print('Choose a secondary factor from test options', file=sys.stderr)
        prompt(b'Response: ', 'dummy-option')
    print("COOKIE='mock-session=local'\nCONNECT_URL='https://su-vpn-test.stanford.edu/'")
    print("FINGERPRINT='pin-sha256:example'\nRESOLVE='su-vpn-test.stanford.edu:192.0.2.3'")
    sys.exit(0)
if '--cookie-on-stdin' in sys.argv:
    assert not os.isatty(0) and sys.stdin.read() == 'mock-session=local\n'
    assert '--non-inter' in sys.argv and '--servercert=pin-sha256:example' in sys.argv
    assert '--resolve=su-vpn-test.stanford.edu:192.0.2.3' in sys.argv
    assert sys.argv[-1] == 'https://su-vpn-test.stanford.edu/'
    assert 'mock-session' not in str(sys.argv) + str(os.environ)
    if os.getenv('MOCK_FAIL') == 'tunnel':
        sys.exit(1)
assert '--script-tun' in sys.argv
assert '--authgroup=Stanford' in sys.argv and '--user=tester' in sys.argv
assert '--reconnect-timeout=3600' in sys.argv
argv = shlex.split(next(a[len('--script='):] for a in sys.argv if a.startswith('--script=')))
left,right=socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
env=dict(os.environ,VPNFD=str(right.fileno()),INTERNAL_IP4_ADDRESS='192.0.2.2',
         INTERNAL_IP4_MTU='1350', INTERNAL_IP4_DNS='192.0.2.1')
p=subprocess.Popen(argv,env=env,pass_fds=[right.fileno()])
right.close()
signal.signal(signal.SIGINT,lambda *_:sys.exit(0))
signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
try:
    with open(os.path.expanduser('~/targets'),'w',buffering=1) as log:
        while True:
            pkt=left.recv(4096)
            if not pkt:  # ocproxy sends zero-byte keepalives
                continue
            if pkt[9]==6:
                print(socket.inet_ntoa(pkt[16:20]),int.from_bytes(pkt[22:24],'big'),file=log)
            elif pkt[9]==17 and b'example' in pkt:
                print('dns',socket.inet_ntoa(pkt[16:20]),file=log)
finally:
    p.terminate()
    p.wait()
""")
fake.chmod(0o755)
original = 'Host testalias\n    HostName 192.0.2.20\n    Port 2222\n    User alice\n'
original += """Host custom
    ProxyCommand /bin/echo custom
Host jump
    ProxyJump bastion.example.org
"""
run('mkdir','-m','700',str(config.parent))
config.write_text(original)
os.chown(config,uid,user.pw_gid)
config.chmod(0o600)
run('python3','/work/install.py')
run('python3','/work/install.py')
assert config.read_text().count('BEGIN labvpn') == 1
assert 'test -S ' + str(sock) + ' ' in config.read_text()
assert '%i' not in config.read_text()
print('PASS: literal installing UID in the socket path for older OpenSSH')
assert run('labvpn', '--version').strip() == 'labvpn ' + Path('VERSION').read_text().strip()
assert not uses_vpn('testalias')


def pane():
    return run('tmux','capture-pane','-pt','check:vpn')


def enter(text):
    run('tmux','send-keys','-t','check:vpn',text,'Enter')


run('tmux','new-session','-d','-s','check','-n','vpn',
    'labvpn up && labvpn status && touch returned; sleep 60')
try:
    wait_for(lambda: 'Please Input SUNET ID Password:' in pane())
    assert 'BUSY' in run('labvpn','status',check=False)
    assert not (home/'returned').exists()
    enter('dummy-input')
    wait_for(lambda: 'Choose MFA Response:' in pane())
    assert 'Choose a secondary factor' in pane()
    enter('dummy-option')
    wait_for(lambda: (home/'returned').exists())
    assert sock.is_socket() and 'SSH proxy active in background' in pane()
    assert not any(secret in pane() for secret in ('mock-session','dummy-input','dummy-option'))
    assert 'READY' in run('labvpn','status') and '\033' not in run('labvpn','status')
    colored = run('tmux','capture-pane','-ept','check:vpn')
    assert '\033[' in colored and '32mREADY' in colored, colored
    assert (folder/'control.sock').is_socket()
    assert not ((folder/'control.sock').stat().st_mode & 0o077)
    print('PASS: hidden split prompts, background returns after ready, color on tty, clean pipes')
    assert stat.S_IMODE(folder.stat().st_mode)==0o700 and sock.stat().st_mode & 0o077==0
    assert len(Path('/proc/net/tcp').read_text().strip().splitlines())==1
    print('PASS: normal user, private Unix socket, no TCP listener')
    assert uses_vpn('testalias') and uses_vpn('host.example.org')
    for host in ('shared-gpu.stanford.edu','shiny-lab.example.net','shop-lnxy','shab-xxnyy'):
        assert uses_vpn(host),host
    assert 'proxyjump bastion.example.org' in run('ssh','-G','-T','jump')
    custom = run('ssh','-G','-T','custom')
    assert 'proxycommand /bin/echo custom' in custom and 'proxyusefdpass no' in custom
    run('ln','-s','/bin/false',str(home/'.local/bin/python3'))
    try:
        assert uses_vpn('lab.example.org')
    finally:
        (home/'.local/bin/python3').unlink()
    print('PASS: existing ProxyCommand and ProxyJump, exact host matching, unusable venv Python')
    for host in ('::1','sherlock','localhost','sh04-04n05', '127.0.0.1','login.sherlock.stanford.edu','sh04-ln08','sh04-01n01'):
        assert not uses_vpn(host),host
    print('PASS: native ssh activated only while up, local and cluster paths unchanged')
    probe='import socket; s=socket.socket(socket.AF_UNIX); s.connect("'+str(sock)+'"); print(s.recv(1))'
    def other():
        return sp.run([sys.executable,'-c',probe],capture_output=True,user=65534,group=65534,extra_groups=[],timeout=3)
    assert b'Permission denied' in other().stderr
    folder.chmod(0o711)
    sock.chmod(0o777)
    attempt = other()
    assert attempt.stdout.strip()==b"b''", (attempt.stdout,attempt.stderr)
    (folder/'control.sock').chmod(0o777)
    probe = ('import socket; s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM); '
             's.sendto(b"down", "' + str(folder/'control.sock') + '")')
    assert other().returncode == 0
    (folder/'control.sock').chmod(0o700)
    folder.chmod(0o700)
    sock.chmod(0o700)
    print('PASS: independent filesystem and peer UID checks')
    for i,target in enumerate(('a@192.0.2.10','testalias','-p 2200 b@192.0.2.30','lab.example.org')):
        run('tmux','new-window','-d','-t','check:','-n','ssh%d'%i,'ssh -T '+target+'; sleep 5')
    wanted={'192.0.2.10 22','192.0.2.20 2222','192.0.2.30 2200','dns 192.0.2.1'}
    wait_for(lambda: wanted.issubset((home/'targets').read_text().splitlines()))
    print('PASS: four independent tmux windows, raw ssh, alias, custom port, VPN-side DNS')
    run('tmux','kill-window','-t','check:vpn')
    assert uses_vpn('testalias')
    assert 'OFFLINE' in run('labvpn','down')
    assert not sock.exists() and not (folder/'control.sock').exists()
    assert not uses_vpn('testalias')
    assert 'OFFLINE' in run('labvpn','down')
    print('PASS: survives closing the launch window, down cleans up and is idempotent')
    run('tmux','new-window','-d','-t','check:','-n','vpn','labvpn up --foreground; sleep 3')
    wait_for(sock.is_socket)
    run('tmux','send-keys','-t','check:vpn','C-c')
    wait_for(lambda: not sock.exists())
    assert not uses_vpn('testalias')
    print('PASS: Ctrl-C returns ssh to original routing')
    run('tmux','new-window','-d','-t','check:','-n','failed',
        'export NO_COLOR=1; MOCK_FAIL=auth labvpn up || echo Login-failed; '
        'MOCK_FAIL=tunnel labvpn up || echo Tunnel-failed; labvpn status; touch failed; sleep 10')
    wait_for(lambda: (home/'failed').exists())
    failed = run('tmux','capture-pane','-ept','check:failed')
    assert 'Login-failed' in failed and 'Tunnel-failed' in failed
    assert 'READY' not in failed and 'OFFLINE' in failed and '\033' not in failed, failed
    assert not sock.exists() and not (folder/'control.sock').exists()
    print('PASS: login and tunnel failures release the lock, no false READY, NO_COLOR')
finally:
    run('tmux','kill-server',check=False)
# Simulate a successful CONNECT, then check the SSH banner through the relay.
# Run the simulated helper as the same unprivileged user as ssh.
probe = r'''
import fcntl, os, socket, struct, subprocess as sp
base='/tmp/labvpn-%d/'%os.getuid()
def exactly(s,n):
    data=s.recv(n,socket.MSG_WAITALL)
    assert len(data)==n
    return data
with open(base+'lock','a') as lock, socket.socket(socket.AF_UNIX) as listener:
    fcntl.flock(lock,fcntl.LOCK_EX)
    listener.bind(base+'ssh.sock')
    listener.listen()
    listener.settimeout(6)
    proc=sp.Popen(['ssh','-T','-p','2222','tester@lab.example.org'],stdin=sp.DEVNULL,stderr=sp.PIPE)
    try:
        with listener.accept()[0] as client:
            client.settimeout(6)
            assert exactly(client,3)==bytes([5,1,0])
            client.sendall(bytes([5,0]))
            assert exactly(client,5)==bytes([5,1,0,3,15])
            assert exactly(client,17)==b'lab.example.org'+struct.pack('!H',2222)
            client.sendall(bytes([5,0,0,1])+bytes(6))
            assert client.recv(256).startswith(b'SSH-2.0-OpenSSH')
    finally:
        proc.terminate()
        proc.wait()
        lock.close()
        assert 'labvpn-ssh connect' not in sp.check_output(['ssh','-T','-G','lab.example.org'],text=True)
        os.unlink(base+'ssh.sock')
'''
run(sys.executable,'-c',probe)
print('PASS: SSH client writes its banner through the negotiated socket')
run('python3',str(home/'.local/opt/labvpn-v2/install.py'),'--remove')
assert config.read_text()==original
print('PASS: stale socket ignored, idempotent install, config restored')
from test_proxy import test_proxy
test_proxy()
sp.run([sys.executable, '-Bu', '/work/test_update.py'], user=uid, group=user.pw_gid,
       extra_groups=[], env=env, cwd=home, check=True, timeout=60)
