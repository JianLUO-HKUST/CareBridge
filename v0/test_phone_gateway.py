import base64
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

from phone_gateway import create_gateway


class PhoneGatewayTests(unittest.TestCase):
    def setUp(self):
        class Upstream(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                blob=json.dumps(dict(origin=self.headers.get('Origin'),auth=self.headers.get('Authorization'),
                                     range=self.headers.get('Range'),path=self.path)).encode()
                self.send_response(200);self.send_header('Content-Length',str(len(blob)));self.end_headers();self.wfile.write(blob)
            do_POST=do_GET
        self.upstream=ThreadingHTTPServer(('127.0.0.1',0),Upstream)
        self.gateway=create_gateway(0,self.upstream.server_port,'carebridge','test-password')
        for server in (self.upstream,self.gateway):threading.Thread(target=server.serve_forever,daemon=True).start()
        self.auth='Basic '+base64.b64encode(b'carebridge:test-password').decode()
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        for server in (self.gateway,self.upstream):server.shutdown();server.server_close()

    def request(self,method='GET',headers=None,path='/api/v0/memory'):
        req=urllib.request.Request(f'http://127.0.0.1:{self.gateway.server_port}'+path,method=method,headers=headers or {})
        try:r=self.opener.open(req,timeout=3)
        except urllib.error.HTTPError as error:r=error
        with r:return r.status,r.read(),r.headers

    def test_auth_required_for_every_resource_and_not_forwarded(self):
        self.assertEqual(self.request()[0],401)
        self.assertEqual(self.request(path='/api/v0/media/private')[0],401)
        self.assertEqual(self.request(headers={'Authorization':'Basic wrong'})[0],401)
        status,blob,_=self.request(headers={'Authorization':self.auth,'Range':'bytes=0-10'})
        self.assertEqual(status,200)
        result=json.loads(blob)
        self.assertIsNone(result['auth'])
        self.assertEqual(result['range'],'bytes=0-10')

    def test_public_origin_validated_then_mapped_and_host_restricted(self):
        headers={'Authorization':self.auth,'Host':'unit-test.trycloudflare.com','Origin':'https://unit-test.trycloudflare.com'}
        status,blob,_=self.request('POST',headers)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(blob)['origin'],f'http://127.0.0.1:{self.upstream.server_port}')
        headers['Origin']='https://unrelated.example'
        self.assertEqual(self.request('POST',headers)[0],403)
        del headers['Origin']
        self.assertEqual(self.request('POST',headers)[0],403)
        headers['Host']='unrelated.example'
        self.assertEqual(self.request(headers=headers)[0],403)


if __name__=='__main__':unittest.main()
