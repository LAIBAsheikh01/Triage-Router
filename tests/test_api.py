import json
import threading
import unittest
import urllib.error
import urllib.request

from server import make_server
from triage.service import TriageService


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server("127.0.0.1", 0, TriageService())
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_full_flow(self):
        self.call("/api/reset", {})
        status, res = self.call("/api/register", {"name": "Ali", "age": 60,
                                                  "complaint": "chest pain and difficulty breathing"})
        self.assertEqual(status, 200)
        state = res["state"]
        self.assertEqual(state["patients"]["P001"]["ward"], "ICU")
        self.assertEqual(state["stats"]["total"], 1)

        status, res = self.call("/api/corridor", {"a": "HUB", "b": "ICU", "action": "close"})
        self.assertEqual(status, 200)
        self.assertTrue(any(e["blocked"] for e in res["state"]["graph"]["edges"]))

        status, res = self.call("/api/tick", {"minutes": 600})
        self.assertEqual(res["state"]["stats"]["discharged"], 1)

    def test_validation_and_errors(self):
        self.assertEqual(self.call("/api/register", {"name": "", "age": 5})[0], 400)
        self.assertEqual(self.call("/api/register", {"name": "x", "age": 500})[0], 400)
        self.assertEqual(self.call("/api/tick", {"minutes": 0})[0], 400)
        self.assertEqual(self.call("/api/corridor", {"a": "A", "b": "B", "action": "close"})[0], 400)
        self.assertEqual(self.call("/api/escalate", {"pid": "P999", "esi": 1})[0], 400)
        self.assertEqual(self.call("/api/nothing", {})[0], 404)

    def test_suggest_assess_and_static(self):
        _, sugg = self.call("/api/suggest?q=ch")
        self.assertIn("chest pain", [s["phrase"] for s in sugg])
        _, prev = self.call("/api/assess?age=30&complaint=cardiac+arrest")
        self.assertEqual(prev["esi"], 1)
        with urllib.request.urlopen(self.base + "/") as resp:
            self.assertIn(b"Triage", resp.read())

    def test_demo_loads(self):
        self.call("/api/reset", {})
        _, res = self.call("/api/demo", {})
        self.assertEqual(res["state"]["stats"]["total"], 11)
        json.dumps(res)   # fully serialisable


if __name__ == "__main__":
    unittest.main()
