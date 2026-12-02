"""Loopback-only authenticated gateway for an explicitly started HTTPS tunnel."""
import base64
import hmac
import http.client
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def create_gateway(port, upstream_port, username, password):
    expected = 'Basic '+base64.b64encode((username+':'+password).encode()).decode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log Authorization, uploads or nursing text.

        def message(self, code, text):
            body=text.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type','text/plain; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)))
            if code==401:self.send_header('WWW-Authenticate','Basic realm="CareBridge iPhone test", charset="UTF-8"')
            self.end_headers()
            if self.command!='HEAD':self.wfile.write(body)

        def route(self):
            self.connection.settimeout(30)
            if not hmac.compare_digest(self.headers.get('Authorization','').encode(),expected.encode()):
                return self.message(401,'请使用本次测试窗口显示的账号与临时密码登录。')
            host=self.headers.get('Host','')
            if not re.fullmatch(r'[a-z0-9-]+\.trycloudflare\.com',host) and host not in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}:
                return self.message(403,'测试地址不匹配')
            origin=self.headers.get('Origin')
            if self.command not in {'GET','HEAD'}:
                allowed={'https://'+host}
                if host.startswith(('127.0.0.1:','localhost:')):allowed.add('http://'+host)
                if origin not in allowed:return self.message(403,'不接受其他站点的提交')
            if self.headers.get('Transfer-Encoding'):return self.message(400,'不接受分块请求')
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:return self.message(400,'内容长度无效')
            if not 0<=length<=20*1024*1024:return self.message(413,'单份材料限20MB')
            if not self.path.startswith('/') or self.path.startswith('//'):return self.message(400,'请求路径无效')
            body=self.rfile.read(length) if length else None
            if body is not None and len(body)!=length:return self.message(400,'材料未完整上传')
            headers={k:self.headers[k] for k in ('Content-Type','Accept','Range','X-Upload-Key','X-File-Name') if k in self.headers}
            # Authenticate + validate the public same-origin request before mapping
            # it onto the existing portal's loopback origin. Never trust forwarded headers.
            if origin:headers['Origin']=f'http://127.0.0.1:{upstream_port}'
            upstream=http.client.HTTPConnection('127.0.0.1',upstream_port,timeout=65)
            started=False
            try:
                upstream.request(self.command,self.path,body=body,headers=headers)
                response=upstream.getresponse()
                self.send_response(response.status)
                started=True
                for key,value in response.getheaders():
                    if key.lower() in {'content-type','content-length','content-range','accept-ranges','x-content-type-options'}:
                        self.send_header(key,value)
                self.send_header('Cache-Control','no-store')
                self.send_header('Referrer-Policy','same-origin')
                self.send_header('X-Frame-Options','SAMEORIGIN')
                self.end_headers()
                if self.command!='HEAD':
                    while chunk:=response.read(65536):self.wfile.write(chunk)
            except (OSError,http.client.HTTPException):
                # Avoid a second status line after streaming has started.
                if not started:self.message(503,'CareBridge暂时无法连接，请查看电脑启动窗口。')
                self.close_connection=True
            finally:upstream.close()

        do_GET=route
        do_HEAD=route
        do_POST=route
        do_PATCH=route

    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.daemon_threads=True
    return server
