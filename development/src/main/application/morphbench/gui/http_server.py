"""A loopback listener with exclusive port ownership and room for browser startup."""
import socket
from http.server import ThreadingHTTPServer


class _Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR can admit a second process on the same port.
    allow_reuse_address = False
    # Chromium can open more than Python 3.12's five queued connections.
    request_queue_size = socket.SOMAXCONN
