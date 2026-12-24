"""Offline R3 integration. Does not require an account or a real proxy."""
import json
import os
from pathlib import Path
import runpy
import shutil
import socketserver
import ipaddress
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
r3 = runpy.run_path(str(ROOT/'system/preferences.py'))
agy = runpy.run_path(str(ROOT/'tool/antigravity/menu.py'))


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class Endpoint(socketserver.BaseRequestHandler):
    def handle(self):
        recv = r3['recv']
        sock = self.request
        sock.settimeout(2)
        first = recv(sock,3)
        if first == b'CON' and 'http' in self.server.protocols:
            if not recv(sock,5) == b'NECT ':
                return
            sock.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
        elif first == b'\x05\x01\x00' and 'socks5' in self.server.protocols:
            sock.sendall(b'\x05\x00')
            msg = recv(sock,5)
            if msg[:4] == b'\x05\x01\x00\x03' and recv(sock,msg[4]+2).endswith(b'\x01\xbb'):
                sock.sendall(b'\x05\x00\x00\x01'+bytes(6))


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name in ('config','system'):
            shutil.copytree(ROOT/name, self.root/name)
        for name in ('work','antigravity/home'):
            (self.root/name).mkdir(parents=True)
        self.google = agy['Session'](self.root,self.root/'antigravity/home',self.root/'work')

    def test_login_specific_model_and_effort_choices(self):
        cfg = self.root / 'config/codex.toml'
        original = cfg.read_text(encoding='utf8')
        defaults = r3['load']('codex', self.root)
        self.assertEqual(defaults['browser'], dict(model='ask', effort='ask'))
        for group, other in [('api', 'account_json'), ('account_json', 'api')]:
            with self.subTest(group=group):
                before, after = original.split('[' + group + ']', 1)
                prefix = before + '[' + group + ']'
                def write(data):
                    cfg.write_text(prefix + data, encoding='utf8')
                write(after.replace('effort = ""', 'effort = "ask"', 1))
                with self.assertRaisesRegex(ValueError, group + r'\.effort'):
                    r3['load']('codex', self.root)
                choose = after.replace('model = "' + defaults[group]['model'] + '"', 'model = "ask"', 1)
                write(choose)
                with self.assertRaisesRegex(ValueError, 'model'):
                    r3['load']('codex', self.root)
                write(choose.replace('models = []', 'models = ["custom"]', 1)
                      .replace('effort = ""', 'effort = "low"', 1))
                got = r3['load']('codex', self.root)
                self.assertEqual(got[group]['models'], ['custom'])
                self.assertEqual(got[group]['effort'], 'low')
                for unchanged in ('browser', other):
                    self.assertEqual(got[unchanged], defaults[unchanged])

    def test_endpoint_matrix(self):
        with Server(('127.0.0.1',0),Endpoint) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                port = srv.server_address[1]
                for choices in [[], ['http'], ['socks5'], ['http','socks5']]:
                    srv.protocols = choices
                    for provider in ['codex','antigravity']:
                        if not choices:
                            with self.assertRaises(ValueError):
                                r3['connect'](provider,port,self.root)
                            self.assertEqual(r3['load']('network',self.root)['proxy']['port'],0)
                            continue
                        got = r3['connect'](provider,port,self.root)
                        self.assertEqual(got['protocol'],choices[-1])
                        self.assertEqual(r3['load']('network',self.root)['proxy']['port'],port)
            finally:
                srv.shutdown()

    def test_proxy_deadline_is_consumed_across_socket_reads(self):
        class Drip(socketserver.BaseRequestHandler):
            def handle(peer):
                try:
                    peer.request.recv(1024)
                    for byte in b"HTTP/1.1 200 Later\r\n\r\n":
                        peer.request.sendall(bytes([byte]))
                        time.sleep(.08)
                except OSError:
                    pass
        with Server(("127.0.0.1", 0), Drip) as srv:
            worker = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            worker.start()
            try:
                begin = time.monotonic()
                with self.assertRaises(TimeoutError):
                    r3["probe"]("localhost", srv.server_address[1], "http", "fixture.invalid", .30)
                self.assertLess(time.monotonic() - begin, .85, "the configured total handshake budget was renewed")
            finally:
                srv.shutdown()

    def test_socks_connect_and_reply_share_one_deadline(self):
        class Slow(socketserver.BaseRequestHandler):
            def handle(peer):
                try:
                    if r3["recv"](peer.request, 3) != b"\x05\x01\x00":
                        return
                    time.sleep(.21)
                    peer.request.sendall(b"\x05\x00")
                    request = r3["recv"](peer.request, 5)
                    r3["recv"](peer.request, request[4] + 2)
                    time.sleep(.21)
                    peer.request.sendall(b"\x05\x00\x00\x01" + bytes(6))
                except OSError:
                    pass
        with Server(("127.0.0.1", 0), Slow) as srv:
            worker = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            worker.start()
            try:
                with self.assertRaises(TimeoutError):
                    r3["probe"]("127.0.0.1", srv.server_address[1], "socks5", "fixture.invalid", .36)
            finally:
                srv.shutdown()

    def test_http_status_and_complete_response_required(self):
        class Status(socketserver.BaseRequestHandler):
            def handle(peer):
                peer.request.recv(1024)
                peer.request.sendall(peer.server.answer)
        with Server(("127.0.0.1", 0), Status) as srv:
            worker = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            worker.start()
            try:
                for status, expected in (("2000 wrong", False), ("201 Other", False),
                                         ("200", True), ("200 Connection established", True)):
                    with self.subTest(status=status):
                        srv.answer = f"HTTP/1.1 {status}\r\n\r\n".encode()
                        self.assertEqual(r3["probe"]("127.0.0.1", srv.server_address[1],
                                                    "http", "fixture.invalid", 1), expected)
                srv.answer = b"HTTP/1.1 200 connection established\r\n"
                with self.assertRaises(OSError):
                    r3["probe"]("127.0.0.1", srv.server_address[1], "http", "fixture.invalid", 1)
            finally:
                srv.shutdown()

    def test_effective_provider_proxy_target_and_port(self):
        class Capture(socketserver.BaseRequestHandler):
            def handle(peer):
                sock, server = peer.request, peer.server
                sock.settimeout(2)
                recv = r3["recv"]
                try:
                    first = recv(sock,3)
                    if first == b"CON" and "http" in server.protocols:
                        request = first
                        while b"\r\n\r\n" not in request:
                            request += sock.recv(1024)
                        server.receipts.append(("http", request.split(b"\r\n",1)[0]))
                        sock.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                    elif first == b"\x05\x01\x00" and "socks5" in server.protocols:
                        sock.sendall(b"\x05\x00")
                        header = recv(sock,4)
                        length = recv(sock,1)[0] if header[3] == 3 else {1:4,4:16}[header[3]]
                        addr = recv(sock,length)
                        host = addr.decode("ascii") if header[3] == 3 else str(ipaddress.ip_address(addr))
                        remote_port = int.from_bytes(recv(sock,2),"big")
                        server.receipts.append(("socks5", host, remote_port))
                        sock.sendall(b"\x05\x00\x00\x01" + bytes(6))
                except OSError:
                    pass
        with Server(("127.0.0.1",0), Capture) as srv:
            srv.receipts=[]
            threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":.03},daemon=True).start()
            try:
                for protocols, target, target_port, expected in (
                    (["http"],"api.fixture.invalid",8443,("http", b"CONNECT api.fixture.invalid:8443 HTTP/1.1")),
                    (["socks5"],"api.fixture.invalid",9443,("socks5","api.fixture.invalid",9443)),
                    (["http","socks5"],"2001:db8::23",9443,("socks5","2001:db8::23",9443)),
                    (["http"],"2001:db8::23",8443,("http",b"CONNECT [2001:db8::23]:8443 HTTP/1.1"))):
                    srv.protocols, srv.receipts = protocols,[]
                    got=r3["connect"]("codex",srv.server_address[1],self.root,
                                      target_host=target,target_port=target_port)
                    self.assertEqual(srv.receipts,[expected])
                    self.assertEqual(got["protocol"],expected[0])
                    self.assertEqual(got["model_route"],"proxy-tunnel")
                saved=(self.root/"config/network.toml").read_bytes()
                srv.protocols=[]
                with self.assertRaises(ValueError):
                    r3["connect"]("codex",srv.server_address[1],self.root,
                                  target_host="unreachable.fixture.invalid",target_port=8443)
                self.assertEqual(saved,(self.root/"config/network.toml").read_bytes())
            finally:
                srv.shutdown()

    def test_explicit_local_model_route_does_not_tunnel_its_loopback(self):
        receipts=[]
        connected=threading.Event()
        class LocalModel(socketserver.BaseRequestHandler):
            def handle(peer):
                receipts.append("local-model-tcp")
                connected.set()
        class Proxy(socketserver.BaseRequestHandler):
            def handle(peer):
                sock=peer.request
                sock.settimeout(1)
                first=r3["recv"](sock,3)
                if first == b"\x05\x01\x00":
                    receipts.append("socks-greeting")
                    sock.sendall(b"\x05\x00")
                else:
                    request=first+sock.recv(4096)
                    receipts.append(request.split(b"\r\n",1)[0])
                    sock.sendall(b"HTTP/1.1 405 Method not allowed\r\n\r\n")
        with Server(("127.0.0.1",0),LocalModel) as model, Server(("127.0.0.1",0),Proxy) as proxy:
            for srv in (model,proxy):
                threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":.03},daemon=True).start()
            try:
                got=r3["connect"]("codex",proxy.server_address[1],self.root,
                                  target_host="127.0.0.1",target_port=model.server_address[1])
                self.assertEqual(got["model_route"],"local-direct")
                self.assertEqual(got["protocol"],"socks5")
                self.assertTrue(connected.wait(2))
                self.assertCountEqual(receipts,["local-model-tcp","socks-greeting"])
            finally:
                model.shutdown()
                proxy.shutdown()

    def test_google_environment_reaches_a_real_child_without_host_credentials(self):
        obj = self.google
        selected = "http://127.0.0.1:10808"
        inherited = dict(HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                         GOOGLE_APPLICATION_CREDENTIALS="synthetic-should-not-pass", GEMINI_API_KEY="synthetic-denied")
        if os.name == "nt":
            inherited["SystemRoot"] = os.environ["SystemRoot"]
        expected_keys=("ANTIGRAVITY_PORTABLE_WORK","HOME","USERPROFILE","GEMINI_HOME",
                       "AGY_CLI_FORCE_FILE_TOKEN_STORAGE","AGY_CLI_DISABLE_AUTO_UPDATE",
                       "ANTIGRAVITY_PORTABLE_PROXY_ENABLED","HTTP_PROXY","HTTPS_PROXY","ALL_PROXY",
                       "NO_PROXY","GOOGLE_APPLICATION_CREDENTIALS","GEMINI_API_KEY")
        script="import os,json,sys;print(json.dumps({k:os.environ.get(k) for k in sys.argv[1:]}))"
        with patch.dict(os.environ,inherited,clear=True):
            for proxy in ("", selected):
                obj.launch_proxy=proxy
                env=obj.environment()
                out=subprocess.check_output([sys.executable,"-I","-B","-X","utf8","-c",script,*expected_keys],
                                            env=env,stdin=subprocess.DEVNULL,timeout=15)
                found=json.loads(out)
                self.assertEqual(found["HOME"],str(obj.home))
                self.assertEqual(found["GEMINI_HOME"],str(obj.home/".gemini"))
                self.assertEqual(found["ANTIGRAVITY_PORTABLE_WORK"],str(obj.work))
                self.assertEqual(found["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"],"1")
                self.assertEqual(found["AGY_CLI_DISABLE_AUTO_UPDATE"],"true")
                self.assertIsNone(found["GOOGLE_APPLICATION_CREDENTIALS"])
                self.assertIsNone(found["GEMINI_API_KEY"])
                for key in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY"):
                    self.assertEqual(found[key],proxy or None)
                self.assertEqual(found["ANTIGRAVITY_PORTABLE_PROXY_ENABLED"],"1" if proxy else None)
                self.assertEqual(found["NO_PROXY"],"localhost,127.0.0.1,::1" if proxy else None)
        print("R3_AGY_REAL_CHILD_ENV=PASS direct/proxy/paths/storage/update flags; core account effects not implied",flush=True)

    def test_input_boundaries(self):
        for name in r3['SCHEMAS']:
            cfg = r3['load'](name,self.root)
            cfg['injected'] = {}
            with self.assertRaises(ValueError):
                r3['validate'](name,cfg)
        for group,key,value in [('start','mode','yolo'),('tools','smart_browser','1'),
                                ('api','base_url','https://user:pw@test'),('api','base_url','https://test:99999'),
                                ('api','base_url','https://test:abc'),('api','models',['--help'])]:
            cfg = r3['load']('codex',self.root)
            cfg[group][key] = value
            with self.assertRaises(ValueError):
                r3['validate']('codex',cfg)

    def test_pristine_work_is_optional_only_for_the_read_only_check(self):
        base = self.root / "work"
        base.rmdir()
        self.assertEqual(r3['load']('codex',self.root,verify_pristine=True)['start']['workspace'],'.')
        self.assertFalse(base.exists())
        with self.assertRaises(ValueError):
            r3['load']('codex',self.root)
        path = self.root / 'config/codex.toml'
        path.write_text(path.read_text(encoding='utf8').replace('workspace = "."','workspace = "missing"'),encoding='utf8')
        with self.assertRaises(ValueError):
            r3['load']('codex',self.root,verify_pristine=True)

    def test_workspace_escape(self):
        path = self.root/'config/codex.toml'
        path.write_text(path.read_text(encoding='utf8').replace('workspace = "."','workspace = "../config"'),encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'workspace'):
            r3['load']('codex',self.root)

    def test_google_mode_matrix(self):
        obj = self.google
        for idx, policy in enumerate(['request-review','proceed-in-sandbox','always-proceed']):
            obj.launch_profile = r3['load']('antigravity',self.root),idx
            argv = obj.launch_arguments(['--continue'],obj.prefs)
            options = json.loads(argv[1])
            self.assertEqual(options['toolPermission'],policy)
            self.assertEqual(options['agentMode'], ('plan', 'accept-edits', '')[idx])
            self.assertEqual(options['enableTerminalSandbox'], idx != 2)
            self.assertEqual(options['sharedServer'], 'off')
            self.assertEqual('--sandbox' in argv,idx!=2)
            self.assertEqual('--dangerously-skip-permissions' in argv,idx==2)
            self.assertNotIn('--server',argv)
            self.assertNotIn('--remote-control',argv)
            self.assertEqual(options['allowNonWorkspaceAccess'],idx==2)
            self.assertIn('--continue',argv)

    def test_start_once_no_repeated_preferences_or_proxy_inheritance(self):
        obj = self.google
        with patch.dict(os.environ,{'HTTPS_PROXY':'http://localhost:7'}), patch.object(obj,'start') as start:
            def verify(args):
                self.assertEqual(args,[])
                self.assertEqual(obj.launch_profile[1],1)
                self.assertNotIn('HTTPS_PROXY',obj.environment())
                return 0
            start.side_effect = verify
            for _ in range(2):
                with patch('builtins.input',side_effect=['','','']):
                    self.assertEqual(obj.quick_start(),0)
                self.assertIsNone(obj.launch_profile)
                self.assertTrue(obj.confirm_start_settings())

    def test_resume_via_settings_uses_same_profile(self):
        obj = self.google
        obj.managed_menu = True
        obj.save(obj.prefs)
        with patch('builtins.input',side_effect=['1','1']), patch.object(obj, 'prepare_menu_skills'), \
             patch.object(obj, 'stop_empty_resume',return_value=False), patch.object(obj, 'authorized',return_value=0), \
             patch.object(obj, 'native',return_value=0) as proc:
            self.assertEqual(obj.start(['--conversation','test-id']),0)
        args = proc.call_args.args[0]
        self.assertEqual(args[-2:], ['--conversation','test-id'])
        self.assertEqual(json.loads(args[1])['agentMode'], 'plan')
        self.assertIsNone(obj.launch_profile)

    def test_optional_server_and_remote_flags(self):
        cfg = r3['load']('antigravity', self.root)
        cfg['advanced'].update(shared_server=True, remote_control=True)
        self.google.launch_profile = cfg, 1
        argv = self.google.launch_arguments([],self.google.prefs)
        self.assertIn('--remote-control',argv)
        self.assertIn('--server',argv)

    def test_cancel_never_starts_yolo(self):
        with patch.object(self.google,'start') as start, patch('builtins.input',side_effect=['1','3','0']):
            self.assertEqual(self.google.quick_start(),80)
            start.assert_not_called()
            self.assertIsNone(self.google.launch_profile)


if __name__ == '__main__':
    unittest.main()
