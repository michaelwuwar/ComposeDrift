"""ComposeDrift 1.0.0. Request-local comparisons on a systemd-owned Unix socket."""
import csv
import hmac
import html
import io
import json
import os
import re
import socket
import socketserver
import sys
from http.server import BaseHTTPRequestHandler

LIMIT = 4 * 1024 * 1024
FIELDS = {
    "service": "服务 / Service",
    "image": "镜像 / Image",
    "ports": "端口 / Ports",
    "volumes": "挂载 / Mounts",
    "networks": "网络 / Networks",
    "network_mode": "网络模式 / Network mode",
    "restart": "重启策略 / Restart",
    "healthcheck": "健康检查 / Healthcheck",
    "privileged": "特权 / Privileged",
    "cap_add": "新增能力 / Capabilities",
    "environment": "环境变量名 / Environment names",
}
STEPS = [
    "记录原镜像摘要并保留基线配置。 / Record original image digests and keep the baseline configuration.",
    "暂停写入，备份卷和数据库并测试恢复。 / Pause writes, back up volumes and databases, and test restore.",
    "核准端口、权限、挂载和变量名变化。 / Approve port, privilege, mount and environment name changes.",
    "升级后验证健康检查、连接和数据读写。 / Verify health, connectivity and data access after upgrading.",
    "失败时停止新服务，按需恢复数据，使用原镜像和配置重新部署并复测。 / On failure stop new services, restore data as needed, redeploy original images and configuration, then retest.",
]
TITLE = "升级回滚检查单 / Upgrade & Rollback Checklist"


def require(ok):
    if not ok:
        raise ValueError("Invalid snapshot")


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def names(value):
    if isinstance(value, dict):
        items = value.keys()
    else:
        require(isinstance(value, list) and all(isinstance(x, str) for x in value))
        items = (x.partition("=")[0] for x in value)
    result = sorted(set(items))
    require(all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x) for x in result))
    return result


def normalize(service):
    require(isinstance(service, dict))
    result = {"environment": names(service.get("environment", {}))}
    for key, default in (("image", ""), ("network_mode", ""), ("restart", "no"), ("privileged", False)):
        value = service.get(key, default)
        require(type(value) is type(default))
        result[key] = value
    for key in ("ports", "volumes", "cap_add"):
        values = service.get(key, [])
        require(isinstance(values, list))
        if key == "cap_add":
            require(all(isinstance(x, str) for x in values))
            values = set(x.upper() for x in values)
        else:
            require(all(type(x) in (str, dict, int) for x in values))
        result[key] = sorted(values, key=dump)
    nets = service.get("networks", {})
    if isinstance(nets, list):
        require(all(isinstance(x, str) for x in nets))
        nets = dict.fromkeys(nets)
    require(isinstance(nets, dict))
    result["networks"] = {k: v or {} for k, v in nets.items()}
    health = service.get("healthcheck", {})
    require(isinstance(health, dict))
    result["healthcheck"] = health
    return result


def snapshot(data):
    require(isinstance(data, dict) and isinstance(data.get("services"), dict))
    require(len(data["services"]) <= 1000)
    result = {}
    for name, spec in data["services"].items():
        require(re.fullmatch(r"[a-zA-Z0-9_.-]{1,255}", name))
        result[name] = normalize(spec)
    return result


def display(key, value):
    if value is None:
        return "—"
    if key == "healthcheck" and "test" in value:
        value = dict(value, test="[隐藏 / hidden]")
    return value if isinstance(value, str) else dump(value)


def compare(baseline, target):
    old, new = snapshot(baseline), snapshot(target)
    defaults = normalize({})
    changes = []
    for name in sorted(old.keys() | new.keys()):
        a, b = old.get(name, {}), new.get(name, {})
        for key, label in FIELDS.items():
            if key == "service":
                left, right = ("✓" if x else None for x in (a, b))
            else:
                left, right = a.get(key), b.get(key)
                if (not a or not b) and (a or b)[key] == defaults[key]:
                    continue
            if left == right:
                continue
            regression = ((key == "privileged" and right is True)
                          or (key == "network_mode" and right == "host")
                          or (key == "cap_add" and bool(set(right or []) - set(left or []))))
            changes.append(dict(service=name, field=key, label=label, before=display(key, left),
                                after=display(key, right), risk=regression))
    return {"title": TITLE, "changes": changes, "checklist": STEPS}


HEADERS = ["服务 / Service", "项目 / Field", "基线 / Baseline", "目标 / Target", "检查 / Review"]


def export(report, fmt):
    if fmt == "json":
        return dump(report).encode()
    rows = [[r["service"], r["label"], r["before"], r["after"],
             "高风险 / High risk" if r["risk"] else "复核 / Review"] for r in report["changes"]]
    if fmt == "csv":
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow(HEADERS)
        for row in rows:
            writer.writerow(["'" + x if x.lstrip().startswith(("=", "+", "-", "@")) else x for x in row])
        writer.writerows(["", "☐", "", "", step] for step in STEPS)
        return buf.getvalue().encode("utf-8-sig")
    require(fmt == "html")
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>' + TITLE +
            '</title><style>body{font:16px/1.6 system-ui;margin:5%;color:#183447}'
            'table{border-collapse:collapse;width:100%;table-layout:fixed}td,th{padding:8px;'
            'border:1px solid #abc;overflow-wrap:anywhere}th{background:#def}label{display:block;'
            'margin:1em 0}tr{break-inside:avoid}</style><h1>' + TITLE + '</h1><table><tr>')
    page += "".join("<th>" + x + "</th>" for x in HEADERS) + "</tr>"
    for row in rows:
        page += "<tr>" + "".join("<td>" + html.escape(x) + "</td>" for x in row) + "</tr>"
    page += "</table>" + "".join('<label><input type="checkbox"> ' + x + "</label>" for x in STEPS)
    return (page + "</html>").encode()


def authorized(headers):
    if headers.get_all("Sec-Fetch-Site", []) not in ([], ["same-origin"], ["none"]):
        return False
    cookies = {}
    for line in headers.get_all("Cookie", []):
        for pair in line.split(";"):
            key, _, value = pair.strip().partition("=")
            if key in ("TMSESSNAME", "X-Csrf-Token"):
                if key in cookies or not value.strip():
                    return False
                cookies[key] = value
    tokens = headers.get_all("X-Csrf-Token", [])
    return (len(cookies) == 2 and len(tokens) == 1 and tokens[0].isascii()
            and cookies["X-Csrf-Token"].isascii() and hmac.compare_digest(tokens[0], cookies["X-Csrf-Token"]))


TYPES = {"json": "application/json", "html": "text/html", "csv": "text/csv"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=b'{"error":"Request rejected"}', fmt="json"):
        self.send_response(status)
        self.send_header("Content-Type", TYPES[fmt] + "; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not authorized(self.headers):
            return self.reply(403)
        app = self.server.app_id
        route, _, fmt = self.path.rpartition("/")
        if route not in ("/api", f"/{app}/api", f"/v2/proxy/{app}/api") or fmt not in TYPES:
            return self.reply(404)
        try:
            require(self.headers.get_content_type() == "application/json")
            require("Transfer-Encoding" not in self.headers)
            size, = self.headers.get_all("Content-Length", [])
            length = int(size)
            if not 0 < length <= LIMIT:
                return self.reply(413)
            body = self.rfile.read(length)
            require(len(body) == length)
            data = json.loads(body.decode("utf-8"))
            require(isinstance(data, dict))
            output = export(compare(data["baseline"], data["target"]), fmt)
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            return self.reply(400)
        self.reply(200, output, fmt)


class Server(socketserver.TCPServer):
    # TCPServer supplies stream dispatch only. Never create or bind a TCP socket.
    def __init__(self, listener, app_id):
        socketserver.BaseServer.__init__(self, listener.getsockname(), Handler)
        self.socket = listener
        self.app_id = app_id

    def get_request(self):
        conn, addr = self.socket.accept()
        conn.settimeout(15)
        return conn, addr

    def handle_error(self, request, client_address):
        # Never log request contents, cookies or exception details.
        pass


def main(app_id):
    require(app_id in ("composedrift", "composedrift-arm64"))
    require(os.environ.get("LISTEN_PID") == str(os.getpid()) and os.environ.get("LISTEN_FDS") == "1")
    listener = socket.socket(fileno=3)
    require(listener.family == socket.AF_UNIX and listener.getsockname() == f"/var/api/{app_id}.sock")
    require(listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN))
    with Server(listener, app_id) as server:
        server.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1])
