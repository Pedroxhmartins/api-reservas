import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Barrier, Thread

from reservas import Handler, initialize


class ReservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.db_path = Path(tmp.name) / "test.db"
        initialize(self.server.db_path)
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, data=None):
        client = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            client.request(method, path, None if data is None else json.dumps(data))
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def reserve(self, key, qty=3):
        return self.request("POST", "/reservas", {"id": key, "sku": "CABO-02", "quantity": qty})[0]

    def available(self):
        return self.request("GET", "/estoque")[1]["CABO-02"]

    def test_competing_requests(self):
        barrier = Barrier(2)

        def attempt(key):
            barrier.wait(timeout=5)
            return self.reserve(key)

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, ["A", "B"])), [201, 409])
        self.assertEqual(self.available(), 1)

    def test_retries_and_cancellation(self):
        self.assertEqual(self.reserve("A"), 201)
        self.assertEqual(self.reserve("A"), 200)
        self.assertEqual(self.reserve("A", 1), 409)
        self.assertEqual(self.available(), 1)
        for _ in range(2):
            self.assertEqual(self.request("DELETE", "/reservas/A")[1]["status"], "cancelled")
        self.assertEqual(self.reserve("A"), 200)
        self.assertEqual(self.request("GET", "/reservas/A")[1]["status"], "cancelled")
        self.assertEqual(self.available(), 4)

    def test_invalid_body(self):
        for qty in [0, -1, 1.2, "3", True, None]:
            self.assertEqual(self.reserve("A", qty), 400)
        self.assertEqual(self.request("POST", "/reservas", [1])[0], 400)
        self.assertEqual(self.available(), 4)

    def test_unknown_resources(self):
        self.assertEqual(self.request("DELETE", "/reservas/X")[0], 404)
        self.assertEqual(self.request("POST", "/reservas", {
            "id": "X", "sku": "MISSING", "quantity": 1
        })[0], 404)
