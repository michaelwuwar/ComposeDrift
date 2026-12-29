import csv
import io
import json
from pathlib import Path
import socket
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import composedrift_server as cd


def snap(**service):
    return {"services": {"nas": service}}


def changes(a, b):
    return {x["field"]: x for x in cd.compare(a, b)["changes"]}


class Comparison(unittest.TestCase):
    def test_order(self):
        a = snap(image="repo:1", ports=[{"target": 80, "published": "88"}, "443:443"],
                 networks={"lan": {"aliases": ["www"], "ipv4_address": "10.0.0.5"}, "vpn": None},
                 volumes=["x:/x", {"target": "/y", "source": "y"}],
                 environment={"A": "one", "B": None}, cap_add=["SYS_ADMIN", "CHOWN"],
                 healthcheck={"test": ["CMD", "true"], "interval": "2s"})
        b = json.loads(json.dumps(a), object_pairs_hook=lambda pairs: dict(reversed(pairs)))
        for k in ["ports", "volumes", "cap_add"]:
            b["services"]["nas"][k].reverse()
        self.assertEqual(changes(a, b), {})

    def test_ports_image_mount(self):
        for key, old, new in [
            ("image", "a:1", "a:2"), ("image", "a@sha256:aaa", "a@sha256:bbb"),
            ("ports", ["80:80"], ["81:80"]),
            ("ports", [{"host_ip": "127.0.0.1", "target": 80}], [{"host_ip": "0.0.0.0", "target": 80}]),
            ("volumes", ["x:/x:ro"], ["x:/x:rw"]),
            ("volumes", [{"source": "a", "target": "/m", "read_only": True}],
                        [{"source": "a", "target": "/m", "read_only": False}]),
            ("volumes", ["x:/m"], ["y:/m"]), ("networks", ["lan"], ["public"]),
            ("restart", "always", "unless-stopped"), ("healthcheck", {"interval":"10s"}, {"interval":"5s"})
        ]:
            with self.subTest(key=key, old=old):
                self.assertEqual(list(changes(snap(**{key: old}), snap(**{key: new}))), [key])

    def test_risks(self):
        a = snap(cap_add=["CHOWN"])
        b = snap(privileged=True, cap_add=["SYS_ADMIN", "CHOWN"], network_mode="host")
        self.assertEqual({k for k, r in changes(a,b).items() if r["risk"]},
                         {"privileged", "cap_add", "network_mode"})
        self.assertFalse(any(r["risk"] for r in changes(b,a).values()))
        self.assertTrue(changes({"services": {}}, b)["privileged"]["risk"])
        self.assertIn("service", changes(a, {"services": {}}))

    def test_names_only(self):
        a = snap(environment={"DB_KEY":"never-show", "TZ":"UTC"})
        b = snap(environment=["TZ=GMT", "DB_KEY=abc=never-show"])
        self.assertFalse(changes(a,b))
        r = cd.compare(a, snap(environment=["TOKEN=never-show"]))
        for fmt in cd.TYPES:
            body = cd.export(r,fmt)
            self.assertNotIn(b"never-show",body)
            self.assertIn(b"DB_KEY",body)
            self.assertIn(b"TOKEN",body)

    def test_reject(self):
        for invalid in ["PASSWORD=oops", ["X bad"], {"A=oops": None}, [5]]:
            with self.assertRaises(ValueError):
                cd.compare(snap(), snap(environment=invalid))
        for bad in [{}, {"services": []}, snap(privileged="false"), snap(cap_add="ALL")]:
            with self.assertRaises(ValueError):
                cd.compare(snap(), bad)

    def test_exports(self):
        r = cd.compare(snap(), snap(image="=1+1", healthcheck={"test":["CMD","secret"]}))
        self.assertEqual(json.loads(cd.export(r,"json")), r)
        rows = list(csv.reader(io.StringIO(cd.export(r,"csv").decode("utf-8-sig"))))
        self.assertEqual(rows[1][3], "'=1+1")
        self.assertEqual(rows[-1][-1], cd.STEPS[-1])
        for fmt in cd.TYPES:
            self.assertNotIn(b"secret",cd.export(r,fmt))
        page = cd.export(cd.compare(snap(),snap(image="<script>alert(1)</script>")),"html").decode()
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;",page)
        self.assertIn(cd.TITLE,page)
        self.assertEqual(page.count('type="checkbox"'),len(cd.STEPS))


class Proxy(unittest.TestCase):
    def post(self, route="/api/json", cookie="TMSESSNAME=s; X-Csrf-Token=t", token="t", extra="", body=None):
        if body is None:
            body = json.dumps({"baseline":snap(),"target":snap(environment=["TOKEN=omitted"])}).encode()
        headers = (f"POST {route} HTTP/1.0\r\nCookie: {cookie}\r\nX-Csrf-Token: {token}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n{extra}\r\n")
        client, server = socket.socketpair()
        with client, server:
            client.settimeout(3)
            client.sendall(headers.encode()+body)
            cd.Handler(server, "", SimpleNamespace(app_id="composedrift-arm64"))
            server.shutdown(socket.SHUT_WR)
            with client.makefile("rb") as stream:
                response = stream.read()
            self.assertNotIn(b"omitted", response)
            return response

    def test_routes(self):
        for fmt in cd.TYPES:
            for prefix in ["", "/composedrift-arm64", "/v2/proxy/composedrift-arm64"]:
                response = self.post(prefix + "/api/" + fmt)
                self.assertIn(b"200 OK", response)
                self.assertIn(b"private, no-store", response)
                self.assertIn(b"TOKEN",response)
        self.assertIn(b"404", self.post("/v2/proxy/composedrift/api/json"))

    def test_denied(self):
        for kwargs in [dict(token="bad"), dict(cookie="X-Csrf-Token=t"), dict(cookie="TMSESSNAME=s"),
                       dict(cookie="TMSESSNAME=s; X-Csrf-Token=t; X-Csrf-Token=t"),
                       dict(extra="Sec-Fetch-Site: cross-site\r\n"), dict(extra="X-Csrf-Token: t\r\n")]:
            self.assertIn(b"403", self.post(**kwargs))
        self.assertIn(b"400", self.post(body=b"{omitted"))
        self.assertIn(b"413", self.post(body=b""))

    def test_activation_contract(self):
        listener = MagicMock(family=1)
        listener.getsockname.return_value = "/var/api/composedrift.sock"
        with patch.dict(cd.os.environ, LISTEN_PID=str(cd.os.getpid()), LISTEN_FDS="1"), \
             patch.object(socket,"AF_UNIX",1,create=True), patch.object(socket,"socket",return_value=listener) as sock, \
             patch.object(cd.Server,"serve_forever") as serve:
            cd.main("composedrift")
            sock.assert_called_once_with(fileno=3)
            serve.assert_called_once()
            with self.assertRaises(ValueError):
                cd.main("composedrift-arm64")


if __name__ == "__main__":
    unittest.main()
