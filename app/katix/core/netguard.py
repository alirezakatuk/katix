"""Outbound request guard for owner-configured URLs (monitor checks, news sources, orders source).
Refuses non-http(s) and link-local / cloud-metadata targets, INCLUDING on redirects (it runs as an httpx request hook)."""
import ipaddress
import socket
from urllib.parse import urlparse

import httpx


class Blocked(Exception):
    pass


def check_url(url: str):
    p = urlparse(str(url))
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Blocked("scheme")
    host = p.hostname
    try:
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            ips = [ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, None)]
        except OSError:
            return  # unresolvable: the request itself will fail
    for ip in ips:
        if ip.is_link_local or str(ip).startswith("169.254.") or ip.is_multicast or ip.is_unspecified:
            raise Blocked("link-local/metadata address")


async def _hook(request: httpx.Request):
    check_url(str(request.url))


def client(**kw) -> httpx.AsyncClient:
    hooks = kw.pop("event_hooks", {})
    hooks.setdefault("request", []).append(_hook)
    return httpx.AsyncClient(event_hooks=hooks, **kw)
