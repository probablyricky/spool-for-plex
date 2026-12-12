import unittest
import urllib.request

from spool_for_plex.net import NoRedirectHandler


class NetworkHardeningTests(unittest.TestCase):
    def test_redirects_are_not_followed(self):
        handler = NoRedirectHandler()
        request = urllib.request.Request("https://example.com/a")
        redirected = handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/")
        self.assertIsNone(redirected)


if __name__ == "__main__":
    unittest.main()
