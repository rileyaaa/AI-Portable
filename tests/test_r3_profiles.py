"""Offline R3 integration. Does not require an account or a real proxy."""
import json
import os
from pathlib import Path
import runpy
import shutil
import socketserver
import tempfile
import threading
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

    def test_input_boundaries(self):
        for name in r3['SCHEMAS']:
            cfg = r3['load'](name,self.root)
            cfg['injected'] = {}
            with self.assertRaises(ValueError):
                r3['validate'](name,cfg)
        for group,key,value in [('start','mode','yolo'),('tools','smart_browser','1'),
                                ('api','base_url','https://user:pw@test'),('api','models',['--help'])]:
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
            self.assertNotEqual(options['agentMode'],'auto')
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
