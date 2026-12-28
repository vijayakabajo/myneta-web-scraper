import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from myneta.crawler.engine import KEEP_IDLE, http_client


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = self.client_address[0].encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class IPv6Server(HTTPServer):
    address_family = socket.AF_INET6


def test_uses_ipv4_even_when_the_site_also_has_ipv6():
    v4 = HTTPServer(("127.0.0.1", 0), Handler)
    servers = [v4]
    if socket.has_ipv6:
        servers.append(IPv6Server(("::1", v4.server_port), Handler))
    try:
        for s in servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        with http_client() as http:
            assert http.get(f"http://localhost:{v4.server_port}/").text == "127.0.0.1"
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()


def test_drops_idle_connections_before_the_site_does():
    assert KEEP_IDLE < 2
