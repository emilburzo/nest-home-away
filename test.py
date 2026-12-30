"""Runs main.py against a fake nest-rest. Without a network: docker run --rm --network none <image> python test.py"""
import json
import os
import queue
import runpy
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import requests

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
        **os.environ, "HOSTS": hosts, "AWAY_DELAY": "0", "NEST_ACCESS_TOKEN": "token", "NEST_USER": "user", "NEST_STRUCTURE": "structure",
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


class Done(Exception):
    pass


def modes_set(silences, until, **env):
    """The modes main.py sets, with their times, when the phone doesn't answer during the silences. On a simulated clock."""
    now, modes = 0, []

    def get(url, timeout):
        nonlocal now
        if any(start <= now < end for start, end in silences):
            now += timeout
            raise requests.exceptions.ConnectTimeout("timed out")
        raise requests.exceptions.ConnectionError("Connection refused")

    def patch(url, json, headers):
        modes.append((json["mode"], now))
        return mock.Mock(status_code=200)

    def sleep(seconds):
        nonlocal now
        now += seconds
        if now > until:
            raise Done

    env = {"HOSTS": "phone", "NEST_ACCESS_TOKEN": "token", "LOG_LEVEL": "ERROR", **env}
    with mock.patch.dict(os.environ, env), mock.patch.object(requests, "get", get), \
            mock.patch.object(requests, "patch", patch), mock.patch.object(time, "sleep", sleep), \
            mock.patch.object(time, "monotonic", lambda: now):
        try:
            runpy.run_path("main.py", run_name="__main__")
        except Done:
            pass
    return modes


for name, silences, env, want in (
        ("one missed check", [(290, 310)], {}, ["home"]),
        ("two missed checks", [(290, 325)], {}, ["home"]),
        ("missed checks far apart", [(290, 310), (590, 640), (900, 950)], {}, ["home"]),
        ("missed check at the start", [(0, 10)], {}, ["home"]),
        ("left, then back", [(290, 1500)], {}, ["home", "away", "home"]),
        ("no delay", [(290, 310)], {"AWAY_DELAY": "0"}, ["home", "away", "home"])):
    got = modes_set(silences, 3000, **env)
    ok = [mode for mode, _ in got] == want
    failed |= not ok
    print("PASS" if ok else "FAIL", name, "->", got, flush=True)

asked = []


def answer(url, timeout):
    asked.append(url)
    raise requests.exceptions.ConnectionError("Connection refused")


with mock.patch.dict(os.environ, {"HOSTS": "a,b", "NEST_ACCESS_TOKEN": "token"}), \
        mock.patch.object(requests, "get", answer), \
        mock.patch.object(requests, "patch", return_value=mock.Mock(status_code=200)), \
        mock.patch.object(time, "sleep", side_effect=[None] * 999 + [Done]):
    try:
        runpy.run_path("main.py", run_name="__main__")
    except Done:
        pass
ok = len(asked) == 1000 and 400 < asked.count("http://a") < 600
failed |= not ok
print("PASS" if ok else "FAIL", "random order: a answered", asked.count("http://a"), "of", len(asked), "checks", flush=True)
sys.exit(failed)
