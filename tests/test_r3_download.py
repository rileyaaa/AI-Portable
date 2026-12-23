"""End-to-end reader download with an authenticated, loopback-only HTTPS fixture."""
import base64
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest


class Download(unittest.TestCase):
    def test_download_through_bridge(self):
        root = Path(os.environ.get('AI_ROOT',Path(__file__).resolve().parents[1]))
        node = root/'tool/node/node.exe' if os.name=='nt' else 'node'
        openssl = shutil.which('openssl')
        if not openssl and os.name=='nt':
            openssl = Path(os.environ['ProgramFiles'])/'Git/usr/bin/openssl.exe'
        if not openssl:
            self.skipTest('OpenSSL executable required for temporary fixture')
        work = root/'work'
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as folder, tempfile.TemporaryDirectory() as certdir:
            cert, key = Path(certdir)/'tls.pem', Path(certdir)/'key.pem'
            subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days','1',
                            '-keyout',key,'-out',cert,'-subj','/CN=reader.invalid',
                            '-addext','subjectAltName=IP:1.1.1.1'], check=True,timeout=30,capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert,key)
            payload = b'R3 test bytes\x00\xff'
            token = 'e'*64
            auth = 'Basic ' + base64.b64encode(('codex:'+token).encode()).decode()
            requests = []

            class Bridge(http.server.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_CONNECT(self):
                    # Terminate every tunnel here. This fixture has no forwarding code.
                    if self.path != '1.1.1.1:443' or self.headers.get('Proxy-Authorization') != auth:
                        self.send_error(403)
                        return
                    self.send_response_only(200,'Connection established')
                    self.end_headers()
                    with ctx.wrap_socket(self.connection,server_side=True) as sock:
                        sock.settimeout(10)
                        data = b''
                        while b'\r\n\r\n' not in data and len(data)<8192:
                            part = sock.recv(8192)
                            if not part:
                                return
                            data += part
                        requests.append(data)
                        if data.startswith(b'GET /bounce '):
                            sock.sendall(b'HTTP/1.1 302 Found\r\nLocation: https://127.0.0.1/private\r\nContent-Length: 0\r\n\r\n')
                        else:
                            sock.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: '+str(len(payload)).encode()+b'\r\n\r\n'+payload)

            with http.server.ThreadingHTTPServer(('127.0.0.1',0),Bridge) as proxy:
                thread = threading.Thread(target=proxy.serve_forever,daemon=True)
                thread.start()
                env = dict(os.environ,NODE_EXTRA_CA_CERTS=str(cert),
                           HTTPS_PROXY=f'http://codex:{token}@127.0.0.1:{proxy.server_port}')
                calls = [('file','应用.zip'),('file','应用.zip'),('bounce','blocked.zip')]
                raw = ''.join(json.dumps(dict(jsonrpc='2.0',id=i,method='tools/call',
                    params=dict(name='download',arguments=dict(url='https://1.1.1.1/'+path,filename=name))))+'\n'
                    for i,(path,name) in enumerate(calls))
                try:
                    result = subprocess.run([node,root/'system/public-web.js',folder,'--session-bridge'],
                        env=env,cwd=folder,input=raw,capture_output=True,encoding='utf8',timeout=45)
                    self.assertEqual(result.returncode,0,result.stderr[-1600:])
                finally:
                    proxy.shutdown()
                    thread.join(3)
                rows = [json.loads(line)['result'] for line in result.stdout.splitlines()]
                self.assertEqual(len(rows),3)
                self.assertFalse(rows[0].get('isError'),rows[0])
                info = json.loads(rows[0]['content'][0]['text'])
                self.assertEqual(info['sha256'],hashlib.sha256(payload).hexdigest())
                self.assertTrue(rows[1]['isError'])
                self.assertTrue(rows[2]['isError'])
                self.assertIn('Non-public',rows[2]['content'][0]['text'])
                self.assertEqual((Path(folder)/'应用.zip').read_bytes(),payload)
                self.assertFalse((Path(folder)/'blocked.zip').exists())
                self.assertGreaterEqual(len(requests),2)
                for data in requests:
                    self.assertNotIn(b'proxy-authorization',data.lower())
                    self.assertNotIn(auth.encode(),data)


if __name__ == '__main__':
    unittest.main()
