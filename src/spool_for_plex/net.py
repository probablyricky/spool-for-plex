"""Network helpers with conservative redirect behavior."""

from __future__ import annotations

import urllib.request


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(NoRedirectHandler(), urllib.request.ProxyHandler({}))


def secure_urlopen(request, timeout: float):
    return _OPENER.open(request, timeout=timeout)
