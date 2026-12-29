"""Build reproducible TOS packages. Archive helpers adapted from CueWeir and FrameLedger (MIT)."""
import hashlib
import io
import json
import lzma
import tarfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = "1.0.0"
TARGETS = {"amd64": ("x86_64", "composedrift"), "arm64": ("aarch64", "composedrift-arm64")}
LANGUAGES = (
    "zh-cn zh-hk en-us ko-kr ja-jp de-de fr-fr it-it es-es hu-hu pl-pl tr-tr ru-ru pt-pt "
    "cs-cz da-dk nl-nl nb-no sv-se el-gr ro-ro th-th vi-vn id-id ar-sa he-il"
).split()


def tar_bytes(files, *, web=False):
    """Use explicit ownership and modes even on Windows and DrvFS mounts."""
    buf = io.BytesIO()
    parents = {p.as_posix() for name in files for p in PurePosixPath(name).parents if str(p) != "."}
    names = sorted(parents | set(files))
    with tarfile.open(
        fileobj=buf, mode="w:bz2" if web else "w", format=tarfile.GNU_FORMAT
    ) as archive:
        for name in names:
            item = tarfile.TarInfo("./" + name)
            item.uid = item.gid = 0
            item.mtime = 0  # Deterministic archive metadata, independent of the build host.
            item.uname = item.gname = "root"
            if name in parents:
                item.type, item.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(item)
            else:
                item.mode, content = files[name]
                item.size = len(content)
                archive.addfile(item, io.BytesIO(content))
    return buf.getvalue()


def deb_bytes(control, files):
    # Debian 2.0 format. No dependency on the host's chmod semantics or a root build.
    out = io.BytesIO()
    out.write(b"!<arch>\n")
    for name, body in (
        ("debian-binary", b"2.0\n"),
        ("control.tar.xz", control),
        ("data.tar.xz", files),
    ):
        if isinstance(body, dict):
            body = lzma.compress(tar_bytes(body), format=lzma.FORMAT_XZ, preset=3)
        header = f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(body):<10}" + chr(96) + "\n"
        out.write(header.encode("ascii"))
        out.write(body)
        if len(body) % 2:
            out.write(b"\n")
    return out.getvalue()


def language():
    sections = []
    for tag in LANGUAGES:
        zh = tag == "zh-cn"
        desc = "Docker Compose 升级变更对照与回滚检查台" if zh else "Compare Docker Compose upgrades and plan rollback."
        note = "支持双语检查单及 JSON、CSV 导出。" if zh else "Bilingual checklist, JSON and CSV exports."
        warning = "仅使用脱敏 JSON，不访问 Docker。" if zh else "Use sanitized JSON only. No Docker access."
        sections.append(f'[{tag}]\nname = "ComposeDrift"\nauth = "michaelwu"\n'
                        f'descript = "{desc}"\nrelease_note = "{note}"\nimportant = "{warning}"\n')
    return "\n".join(sections).encode()


def read(path):
    return (ROOT / path).read_text(encoding="utf8").encode()


def package(arch):
    platform, app = TARGETS[arch]
    base = "usr/local/" + app + "/"
    config = dict(
        id=app, package=app, system_id=app, user=app, application_type="deb",
        platform=platform, version=VERSION, publisher="michaelwu",
        icon=f"/images/icons/{app}.svg", help="https://michaelwuwar.github.io/portfolio/composedrift/help/",
        beta=False, low_version="7.0", category=["Utilities"], exec=True, type="iframe",
        path=f"/{app}/", width=1180, height=760, resize=True, maxmin=True,
        allow_open_in_mobile=False, relation=[],
    )

    def render(name):
        body = read("packaging/templates/" + name).replace(b"@ID@", app.encode())
        if name == "postinst":
            for kind in ("service", "socket"):
                digest = hashlib.sha256(render("app." + kind)).hexdigest()
                body = body.replace(f"@{kind.upper()}_HASH@".encode(), digest.encode())
        return body

    assets = {name: (0o644, read("ui/" + name)) for name in
              ("index.html", "app.js", "policy.js", "style.css", "composedrift.svg")}
    payload = {
        **assets,
        "webui.bz2": (0o644, tar_bytes(assets, web=True)),
        "config.ini": (0o644, (json.dumps(config, indent=2) + "\n").encode()),
        f"{app}.lang": (0o644, language()),
        f"images/icons/{app}.svg": assets["composedrift.svg"],
        "app/composedrift_server.py": (0o644, read("app/composedrift_server.py")),
        "CHANGELOG.md": (0o644, read("CHANGELOG.md")),
        **{f"init.d/{app}.{ext}": (0o644, render("app." + ext)) for ext in ("service", "socket")},
        **{"licenses/" + name: (0o644, read("packaging/" + name))
           for name in ("CueWeir-LICENSE.txt", "FrameLedger-LICENSE.txt", "NOTICE")},
    }
    files = {base + key: value for key, value in payload.items()}
    fields = f"""Package: {app}
Version: {VERSION}
Architecture: {arch}
Section: utils
Priority: optional
Maintainer: michaelwu <warlinestudio@gmail.com>
Depends: systemd
Description: Docker Compose upgrade and rollback review for TOS 7
 Compare sanitized Compose JSON snapshots and export bilingual checklists.
"""
    controls = {name: (0o755, render(name)) for name in ("preinst", "postinst", "prerm", "postrm")}
    controls["control"] = (0o644, fields.encode())
    sums = [hashlib.md5(data, usedforsecurity=False).hexdigest() + "  " + name + "\n"
            for name, (_, data) in sorted(files.items())]
    controls["md5sums"] = (0o644, "".join(sums).encode())
    return deb_bytes(controls, files)


def build():
    from docs import generate
    generate()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for arch, (platform, app) in TARGETS.items():
        data = package(arch)
        path = dist / f"{app}_{VERSION}_{platform}.deb"
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        path.with_suffix(".deb.sha256").write_bytes(f"{digest}  {path.name}\n".encode())
        print(path.name, len(data), digest)


if __name__ == "__main__":
    build()


