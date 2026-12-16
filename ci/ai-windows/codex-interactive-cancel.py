"""Owned loopback response stream fixture for testing native Codex cancellation."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import queue
import select
import socket
import threading
import time


FIRST = "Please show the temporary stream marker."
NEXT = "Now provide the completed answer."
PARTIAL = "Partial reply waiting for Escape."


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


@contextmanager
def api(common, model):
    requests = queue.Queue()
    first_chunk = threading.Event()
    peer_cancel = threading.Event()
    cleanup = threading.Event()
    native_parts = common["event_stream"](model)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n < 1024 * 1024:
                    raise ValueError("unexpected native body size")
                body = json.loads(self.rfile.read(n))
                prompts = [p for p in common["user_messages"](body) if p in (FIRST, NEXT)]
                expected_model = body.get("model") == model
                streaming = body.get("stream") is True
                marker_header = self.headers.get("Authorization") == "Bearer " + common["MARKER"]
                auth = expected_model and streaming and bool(prompts) and marker_header
                print(f"KEY_CANCEL_REQUEST recognized_message={bool(prompts)} configured_model={expected_model} "
                      f"streaming={streaming} inert_header={marker_header}", flush=True)
            except (ValueError, TypeError, AttributeError):
                auth = False
                prompts = []
            if not auth:
                requests.put("wrong-request")
                self.send_error(400)
                return
            which = prompts[-1]
            requests.put(which)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            if which == NEXT:
                reply = tuple(p.replace(b"resp_portable_test", b"resp_portable_after_escape")
                              .replace(b"msg_portable_test", b"msg_portable_after_escape") for p in native_parts)
                self.send_header("Content-Length", str(sum(map(len, reply))))
                self.end_headers()
                for event in reply:
                    self.wfile.write(event)
                    self.wfile.flush()
                return

            # This response never emits turn completion. Hold the connection
            # open until the original native client cancels the request.
            self.end_headers()
            for event in native_parts[:3]:
                self.wfile.write(event)
            h, frame = native_parts[3].split(b"\ndata: ", 1)
            chunk = json.loads(frame)
            check(chunk["type"] == "response.output_text.delta", "fixture prelude missing text delta")
            chunk["delta"] = PARTIAL
            self.wfile.write(h + b"\ndata: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()
            first_chunk.set()
            until = time.monotonic() + 40
            while not cleanup.is_set() and time.monotonic() < until:
                try:
                    readable, _, _ = select.select([self.connection], [], [], .20)
                    if readable and self.connection.recv(1, socket.MSG_PEEK) == b"":
                        peer_cancel.set()
                        return
                    self.wfile.write(b": held-open\r\n\r\n")
                    self.wfile.flush()
                except (ConnectionError, OSError):
                    if not cleanup.is_set() and time.monotonic() < until:
                        peer_cancel.set()
                    return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests, first_chunk, peer_cancel
        finally:
            cleanup.set()
            server.shutdown()
            worker.join(6)
            check(not worker.is_alive(), "test server did not stop")

