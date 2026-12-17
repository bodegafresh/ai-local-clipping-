"""Server-rendered localhost dashboard with a small vanilla-JS chart."""
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import sqlite3
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

from .analytics import DIMENSIONS, LOCAL_ZONE, account_history, experiment_result, parse_window, post_history, report
from .collector import account_status
from .feedback import TRANSITIONS, list_profiles, transition
from .importer import manual_account, manual_publication
from .models import PLATFORMS, SocialError
from .repository import link, rows, save_account, save_publication

CSS = """
:root{color-scheme:light dark;--bg:#f3f6fa;--panel:#fff;--text:#152739;--muted:#495e6d;
--line:#ced9e3;--accent:#065d55;--soft:#dff4ed;--shadow:0 2px 8px #16395a10}
@media(prefers-color-scheme:dark){:root{--bg:#101820;--panel:#182430;--text:#e8f2f7;--muted:#a7bdca;
--line:#3e5363;--accent:#89ead2;--soft:#203f43;--shadow:none}}
*{box-sizing:border-box}body{background:var(--bg);color:var(--text);margin:0;font:16px/1.55 system-ui,sans-serif}
main,header>div{width:min(1100px,94vw);margin:auto}header{background:var(--panel);border-bottom:1px solid var(--line)}
header>div{padding:1.4rem 0}h1,h2,h3{line-height:1.15}h1{margin:.3rem 0 1rem;font-size:clamp(1.75rem,4vw,2.8rem)}
h2{font-size:1.4rem}nav,form,.filters{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end}
nav{gap:1.2rem}a{color:var(--accent)}input,select,button{font:inherit;border:1px solid var(--line);border-radius:.45rem;
background:var(--panel);color:var(--text);padding:.42rem .55rem;max-width:100%}label{display:grid;gap:.25rem}
button{cursor:pointer}button[type=submit]{background:var(--soft);color:var(--accent);font-weight:650}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}main{padding:1.3rem 0 3rem}.filters,.panel,.stat{
background:var(--panel);border:1px solid var(--line);border-radius:.8rem;padding:1rem;box-shadow:var(--shadow)}
.panel{margin:1rem 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:.8rem;margin:1rem 0}
.stat strong{font-size:1.65rem;display:block}.muted,small{color:var(--muted)}.overflow{overflow:auto}
table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:.55rem .65rem;border-bottom:1px solid var(--line)}
th button{font-weight:700;text-align:left}tr:last-child td{border:0}code{overflow-wrap:anywhere}canvas{width:100%;height:240px}
summary{cursor:pointer}form+form{margin-top:1rem}.alert{border-left:4px solid var(--accent);padding:.6rem 1rem;background:var(--soft)}
"""
JS = r"""
for (const button of document.querySelectorAll('th button[data-column]')) {
  button.addEventListener('click', () => {
    const head = button.closest('th');
    const table = button.closest('table');
    const direction = head.getAttribute('aria-sort') === 'ascending' ? -1 : 1;
    for (const cell of table.querySelectorAll('th[aria-sort]')) cell.removeAttribute('aria-sort');
    head.setAttribute('aria-sort', direction === 1 ? 'ascending' : 'descending');
    const body = table.tBodies[0];
    const column = Number(button.dataset.column);
    const rows = [...body.rows];
    rows.sort((a,b) => {
      const x = a.cells[column].textContent.trim(), y = b.cells[column].textContent.trim();
      if (x === '—' || y === '—') return x === y ? 0 : x === '—' ? 1 : -1;
      return direction * x.localeCompare(y, 'es', {numeric: true});
    });
    body.append(...rows);
  });
}
for (const canvas of document.querySelectorAll('canvas[data-points]')) {
  const series = JSON.parse(canvas.dataset.points);
  const all = series.flatMap(s => s.values);
  if (all.length < 2) continue;
  const first = Math.min(...all.map(p => p[0]));
  const last = Math.max(...all.map(p => p[0]));
  const ceiling = Math.max(1, ...all.map(p => p[1]));
  const ctx = canvas.getContext('2d');
  const colors = ['#14947c', '#4b90df', '#b7653b', '#9b72d0'];
  function render() {
    const dpr = window.devicePixelRatio || 1;
    const r = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, r.width * dpr); canvas.height = Math.max(1, r.height * dpr);
    ctx.scale(dpr,dpr);
    const w = r.width, h = r.height;
    const style = getComputedStyle(canvas);
    const x = t => 50 + (t - first) / Math.max(1,last-first) * (w - 66);
    const y = n => h - 38 - n / ceiling * (h - 58);
    ctx.font = '11px system-ui';
    ctx.fillStyle = style.getPropertyValue('--muted');
    ctx.strokeStyle = style.getPropertyValue('--line');
    for (let i=0; i<=4; i++) {
      const v = ceiling * i / 4;
      ctx.fillText(new Intl.NumberFormat('es-CL',{maximumFractionDigits:2}).format(v), 2, y(v)+4);
      ctx.beginPath();ctx.moveTo(50,y(v));ctx.lineTo(w-16,y(v));ctx.stroke();
    }
    ctx.fillText(new Date(first).toLocaleDateString('es-CL',{timeZone:'America/Santiago'}), 50,h-12);
    ctx.textAlign = 'right';
    ctx.fillText(new Date(last).toLocaleDateString('es-CL',{timeZone:'America/Santiago'}), w-16,h-12);
    ctx.textAlign = 'start';
    series.forEach((s,i) => {
      ctx.strokeStyle = colors[i % colors.length];ctx.fillStyle = ctx.strokeStyle;ctx.lineWidth = 2;
      ctx.setLineDash(i % colors.length === 0 ? [] : [6-i%4,3]);
      ctx.beginPath();s.values.forEach(([t,n],j) => j ? ctx.lineTo(x(t),y(n)) : ctx.moveTo(x(t),y(n)));ctx.stroke();
      for (const [t,n] of s.values) {ctx.beginPath();ctx.arc(x(t),y(n),3,0,Math.PI*2);ctx.fill();}
    });
  }
  new ResizeObserver(render).observe(canvas);
  render();
}
"""


def fmt(value, *, percent=False):
    if value is None or value == "":
        return "—"
    if percent:
        return f"{value:.1%}"
    if isinstance(value, float):
        return f"{value:.2f}"
    return escape(str(value))


def local(date):
    if not date:
        return "—"
    return datetime.fromisoformat(date).astimezone(ZoneInfo(LOCAL_ZONE)).strftime("%d/%m/%Y %H:%M")


def table(headers, data, *, sort=True):
    titles = [
        f'<th scope="col"><button type="button" data-column="{i}">{escape(name)}</button></th>'
        if sort else f'<th scope="col">{escape(name)}</th>'
        for i, name in enumerate(headers)
    ]
    entries = ["<tr>" + "".join(f"<td>{cell}</td>" for cell in line) + "</tr>" for line in data]
    if not entries:
        return '<p class="muted">Aún no hay datos para esta vista.</p>'
    return '<div class="overflow"><table><thead><tr>' + "".join(titles) + "</tr></thead><tbody>" + "".join(entries) + "</tbody></table></div>"


def chart(records, metric, label):
    series = {}
    for row in records:
        key = row["origin"]
        value = row.get(metric)
        if value is not None:
            epoch = datetime.fromisoformat(row["observed_at"]).timestamp() * 1000
            series.setdefault(key, []).append([epoch, value])
    data = [{"origin": k, "values": v} for k, v in series.items()]
    if sum(len(item["values"]) for item in data) < 2:
        return '<p class="muted">Se necesitan al menos dos observaciones para trazar la evolución.</p>'
    payload = escape(json.dumps(data), quote=True)
    origins = escape(", ".join(series))
    return (f'<canvas role="img" aria-label="{escape(label)}" data-points="{payload}"></canvas>'
            f'<p class="muted">Series por procedencia, en orden: {origins}. Consulta los valores en la tabla.</p>')


def filter_posts(posts, query):
    def match(post):
        features = post["features"]
        keys = {"platform": post["platform"], "topic": features.get("topic"), "model": features.get("model"),
                "pipeline": post["pipeline_version"], "hook": features.get("hook_type"), "cta": features.get("cta_type")}
        for key, value in keys.items():
            if query.get(key) and query[key].casefold() not in str(value or "").casefold():
                return False
        date = post["published_local"]
        if query.get("since") and (not date or date[:10] < query["since"]):
            return False
        if query.get("until") and (not date or date[:10] > query["until"]):
            return False
        if query.get("max_duration") and (post["duration"] is None or post["duration"] > float(query["max_duration"])):
            return False
        if query.get("age") == "known" and not post["window_samples"]:
            return False
        return True
    return [post for post in posts if match(post)]


def _hidden(name, value):
    return f'<input type="hidden" name="{escape(name)}" value="{escape(str(value), quote=True)}">'


def _options(values, selected, *, blank=None):
    opts = [f'<option value="">{escape(blank)}</option>'] if blank is not None else []
    for value, label in values:
        mark = " selected" if value == selected else ""
        opts.append(f'<option value="{escape(str(value), quote=True)}"{mark}>{escape(str(label))}</option>')
    return "".join(opts)


def _input(key, label, query, kind="text"):
    return (f'<label>{escape(label)}<input name="{key}" type="{kind}" '
            f'value="{escape(query.get(key, ""), quote=True)}"></label>')


def _form(action, controls, csrf):
    return (f'<form method="post" action="/action">{_hidden("csrf", csrf)}'
            f'{_hidden("action", action)}{controls}</form>')


def dashboard(db, query, csrf, message=None):
    hours = parse_window(query.get("window") or "24h")
    account_id = query.get("account") or None
    dimension = query.get("group") or None
    statistics = report(db, hours, account_id=account_id, dimension=dimension)
    accounts = account_status(db)
    posts = filter_posts(statistics["publications"], query)
    choices = [(item["id"], item["name"] or f'{item["platform"]} · {item["id"][-8:]}') for item in accounts]
    window = query.get("window") or "24h"
    windows = [(x, x) for x in ("1h", "6h", "12h", "24h", "48h", "72h", "7d", "14d", "30d")]
    labels = dict(zip(DIMENSIONS, ("Tema","Duración","Estilo","Gancho","CTA","Modelo","Digest","Prompt","Versión",
                                   "Rostro","Diagrama","Subtítulos","Composición","Día","Hora","Hashtag",
                                   "Fuente efectiva","Perfil de edición","Serie")))
    filters = f"""
    <form class="filters" method="get">
      <label>Cuenta<select name="account">{_options(choices, account_id, blank="Todas")}</select></label>
      <label>Ventana<select name="window">{_options(windows, window)}</select></label>
      <label>Agrupar por<select name="group">{_options(labels.items(), dimension, blank="Sin agrupación")}</select></label>
      <button type="submit">Aplicar</button>
      <details><summary>Filtros de publicaciones</summary><div class="filters">
        {_input('platform','Plataforma',query)}{_input('topic','Tema',query)}{_input('model','Modelo',query)}
        {_input('pipeline','Versión',query)}{_input('hook','Gancho',query)}{_input('cta','CTA',query)}
        {_input('since','Desde',query,'date')}{_input('until','Hasta',query,'date')}
        {_input('max_duration','Duración máxima (s)',query,'number')}
        <label>Antigüedad<select name="age">{_options([('known','Con observación comparable')],query.get('age'),blank='Todas')}</select></label>
      </div></details>
    </form>"""
    post_rows = []
    for post in posts:
        sample = post["latest"] or {}
        url = "/?" + urlencode({"post": post["id"], "window": window, "account": account_id or ""}) + "#historial"
        post_rows.append([
            f'<a href="{escape(url,quote=True)}">{fmt(post["title"] or post["external_id"])}</a>',
            fmt(post["platform"]), local(post["published_at"]), fmt(post["duration"]), fmt(sample.get("views")),
            fmt(sample.get("engagement_rate"), percent=True), fmt(sample.get("followers_per_1000_views")),
            fmt(sample.get("age_hours")),
            fmt(post["features"].get("topic")), fmt(post["features"].get("model")),
            fmt(post["features"].get("hook_type")), fmt(post["features"].get("cta_type")),
            fmt(post["pipeline_version"]),
        ])
    detail = ""
    latest_followers = None
    if query.get("post"):
        series = post_history(db, query["post"])
        chart_views = chart(series, "views", "Evolución de visualizaciones por procedencia")
        chart_engagement = chart(series, "engagement_rate", "Evolución de engagement por procedencia")
        detail = f'<h3>Visualizaciones</h3>{chart_views}<h3>Engagement como proporción</h3>{chart_engagement}'
        detail += table(("Observación", "Procedencia", "Edad (h)", "Vistas", "Variación", "Vistas/h", "Engagement"),
                        [[local(row["observed_at"]), fmt(row["origin"]), fmt(row["age_hours"]), fmt(row["views"]),
                          fmt(row["views_delta"]), fmt(row["incremental_views_per_hour"]),
                          fmt(row["engagement_rate"], percent=True)] for row in series])
    if account_id:
        growth = account_history(db, account_id)
        latest_followers = next((row.get("followers") for row in reversed(growth) if row.get("followers") is not None), None)
        detail += "<h3>Seguidores de la cuenta</h3>" + chart(growth, "followers", "Evolución de seguidores")
        detail += table(("Observación", "Procedencia", "Seguidores", "Variación ~7d", "Variación ~30d"),
                        [[local(row["observed_at"]), fmt(row["origin"]), fmt(row["followers"]),
                          fmt(row["follower_change_7d"]), fmt(row["follower_change_30d"])] for row in growth])
    cohorts = table(("Plataforma", "Procedencia", "Promoción", "Grupo", "n", "Mediana de edad (h)",
                     "Mediana de vistas", "Mediana de engagement", "Mediana de seguidores / mil vistas",
                     "Con conversión / total", "Vistas faltantes"),
                    [[fmt(c["platform"]), fmt(c["origin"]), fmt(c["promoted"]), fmt(c["group"]), fmt(c["n"]),
                      fmt(c["age_hours"]["median"]), fmt(c["statistics"]["views"]["median"]),
                      fmt(c["statistics"]["engagement_rate"]["median"], percent=True),
                      fmt(c["statistics"]["followers_per_1000_views"]["median"]),
                      f'{c["statistics"]["followers_per_1000_views"]["n"]}/{c["n"]}',
                      fmt(c["statistics"]["views"]["missing"])] for c in statistics["cohorts"]])
    account_table = table(("Cuenta", "Plataforma", "Proveedor", "Scopes", "Último éxito", "Estado", "Próxima ventana"),
                          [[fmt(a["name"] or a["id"][-8:]), fmt(a["platform"]), fmt(a["provider"]),
                            fmt(", ".join(json.loads(a["scopes"]))), local(a["last_success"]),
                            fmt(a["last_state"]), local(a["next_window"])] for a in accounts])
    experiment_rows = []
    for row in rows(db, "SELECT id, specification FROM experiments"):
        outcome = experiment_result(db, row["id"], hours)
        spec = outcome["experiment"]
        parts = [f'{x["variant"]} · {x["origin"]} · n={x["n"]} · '
                 f'mediana={x["metrics"][spec["primary"]]["median"]} · '
                 f'IC media={x["metrics"][spec["primary"]]["mean_interval_95_approx"]}'
                 for x in outcome["cohorts"]]
        experiment_rows.append([fmt(spec["hypothesis"]), fmt(", ".join(spec["variants"])), fmt(outcome["assignments"]),
                                "Cerrado" if spec["ends_at"] and datetime.fromisoformat(spec["ends_at"]) <
                                datetime.now(ZoneInfo(LOCAL_ZONE)) else "Abierto", fmt(" / ".join(parts))])
    recommendation_rows = []
    for item in rows(db, """SELECT account_id, created_at, report FROM recommendations
                            WHERE (? IS NULL OR account_id=?) ORDER BY created_at DESC LIMIT 25""",
                     (account_id, account_id)):
        analysis = json.loads(item["report"])
        recommendation_rows.append([local(item["created_at"]), fmt(analysis["summary"]),
                                    fmt(" / ".join(rec["action"] for rec in analysis["recommendations"])),
                                    fmt(" / ".join(analysis["evidence_refs"])), fmt(" / ".join(analysis["limitations"]))])
    profile_rows = []
    for item in list_profiles(db):
        controls = _hidden("id", item["id"]) + _hidden("version", item["version"])
        actions = {"reviewed": "Revisar", "approved": "Aprobar", "active": "Activar", "retired": "Retirar"}
        buttons = "".join(f'<button type="submit" name="target" value="{action}">{actions[action]}</button>'
                          for action in sorted(TRANSITIONS[item["status"]]))
        profile_rows.append([
            fmt(item["id"][-8:]), fmt(item["version"]), fmt(item["status"]), fmt(item["sample_size"]),
            fmt(item["configuration"]), fmt(" → ".join(entry["state"] for entry in item["history"])),
            _form("profile", controls + buttons, csrf) if buttons else "—",
        ])
    admin = _form("account", f'<label>Plataforma<select name="platform">{_options([(i,i) for i in PLATFORMS],"tiktok")}'
                  '</select></label><label>Cuenta<input name="external_id" required></label>'
                  '<label>Nombre<input name="name"></label><button type="submit">Registrar cuenta manual</button>', csrf)
    admin += _form("publication", f'<label>Cuenta<select name="account_id">{_options(choices,account_id)}</select></label>'
                   '<label>ID externo<input name="publication_id"></label><label>URL pública<input name="url"></label>'
                   '<label>Publicada (ISO 8601 con zona)<input name="published_at"></label>'
                   '<label>Título<input name="title"></label><button type="submit">Registrar publicación</button>', csrf)
    admin += _form("link", '<label>ID de publicación<input name="publication_id" required></label>'
                   '<label>ID de versión<input name="clip_id" required></label>'
                   '<button type="submit">Confirmar asociación</button>', csrf)
    admin += f'<p><a href="/report.json?{escape(urlencode({"window":window,"account":account_id or ""}),quote=True)}">Exportar informe JSON</a></p>'
    message_html = f'<p class="alert" role="status">{escape(message)}</p>' if message else ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Analítica social local</title>
<link rel="stylesheet" href="/dashboard.css"><script src="/dashboard.js" defer></script></head>
<body><header><div><h1>Analítica social</h1><nav aria-label="Secciones">
<a href="#publicaciones">Publicaciones</a><a href="#historial">Historial</a><a href="#cohortes">Comparación</a>
<a href="#experimentos">Experimentos</a><a href="#feedback">Feedback</a><a href="#cuentas">Cuentas</a></nav></div></header>
<main>{message_html}{filters}<div class="grid">
<div class="stat"><strong>{len(posts)}</strong>Publicaciones filtradas</div>
<div class="stat"><strong>{statistics["without_window"]}</strong>Sin observación comparable</div>
<div class="stat"><strong>{len(statistics["cohorts"])}</strong>Cohortes comparables</div>
<div class="stat"><strong>{fmt(latest_followers)}</strong>Seguidores de la cuenta seleccionada</div></div>
<section class="panel" id="publicaciones"><h2>Rendimiento por publicación</h2><p class="muted">Última observación disponible. — indica dato desconocido.</p>
{table(("Publicación","Plataforma","Publicada","Duración (s)","Vistas","Engagement","Seguidores / mil vistas","Edad (h)","Tema","Modelo","Gancho","CTA","Versión"),post_rows)}</section>
<section class="panel" id="historial"><h2>Evolución histórica</h2>{detail or '<p>Selecciona una publicación o cuenta para ver su serie.</p>'}</section>
<section class="panel" id="cohortes"><h2>Comparación editorial</h2><p>Ventana {hours} h ± {statistics["tolerance_hours"]:.2f} h.
Comparación descriptiva por procedencia y promoción.</p>{cohorts}</section>
<section class="panel" id="experimentos"><h2>Experimentos</h2>{table(("Hipótesis","Variantes","Asignaciones","Estado","Resultados"),experiment_rows)}</section>
<section class="panel" id="feedback"><h2>Recomendaciones y perfiles</h2>
{table(("Fecha","Resumen","Acciones","Evidencia","Limitaciones"),recommendation_rows)}
{table(("Perfil","Versión","Estado","n","Preferencias","Historial","Acciones"),profile_rows)}</section>
<section class="panel" id="cuentas"><h2>Cuentas y publicaciones</h2>{account_table}{admin}
<p>Conecta y sincroniza TikTok desde la terminal con <code>clips-social account connect tiktok</code> y <code>clips-social sync</code>.
Usa <code>clips-social metrics import</code> para cargar observaciones.</p></section>
</main></body></html>"""


def make_server(repo, port):
    csrf = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def setup(self):
            self.request.settimeout(8)
            super().setup()

        def send(self, status, body, content_type="text/html; charset=utf-8"):
            encoded = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # A no-referrer policy serializes Origin as null on native form POSTs.
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'self'; script-src 'self'; form-action 'self'; "
                             "frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(encoded)

        def allowed_host(self):
            port_number = self.server.server_port
            return self.headers.get("Host") in (f"127.0.0.1:{port_number}", f"localhost:{port_number}")

        def do_GET(self):
            if not self.allowed_host():
                return self.send(403, "Host inválido")
            try:
                url = urlsplit(self.path)
                query = {k: v[-1] for k, v in parse_qs(url.query, max_num_fields=24).items()}
                if url.path == "/dashboard.css":
                    return self.send(200, CSS, "text/css; charset=utf-8")
                if url.path == "/dashboard.js":
                    return self.send(200, JS, "text/javascript; charset=utf-8")
                with repo.connect() as db:
                    if url.path == "/report.json":
                        value = report(db, parse_window(query.get("window", "24h")), account_id=query.get("account") or None)
                        return self.send(200, json.dumps(value, ensure_ascii=False), "application/json; charset=utf-8")
                    if url.path == "/":
                        return self.send(200, dashboard(db, query, csrf))
                return self.send(404, "Página desconocida")
            except (ValueError, TypeError, sqlite3.Error):
                return self.send(400, "No se pudo leer la vista. Verifica los filtros y la base.")

        def do_POST(self):
            if (not self.allowed_host() or self.path != "/action"
                    or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"):
                return self.send(403, "Origen inválido")
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self.send(415, "Formato inválido")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 8192:
                    return self.send(413, "Formulario demasiado grande")
                fields = {k: v[-1] for k, v in parse_qs(self.rfile.read(length).decode(), max_num_fields=16).items()}
                if not hmac.compare_digest(fields.get("csrf", "").encode(), csrf.encode()):
                    return self.send(403, "Sesión del formulario inválida")
                with repo.connect() as db:
                    action = fields["action"]
                    if action == "profile":
                        transition(db, fields["id"], fields["target"], int(fields["version"]))
                    elif action == "publication":
                        save_publication(db, manual_publication(fields.get("account_id"), fields))
                    elif action == "account":
                        save_account(db, manual_account(fields["platform"], fields["external_id"], fields.get("name")))
                    elif action == "link":
                        link(db, fields["publication_id"], fields["clip_id"])
                    else:
                        return self.send(400, "Acción desconocida")
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            except SocialError as exc:
                return self.send(400, escape(str(exc)))
            except (ValueError, TypeError, KeyError, sqlite3.Error):
                return self.send(400, "Verifica los campos y vuelve a intentar.")

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(repo, port):
    if not 1 <= port <= 65535:
        raise SocialError("Puerto inválido", "configuration")
    with make_server(repo, port) as server:
        print(f"Dashboard local: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
