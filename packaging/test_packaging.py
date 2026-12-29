"""Read the actual distribution files independently of the builder."""
import ast
import hashlib
import io
import json
from pathlib import Path
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"index.html", "app.js", "policy.js", "style.css", "composedrift.svg"}


class Archives(unittest.TestCase):
    def unpack(self, data, mode, scripts=()):
        files = {}
        with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as archive:
            for item in archive:
                self.assertTrue(item.name.startswith("./"))
                name = item.name[2:]
                self.assertFalse(name.startswith("/"))
                self.assertNotIn("..", name.split("/"))
                self.assertEqual((item.uid, item.gid), (0, 0))
                self.assertEqual(item.mode, 0o755 if item.isdir() or name in scripts else 0o644, name)
                if item.isdir():
                    continue
                self.assertTrue(item.isfile())
                self.assertNotIn(name, files)
                content = archive.extractfile(item).read()
                self.assertNotIn(b"\x7fELF", content)
                self.assertNotRegex(name.lower(), r"\.(pyc|pyo|so|whl|dll|exe)(\.|$)")
                if name.endswith("/webui.bz2"):
                    self.assertTrue(content.startswith(b"BZh"))
                else:
                    content.decode("utf8")
                    self.assertNotIn(b"\0", content)
                    self.assertNotIn(b"\r", content)
                files[name] = content
        return files

    def verify(self, app, platform, arch):
        path = ROOT / "dist" / f"{app}_1.0.0_{platform}.deb"
        raw = path.read_bytes()
        self.assertEqual(path.with_suffix(".deb.sha256").read_text(),
                         hashlib.sha256(raw).hexdigest() + "  " + path.name + "\n")
        stream = io.BytesIO(raw)
        self.assertEqual(stream.read(8), b"!<arch>\n")
        members = []
        for name in ["debian-binary", "control.tar.xz", "data.tar.xz"]:
            h = stream.read(60)
            self.assertEqual(h[:16].strip().decode(), name)
            self.assertEqual(h[-2:], b"\x60\n")
            length = int(h[48:58])
            members.append(stream.read(length))
            self.assertEqual(len(members[-1]), length)
            if length % 2:
                self.assertEqual(stream.read(1), b"\n")
        self.assertFalse(stream.read())
        self.assertEqual(members[0], b"2.0\n")
        scripts = {"preinst", "postinst", "prerm", "postrm"}
        controls = self.unpack(members[1], "r:xz", scripts)
        self.assertEqual(set(controls), scripts | {"control","md5sums"})
        for script in scripts:
            body = controls[script]
            self.assertTrue(body.startswith(b"#!/bin/bash\nset -eu\n") and body.endswith(b"\n"))
            self.assertNotIn(b"bzip2",body)
            self.assertNotRegex(body, rb"@[A-Z_]+@")
        fields = controls["control"].decode().splitlines()
        for field in [f"Package: {app}", "Version: 1.0.0", f"Architecture: {arch}", "Depends: systemd"]:
            self.assertIn(field,fields)
        files = self.unpack(members[2],"r:xz")
        sums = "".join(f"{hashlib.md5(files[k]).hexdigest()}  {k}\n" for k in sorted(files))
        self.assertEqual(controls["md5sums"].decode(), sums)
        base = "usr/local/" + app + "/"
        expected = ASSETS | {f"init.d/{app}.service",f"init.d/{app}.socket","webui.bz2","config.ini",
            f"{app}.lang",f"images/icons/{app}.svg","app/composedrift_server.py","CHANGELOG.md",
            "licenses/NOTICE","licenses/FrameLedger-LICENSE.txt","licenses/CueWeir-LICENSE.txt"}
        self.assertEqual(set(files), {base+k for k in expected})
        config = json.loads(files[base+"config.ini"])
        for k in ["id","user","package","system_id"]:
            self.assertEqual(config[k], app)
        self.assertEqual(config["platform"],platform)
        self.assertEqual(config["path"],f"/{app}/")
        self.assertEqual(config["version"],"1.0.0")
        self.assertEqual(config["help"], "https://michaelwuwar.github.io/portfolio/composedrift/help/")
        for ext in ["socket","service"]:
            unit = files[base+f"init.d/{app}.{ext}"]
            self.assertIn(hashlib.sha256(unit).hexdigest().encode(),controls["postinst"])
            if ext == "socket":
                self.assertIn(f"ListenStream=/var/api/{app}.sock\n".encode(),unit)
                self.assertIn(b"SocketMode=0660",unit)
            else:
                self.assertIn(f"User={app}\n".encode(),unit)
                self.assertIn(f"ExecStart=/usr/bin/python3 -IB /{base}app/composedrift_server.py {app}\n".encode(),unit)
                self.assertIn(b"RestrictAddressFamilies=AF_UNIX",unit)
        source = files[base+"app/composedrift_server.py"]
        self.assertEqual(source, (ROOT / "app/composedrift_server.py").read_text(encoding="utf8").encode())
        ast.parse(source, feature_version=(3,10))
        self.assertNotIn(b"docker.sock",source)
        web = self.unpack(files[base+"webui.bz2"], "r:bz2")
        self.assertEqual(set(web), ASSETS)
        for asset in ASSETS:
            self.assertEqual(files[base+asset], web[asset])
            self.assertEqual(web[asset],(ROOT/"ui"/asset).read_text(encoding="utf8").encode())
        self.assertIn(b"https://michaelwuwar.github.io/portfolio/composedrift/privacy/", web["index.html"])

    def test_amd64(self):
        self.verify("composedrift","x86_64","amd64")

    def test_arm64(self):
        self.verify("composedrift-arm64","aarch64","arm64")

    def test_docs(self):
        site = ROOT/"site/composedrift"
        self.assertIn("docker compose config --format json",(site/"help/index.html").read_text(encoding="utf8"))
        policy = (site/"privacy/index.html").read_text(encoding="utf8")
        js = (ROOT/"ui/policy.js").read_text(encoding="utf8")
        clauses = json.loads(js.removeprefix("const policy = ").strip().removesuffix(";"))
        self.assertEqual([row[1] for row in clauses], ["Retention Period","User Rights","Security Measures",
                                                       "Third-Party Sharing","Deletion Channel"])
        for row in clauses:
            for text in row:
                self.assertIn(text,policy)


if __name__ == "__main__":
    unittest.main()
