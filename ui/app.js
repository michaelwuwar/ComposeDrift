"use strict";
const $ = selector => document.querySelector(selector);
const boxes = [$("#baseline"), $("#target")];
const id = location.pathname.split("/").includes("composedrift-arm64") ? "composedrift-arm64" : "composedrift";
let en = false, report, revision = 0;
const t = (zh, english) => en ? english : zh;
const message = text => $("output").textContent = text;
function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function translate() {
  document.documentElement.lang = en ? "en" : "zh-CN";
  $("#lang").textContent = t("English", "简体中文");
  document.querySelectorAll("[data-t]").forEach(node => node.textContent = t(...node.dataset.t.split("|")));
  $("#clauses").replaceChildren();
  for (const [a,b,c,d] of policy) {
    add($("#clauses"), "h3", t(a,b));
    add($("#clauses"), "p", t(c,d));
  }
  if (report) render();
}
$("#lang").onclick = () => { en = !en; translate(); };
$("#privacy").onclick = () => $("dialog").showModal();

function reset() {
  revision++;
  report = null;
  $("#downloads").hidden = true;
  $("#results").replaceChildren();
  message("");
}
function load(a, b) {
  reset();
  boxes.forEach((box,i) => {
    const value = i ? b : a;
    box.value = value ? JSON.stringify({services:value}, null, 2) : "";
    box.previousElementSibling.value = "";
  });
}
$("#clear").onclick = () => load();
$("#media").onclick = () => {
  const media = {image:"jellyfin/jellyfin:10.9.11", ports:["127.0.0.1:8096:8096"],
    volumes:["/Volume1/Media:/media:ro","config:/config"], networks:["media"],
    environment:["TZ","PUID"], restart:"unless-stopped"};
  load({media}, {media:{...media,image:"jellyfin/jellyfin:10.10.3",ports:["0.0.0.0:8096:8096"],
    volumes:["/Volume1/Media:/media:rw","config:/config"],environment:["TZ","PUID","PGID"],
    healthcheck:{test:["CMD","curl","-f","http://localhost:8096/health"], interval:"30s"}}});
};
$("#backup").onclick = () => {
  const archive = {image:"restic/restic:0.16.4",volumes:["/Volume1/Photos:/photos:ro","/Volume2/Vault:/vault"],
    restart:"on-failure",environment:["RESTIC_REPOSITORY","RESTIC_PASSWORD_FILE"]};
  load({archive:{...archive,networks:["private"]}}, {archive:{...archive,image:"restic/restic:0.17.3",
    network_mode:"host",privileged:true,cap_add:["SYS_ADMIN"],restart:"always"}});
};

const limit = 2 * 1024 * 1024;
for (const box of boxes) {
  const file = box.previousElementSibling;
  box.oninput = () => { file.value = ""; reset(); };
  let serial = 0;
  box.addEventListener("input", () => serial++);
  file.onchange = async () => {
    const f = file.files[0];
    if (!f) return;
    reset();
    box.value = "";
    const current = ++serial;
    try {
      if (f.size > limit) throw Error();
      const text = await f.text();
      if (current === serial && file.files[0] === f) { reset(); box.value = text; }
    } catch {
      message(t("读取失败，每份最多 2 MiB。","Read failed. Maximum 2 MiB per file."));
    }
  };
}
const fields = ["image","ports","volumes","networks","network_mode","restart","healthcheck","privileged","cap_add"];
function sanitize(box) {
  if (new Blob([box.value]).size > limit) throw Error();
  const services = JSON.parse(box.value)?.services;
  const object = x => x && typeof x === "object" && !Array.isArray(x);
  if (!object(services)) throw Error();
  const clean = Object.create(null);
  for (const [name,s] of Object.entries(services)) {
    if (!object(s)) throw Error();
    const spec = clean[name] = Object.fromEntries(fields.filter(k => Object.hasOwn(s,k)).map(k => [k,s[k]]));
    if (Object.hasOwn(s,"environment")) {
      const env = s.environment;
      if (!object(env) && !Array.isArray(env)) throw Error();
      spec.environment = Array.isArray(env) ? env.map(pair => pair.split("=",1)[0]) : Object.keys(env);
      if (spec.environment.some(k => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(k))) throw Error();
    }
  }
  return {services:clean};
}
function render() {
  const changes = report.changes;
  const count = changes.filter(r => r.risk).length;
  message(t(changes.length+" 项变更 · "+count+" 项高风险",changes.length+" changes · "+count+" high risk"));
  $("#downloads").hidden = false;
  $("#results").replaceChildren();
  if (!changes.length) return;
  const table = add($("#results"),"table","");
  const header = table.insertRow();
  for (const title of t(["服务","项目","基线","目标","检查"],["Service","Field","Baseline","Target","Review"]))
    add(header,"th",title);
  for (const r of changes) {
    const row = table.insertRow();
    if (r.risk) row.className = "risk";
    for (const value of [r.service,t(...r.label.split(" / ")),r.before,r.after,
      r.risk ? t("高风险","High risk") : t("复核","Review")]) row.insertCell().textContent = value;
  }
}
async function request(fmt) {
  const current = revision;
  let body;
  try {
    body = JSON.stringify({baseline:sanitize(boxes[0]),target:sanitize(boxes[1])});
  } catch {
    return message(t("请检查两份 Compose JSON、变量名和大小（每份最多 2 MiB）。","Check both Compose JSON inputs, variable names and size (2 MiB each)."));
  }
  const token = document.cookie.split(";").map(x=>x.trim()).find(x=>x.startsWith("X-Csrf-Token="));
  const login = t("请在 TOS 中重新登录。","Sign in again through TOS.");
  if (!token) return message(login);
  message(t("正在处理…","Working…"));
  try {
    const res = await fetch("/v2/proxy/"+id+"/api/"+fmt, {method:"POST",credentials:"same-origin",
      cache:"no-store",redirect:"error",headers:{"Content-Type":"application/json","X-Csrf-Token":token.slice(13)},body});
    if (current !== revision) return;
    if (res.status === 403) return message(login);
    if (!res.ok) throw Error();
    if (!report) {
      const data = await res.json();
      if (current !== revision) return;
      report = data;
      render();
    } else {
      const blob = await res.blob();
      if (current !== revision) return;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "ComposeDrift."+fmt;
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),1000);
      render();
    }
  } catch {
    if (current === revision) message(t("比较失败。检查 JSON 字段与 TOS 服务。","Request failed. Check JSON fields and TOS service."));
  }
}
$("#compare").onclick = () => { reset(); request("json"); };
document.querySelectorAll("[data-f]").forEach(b => b.onclick = () => request(b.dataset.f));
translate();
