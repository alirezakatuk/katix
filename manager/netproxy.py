"""Filtering egress proxy for sandboxed jobs. The job's network namespace has NO interfaces except loopback; its only way out is a TCP relay on 127.0.0.1:3128
(netrelay.py) to a unix socket served HERE (host side, outside the sandbox). Everything is decided on the RESOLVED address, then we connect to that literal IP
(no DNS rebinding): only globally routable addresses are reachable. Loopback (other services' admin ports, databases), RFC1918/ULA/CGNAT (docker bridges, private
networks), link-local (cloud metadata 169.254.169.254) and multicast are refused unless the owner listed the exact ip:port in policy `net_allow`.
Outbound mail ports are refused too (third-party messaging needs an approval card). Supports CONNECT and plain-HTTP absolute-URI requests (one per connection)."""
import ipaddress
import os
import re
import select
import socket
import socketserver
import threading

BLOCKED_PORTS = {25, 465, 587, 2525}
MAX_HEADER = 65536


def ip_allowed(ip_str, port, allow):
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if f"{ip}:{port}" in allow:
        return True
    return ip.is_global and not ip.is_multicast


def resolve(host, port, resolver=socket.getaddrinfo):
    out = []
    for fam, _, _, _, sa in resolver(host, port, type=socket.SOCK_STREAM):
        out.append(sa[0])
    return out


class Handler(socketserver.BaseRequestHandler):
    def reply(self, code, text):
        try:
            body = text.encode()
            self.request.sendall(f"HTTP/1.1 {code} {text}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
        except OSError:
            pass

    def handle(self):
        srv = self.server
        c = self.request
        c.settimeout(30)
        buf = b""
        try:
            while b"\r\n\r\n" not in buf and len(buf) < MAX_HEADER:
                ch = c.recv(8192)
                if not ch:
                    return
                buf += ch
        except OSError:
            return
        head, _, rest = buf.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        m = re.match(r"^(CONNECT|GET|POST|PUT|DELETE|HEAD|PATCH|OPTIONS) (\S+) HTTP/1\.[01]$", lines[0])
        if not m:
            return self.reply(400, "bad request")
        method, target = m.groups()
        if method == "CONNECT":
            host, _, port = target.rpartition(":")
            port = int(port) if port.isdigit() else 0
            path = None
        else:
            mm = re.match(r"^http://([^/:]+)(?::(\d+))?(/.*)?$", target)
            if not mm:
                return self.reply(400, "only absolute http:// URIs or CONNECT")
            host, port, path = mm.group(1), int(mm.group(2) or 80), mm.group(3) or "/"
        host = host.strip("[]")
        if not host or not (0 < port < 65536):
            return self.reply(400, "bad target")
        if port in BLOCKED_PORTS:
            srv.deny(host, port, "mail port")
            return self.reply(403, "blocked port")
        try:
            addrs = resolve(host, port, srv.resolver)
        except OSError:
            return self.reply(502, "cannot resolve")
        good = [a for a in addrs if ip_allowed(a, port, srv.allow())]
        if not good or len(good) != len(addrs):     # any forbidden answer poisons the whole name (rebinding games)
            srv.deny(host, port, "address not allowed")
            return self.reply(403, "destination not allowed from the sandbox")
        try:
            up = srv.connector(good[0], port)
        except OSError:
            return self.reply(502, "connect failed")
        try:
            if method == "CONNECT":
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest:
                    up.sendall(rest)
            else:
                hdrs = [l for l in lines[1:] if not re.match(r"(?i)^(proxy-connection|connection|proxy-authorization):", l)]
                up.sendall((f"{method} {path} HTTP/1.1\r\n" + "\r\n".join(hdrs) + "\r\nConnection: close\r\n\r\n").encode("latin-1") + rest)
            self.pipe(c, up)
        finally:
            up.close()

    @staticmethod
    def pipe(a, b):
        a.settimeout(None); b.settimeout(None)
        socks = [a, b]
        try:
            while True:
                r, _, _ = select.select(socks, [], [], 600)
                if not r:
                    return
                for s in r:
                    d = s.recv(65536)
                    if not d:
                        return
                    (b if s is a else a).sendall(d)
        except OSError:
            return


class FilterProxy(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, sock_path, allow=lambda: (), on_deny=None, resolver=socket.getaddrinfo, connector=None):
        if os.path.exists(sock_path):
            os.unlink(sock_path)
        super().__init__(sock_path, Handler)
        os.chmod(sock_path, 0o600)
        self.allow, self.on_deny, self.resolver = allow, on_deny, resolver
        self.connector = connector or (lambda ip, port: socket.create_connection((ip, port), timeout=20))
        self.sock_path = sock_path

    def deny(self, host, port, why):
        if self.on_deny:
            try:
                self.on_deny(host, port, why)
            except Exception:
                pass

    def start(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.shutdown()
        self.server_close()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
