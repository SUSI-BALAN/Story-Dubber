"""Connection-time public-IP guard for untrusted chapter browsing.

Only this scraper uses the proxy. It never grants remote content access to
loopback services, including Ollama.
"""

from contextlib import contextmanager
import ipaddress
import select
import socket
import socketserver
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit


def public_addresses(host: str, port: int) -> list[str]:
    if not host or not 1 <= port <= 65535:
        raise ValueError("Invalid remote address")
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = list(dict.fromkeys(item[4][0] for item in results))
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise ValueError("Private or internal destination blocked")
        return addresses
    except (OSError, ValueError) as exc:
        raise ValueError("Remote destination cannot be safely resolved") from exc


def connect_public(host: str, port: int, timeout: float = 20.0):
    # DNS is resolved once. The socket receives a checked numeric IP, never
    # the hostname, so a changed answer cannot redirect the actual connection.
    addresses = public_addresses(host, port)
    last_error = None
    for address in addresses:
        try:
            return socket.create_connection((address, port), timeout=timeout)
        except OSError as exc:
            last_error = exc
    raise OSError("Public destination connection failed") from last_error


def _relay(client, upstream):
    client.settimeout(60)
    upstream.settimeout(60)
    sockets = (client, upstream)
    while True:
        ready, _, _ = select.select(sockets, [], [], 60)
        if not ready:
            return
        for source in ready:
            data = source.recv(65536)
            if not data:
                return
            (upstream if source is client else client).sendall(data)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass  # URLs and query strings may contain private user data.

    def do_CONNECT(self):
        try:
            parsed = urlsplit("//" + self.path)
            upstream = connect_public(parsed.hostname or "", parsed.port or 443)
        except (OSError, ValueError):
            self.send_error(403, "Destination blocked")
            return
        with upstream:
            self.connection.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            _relay(self.connection, upstream)
        self.close_connection = True

    def do_GET(self):
        self._forward_http()

    def do_HEAD(self):
        self._forward_http()

    def _forward_http(self):
        try:
            parsed = urlsplit(self.path)
            if parsed.scheme != "http" or not parsed.hostname:
                raise ValueError("Only HTTP proxy requests are supported")
            upstream = connect_public(parsed.hostname, parsed.port or 80)
        except (OSError, ValueError):
            self.send_error(403, "Destination blocked")
            return
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        with upstream:
            upstream.sendall(f"{self.command} {path} HTTP/1.1\r\n".encode("ascii"))
            for name, value in self.headers.items():
                if name.lower() not in ("connection", "proxy-connection", "proxy-authorization", "transfer-encoding"):
                    upstream.sendall(f"{name}: {value}\r\n".encode("latin-1"))
            upstream.sendall(b"Connection: close\r\n\r\n")
            _relay(self.connection, upstream)
        self.close_connection = True


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


@contextmanager
def guarded_proxy():
    server = _Server(("127.0.0.1", 0), _Handler)
    import threading
    thread = threading.Thread(target=server.serve_forever, name="story-public-proxy", daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
