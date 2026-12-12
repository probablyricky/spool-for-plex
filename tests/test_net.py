import importlib
import unittest
import unittest.mock
import urllib.request

from spool_for_plex.net import NoRedirectHandler


class NetworkHardeningTests(unittest.TestCase):
    def test_redirects_are_not_followed(self):
        handler = NoRedirectHandler()
        request = urllib.request.Request("https://example.com/a")
        redirected = handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/")
        self.assertIsNone(redirected)

    def test_opener_disables_ambient_proxy_configuration(self):
        import spool_for_plex.net as net

        with unittest.mock.patch.object(urllib.request, "build_opener", wraps=urllib.request.build_opener) as build_opener:
            importlib.reload(net)
        handlers = build_opener.call_args.args
        proxy_handlers = [handler for handler in handlers if isinstance(handler, urllib.request.ProxyHandler)]
        self.assertTrue(proxy_handlers)
        self.assertEqual(proxy_handlers[0].proxies, {})
        importlib.reload(net)


if __name__ == "__main__":
    unittest.main()
