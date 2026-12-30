"""Runs main.py against a fake nest-rest. Without a network: docker run --rm --network none <image> python test.py"""
import json
import os
import queue
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

calls = queue.Queue()


class FakeNestRest(BaseHTTPRequestHandler):
    def do_PATCH(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.put((self.path, self.headers["Authorization"], body))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


server = HTTPServer(("127.0.0.1", 0), FakeNestRest)
threading.Thread(target=server.serve_forever, daemon=True).start()

GONE = "192.0.2.1"  # no route to it
THERE = "127.0.0.1"  # refuses the connection, as a phone does

failed = False
for hosts, mode in ((GONE, "away"), (THERE, "home"), (f"{GONE},{THERE}", "home")):
    app = subprocess.Popen([sys.executable, "main.py"], env={
        **os.environ, "HOSTS": hosts, "NEST_ACCESS_TOKEN": "token", "NEST_USER": "user", "NEST_STRUCTURE": "structure",
        "NEST_REST_ENDPOINT": f"http://127.0.0.1:{server.server_port}"})
    try:
        got = calls.get(timeout=30)
    except queue.Empty:
        got = None
    app.kill()
    app.wait()
    ok = got == ("/users/user/structures/structure", "Basic token", {"mode": mode})
    failed |= not ok
    print("PASS" if ok else "FAIL", hosts, "->", mode, "" if ok else f"got {got}", flush=True)
sys.exit(failed)
