"""Single bilingual policy source for the WebUI and GitHub Pages."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = [
    ["保留期限", "Retention Period",
     "输入和结果仅在页面内存中保留至清空、刷新或关闭。NAS 仅在请求期间处理快照。下载文件由您保留，系统日志期限由 TOS 管理。",
     "Inputs and results stay in page memory until cleared, reloaded or closed. The NAS processes snapshots for the request only. Downloads remain until you delete them. TOS controls system log retention."],
    ["用户权利", "User Rights",
     "您可查看、更正或清空输入，导出报告，或联系管理员撤销应用访问权限。",
     "Review, correct or clear inputs, export reports or ask your administrator to revoke application access."],
    ["安全措施", "Security Measures",
     "仅使用脱敏快照。浏览器在发送前移除环境变量值。其他字段可能包含敏感信息。非特权服务通过本地 Unix 套接字接收 TOS 代理请求，检查会话 Cookie 和 CSRF 令牌，不写入快照，不访问 Docker。",
     "Use sanitized snapshots only. The browser removes environment values before transmission. Other fields may contain sensitive information. A non-root service receives TOS proxy requests over a local Unix socket and checks session cookies and CSRF tokens. It saves no snapshots and has no Docker integration."],
    ["第三方共享", "Third-Party Sharing",
     "应用不向第三方发送快照，无广告或分析。主动打开在线帮助或政策时，GitHub Pages 会接收 IP 等连接信息。支持邮件内容会与维护者和邮件服务商共享。",
     "No snapshots go to third parties. There are no ads or analytics. Opening online help or policy shares connection details such as your IP with GitHub Pages. Support emails share their contents with the maintainer and mail providers."],
    ["删除渠道", "Deletion Channel",
     "清空页面并删除本地下载。系统日志请联系 NAS 管理员。删除支持邮件请将工单号发送至 warlinestudio@gmail.com，勿附凭据。",
     "Clear the page and delete local downloads. Ask the NAS administrator about system logs. For support email deletion, send a ticket ID to warlinestudio@gmail.com without credentials."],
]
GUIDE = [
    ["准备快照", "Prepare snapshots",
     "升级前后分别运行 docker compose config --format json。在可信环境中移除密钥、凭据和敏感路径，环境变量仅保留名称。切勿上传 .env 或 YAML。",
     "Run docker compose config --format json for both versions. In a trusted environment remove credentials, secrets and sensitive paths. Keep environment names only. Never upload .env or YAML."],
    ["对照", "Compare",
     "登录 TOS，打开应用，粘贴或选择两份 JSON（每份最多 2 MiB），点击比较。可先用示例练习。",
     "Sign in to TOS and open ComposeDrift. Paste or select two JSON files up to 2 MiB each and choose Compare. Try the samples first."],
    ["审查范围", "Review scope",
     "仅比较服务增删、镜像、端口、挂载、网络、重启、健康检查、特权、主机网络、附加能力和环境变量名。健康检查命令变化会标记但内容隐藏。高风险标记仅覆盖新增特权、主机网络及能力。",
     "Checks service additions and removals, images, ports, mounts, networks, restart, healthchecks, privilege, host mode, capabilities and environment names. Healthcheck commands are compared but hidden. High risk marks new privilege, host mode and capabilities only."],
    ["回滚", "Rollback",
     "导出 HTML 检查单或 JSON、CSV 报告。升级前保留原配置、镜像摘要和可恢复的备份。应用不会执行升级、回滚或访问 Docker。",
     "Export an HTML checklist or JSON or CSV report. Keep original configuration, image digests and tested backups. ComposeDrift never performs upgrades or rollbacks or accesses Docker."],
]


def generate():
    (ROOT / "ui/policy.js").write_text("const policy = " + json.dumps(POLICY, ensure_ascii=False, indent=2)
                                      + ";\n", encoding="utf8", newline="\n")
    for slug, title, sections, link in [
        ("privacy", "隐私政策 / Privacy Policy", POLICY, '<a href="../help/">帮助 / Help</a>'),
        ("help", "使用帮助 / Help", GUIDE, '<a href="../privacy/">隐私政策 / Privacy Policy</a>'),
    ]:
        page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>ComposeDrift · {title}</title>
<style>body{{background:#101924;color:#eff7ff;font:17px/1.7 system-ui;margin:4rem auto;padding:0 6%;max-width:46rem;overflow-wrap:anywhere}}a,h2{{color:#67e5c8}}p[lang]{{color:#bdcce1}}</style>
<main>michaelwu · ComposeDrift 1.0.0 · 2026-12-30<h1>{title}</h1>
"""
        for zh, en, a, b in sections:
            page += f'<h2>{zh} / {en}</h2><p>{a}</p><p lang="en">{b}</p>\n'
        path = ROOT / "site/composedrift" / slug / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page + link + "</main></html>\n", encoding="utf8", newline="\n")
