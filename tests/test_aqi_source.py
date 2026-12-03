import os
import sys
import unittest

HERE = os.path.dirname(__file__)
sys.path[:0] = [os.path.join(HERE, "stubs"), os.path.join(HERE, "..", "connectors")]

import requests  # the stub
import aqi_source as A
from data_gov_in_aqi import DataGovInAQI

SECRET = "SECRET-KEY-123"


def rec(i, avg="45"):
    return {"country": "India", "state": "Delhi", "city": "Delhi", "station": f"S{i}",
            "last_update": "03-12-2026 10:00:00", "latitude": "28.6", "longitude": "77.2",
            "pollutant_id": "PM2.5", "min_value": "NA", "max_value": "90", "avg_value": avg}


class Resp:
    def __init__(self, status, body=None, bad_json=False):
        self.status_code, self._b, self._bad = status, body, bad_json
        self.url = f"https://x/?api-key={SECRET}"

    def json(self):
        if self._bad:
            raise ValueError("bad json")
        return self._b


class FakeSession:
    """Serves `records` in pages; `script` is a list of Resp/Exception to return first."""
    def __init__(self, records, script=()):
        self.records, self.script, self.calls = records, list(script), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(dict(params))
        self.seen = {"headers": headers, "timeout": timeout}
        if self.script:
            x = self.script.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        o, n = params["offset"], params["limit"]
        return Resp(200, {"total": len(self.records), "count": len(self.records[o:o + n]),
                          "records": self.records[o:o + n]})


def run(session, **kw):
    return list(A.iter_rows(SECRET, session=session, sleep=lambda s: None, **kw))


class Tests(unittest.TestCase):
    def test_paging_gets_every_row_once(self):
        s = FakeSession([rec(i) for i in range(25)])
        rows = run(s, page_size=10)
        self.assertEqual([r["station"] for r in rows], [f"S{i}" for i in range(25)])
        self.assertEqual([c["offset"] for c in s.calls], [0, 10, 20])

    def test_ingested_at_same_for_all_rows_and_utc(self):
        rows = run(FakeSession([rec(i) for i in range(5)]), page_size=2)
        self.assertEqual(len({r["ingested_at"] for r in rows}), 1)
        self.assertRegex(rows[0]["ingested_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_na_stays_as_sent(self):
        rows = run(FakeSession([rec(1, avg="NA")]))
        self.assertEqual(rows[0]["avg_value"], "NA")
        self.assertEqual(rows[0]["min_value"], "NA")

    def test_row_has_stable_shape(self):
        r = run(FakeSession([{"station": "A"}]))[0]
        self.assertEqual(set(r), set(A.FIELDS) | {"ingested_at"})
        self.assertIsNone(r["city"])

    def test_retry_then_success(self):
        s = FakeSession([rec(1)], script=[Resp(500), requests.RequestException("x")])
        self.assertEqual(len(run(s)), 1)
        self.assertEqual(len(s.calls), 3)

    def test_error_page_fails_the_run_without_leaking_key(self):
        s = FakeSession([rec(i) for i in range(30)])
        s.script = []
        calls = {"n": 0}
        orig = s.get

        def get(url, params=None, headers=None, timeout=None):
            calls["n"] += 1
            return orig(url, params, headers, timeout) if params["offset"] == 0 else Resp(400, {"error": "x"})
        s.get = get
        got = []
        with self.assertRaises(RuntimeError) as cm:
            for row in A.iter_rows(SECRET, session=s, page_size=10, sleep=lambda s: None):
                got.append(row)
        self.assertNotIn(SECRET, str(cm.exception))
        self.assertIn("offset 10", str(cm.exception))
        self.assertEqual(calls["n"], 1 + 3)  # first page, then 3 tries

    def test_bad_json_and_wrong_shape_are_errors(self):
        for bad in (Resp(200, bad_json=True), Resp(200, {"nope": 1})):
            with self.assertRaises(RuntimeError):
                run(FakeSession([], script=[bad, bad, bad]))

    def test_short_result_fails(self):
        s = FakeSession([rec(1)], script=[Resp(200, {"total": 5, "records": [rec(1)]}),
                                          Resp(200, {"total": 5, "records": []})])
        with self.assertRaises(RuntimeError):
            run(s)

    def test_key_from_env_not_code(self):
        os.environ["DATAGOV_API_KEY"] = "abc"
        self.assertEqual(A.resolve_key("custom://DataGovInAQI"), "abc")
        self.assertEqual(A.resolve_key("custom://DataGovInAQI?api_key={DATAGOV_API_KEY}"), "abc")
        del os.environ["DATAGOV_API_KEY"]
        with self.assertRaises(RuntimeError):
            A.resolve_key("custom://DataGovInAQI")

    def test_browser_user_agent_and_20s_timeout(self):
        s = FakeSession([rec(1)])
        run(s)
        self.assertEqual(s.seen["timeout"], 20)
        self.assertTrue(s.seen["headers"]["User-Agent"].startswith("Mozilla/5.0"))

    def test_logs_status_and_elapsed_per_try_never_key_or_url(self):
        import contextlib, io
        s = FakeSession([rec(1)], script=[Resp(503), requests.RequestException("boom " + SECRET)])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run(s)
        out = buf.getvalue()
        self.assertIn("try=1/3 HTTP 503", out)
        self.assertIn("try=2/3 RequestException after", out)
        self.assertIn("try=3/3 HTTP 200", out)
        self.assertRegex(out, r"in \d+\.\d\ds")
        self.assertNotIn(SECRET, out)
        self.assertNotIn("api-key", out)
        self.assertNotIn("http", out.replace("HTTP", ""))

    def test_class_contract(self):
        c = DataGovInAQI()
        self.assertFalse(c.handles_incrementality())
        os.environ["DATAGOV_API_KEY"] = "abc"
        self.assertTrue(c.nilus_source("custom://DataGovInAQI", "aqi_raw"))


if __name__ == "__main__":
    unittest.main()
