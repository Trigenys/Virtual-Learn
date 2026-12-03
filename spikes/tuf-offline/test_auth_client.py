import unittest
from urllib.parse import urlsplit,parse_qs
from auth_client import ISSUER,CLIENT,RESOURCE,REDIRECT,build_request,callback_code

class ClientTests(unittest.TestCase):
    def test_exact_resource_pkce(self):
        d={'issuer':ISSUER,'authorization_endpoint':ISSUER+'/authorize','token_endpoint':ISSUER+'/token','code_challenge_methods_supported':['S256']}
        url,endpoint=build_request(d,'x'*64,'state')
        q=parse_qs(urlsplit(url).query)
        self.assertEqual(q['client_id'],[CLIENT]);self.assertEqual(q['resource'],[RESOURCE]);self.assertEqual(q['redirect_uri'],[REDIRECT]);self.assertEqual(q['code_challenge_method'],['S256'])
        self.assertNotIn('client_secret',q)
        self.assertEqual(endpoint,ISSUER+'/token')
        with self.assertRaises(ValueError):build_request({**d,'token_endpoint':'https://other.invalid/token'},'x'*64,'state')
    def test_callback(self):
        self.assertEqual(callback_code('/callback?code=abc&state=state','state'),'abc')
        for path in ['/callback?code=abc&state=other','/callback?code=abc&state=state&state=state','/bad?code=abc&state=state','/callback?code=abc&state=state&iss=https%3A%2F%2Fother.invalid']:
            with self.assertRaises(ValueError):callback_code(path,'state')
if __name__=='__main__':unittest.main()
