"""serve.py: a page with style, script and pictures on the host's ports 18080 (HTTP) and 18443
(TLS 1.3), for zc/N3.ZC and zc/ZV.ZC. A guest reaches it as 10.0.2.2. The files go to WORK/www."""
import gzip
import http.server
import os
import ssl
import subprocess
import threading

from PIL import Image

from guest import WORK

PAGE = '''<!DOCTYPE html><html><head><title>Test page</title>
<link rel="stylesheet" href="s.css"></head><body>
<h1>Hello from the host</h1>
<p class="a">Styled paragraph with <b>bold</b>, <i>italic</i> and a <a href="two.html">link</a>.</p>
<ul><li>one</li><li>two</li><li>three</li></ul>
<table border="1"><tr><td>a1</td><td>b1</td></tr><tr><td>a2</td><td>b2</td></tr></table>
<p>PNG: <img src="t.png" width="160" height="100"> JPEG: <img src="t.jpg" width="160" height="100"></p>
<div id="out">script did not run</div>
<script src="s.js"></script></body></html>'''
FILES = {
    'index.html': PAGE,
    'two.html': '<html><body><h1>Second page</h1><a href="index.html">back</a></body></html>',
    's.css': 'body{background:#eef;color:#223} h1{color:#a22} .a{background:#ffd;padding:4px}',
    's.js': 'var s=0;for(var i=1;i<=10;i++)s+=i*i;'
            'document.getElementById("out").innerHTML="script ran, sum "+s;',
}
os.makedirs(WORK + '/www', exist_ok=True)
os.chdir(WORK + '/www')
for name, text in FILES.items():
    open(name, 'w').write(text)
img = Image.new('RGB', (160, 100))
img.putdata([(x * 255 // 159, y * 255 // 99, (x ^ y) & 255) for y in range(100) for x in range(160)])
img.save('t.png')
img.save('t.jpg', quality=90)
if not os.path.exists('../key.pem'):
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '3650', '-subj',
                    '/CN=10.0.2.2', '-keyout', '../key.pem', '-out', '../cert.pem'],
                   check=True, stderr=subprocess.DEVNULL)


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        name = self.path.split('?')[0].lstrip('/') or 'index.html'
        found = os.path.isfile(name)
        body = open(name, 'rb').read() if found else b''
        self.send_response(200 if found else 404)
        self.send_header('Content-Type', self.guess_type(name))
        if 'gzip' in self.headers.get('Accept-Encoding', '') and name.endswith(('html', 'css', 'js')):
            body = gzip.compress(body)
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(port, tls=None):
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
    if tls:
        httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
    httpd.serve_forever()


tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain('../cert.pem', '../key.pem')
threading.Thread(target=serve, args=(18080,), daemon=True).start()
serve(18443, tls)
