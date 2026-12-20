"""Static review controls, portable across browser sessions."""

from __future__ import annotations

from html import escape
import json

from ..checkpoints import fingerprint


def review_controls(plan: dict, version: str) -> tuple[str, str, str]:
    data = json.dumps({
        "schema_version": plan["schema_version"], "source_sha256": plan["source_sha256"],
        "duration": plan["duration"], "review_base_version": version,
        "review_plan_sha256": fingerprint(plan), "decisions": plan["decisions"],
    }, ensure_ascii=False).replace("<", "\\u003c")
    bars = []
    for item in plan["decisions"]:
        start, end, duration = item["start"], item["end"], plan["duration"]
        label = escape(f"{item['category']} {start:.2f}–{end:.2f}", quote=True)
        bars.append(f"<span class='{item['action']}' title='{label}' "
                    f"style='left:{start/duration*100:.4f}%;width:{(end-start)/duration*100:.4f}%'></span>")
    top = (f"<div class='timeline' aria-label='Línea temporal'>{''.join(bars)}</div>"
           "<p>Verde: conservado · naranja: corte · amarillo: pendiente · azul: protegido</p>"
           "<label>Categoría <select id='category'><option value=''>Selecciona</option></select></label> "
           "<button id='keep-category'>Conservar pendientes</button> "
           "<button id='trim-category'>Acortar pendientes</button>"
           "<p><label><input type='checkbox' id='confirm-visual'>"
           "Revisé la imagen de los intervalos que marco para recortar</label></p>"
           "<button id='export-plan'>Exportar decisiones JSON</button><output id='review-status'></output>")
    bottom = f"<script id='review-data' type='application/json'>{data}</script>" + """
<script>
const plan = JSON.parse(document.querySelector('#review-data').textContent);
const rows = [...document.querySelectorAll('tr[data-decision]')];
const category = document.querySelector('#category');
for (const name of new Set(plan.decisions.map(d => d.category))) {
  const option = document.createElement('option');
  option.textContent = name;
  category.append(option);
}
function bulk(action) {
  for (const [i, row] of rows.entries()) {
    const decision = plan.decisions[i];
    if (decision.action === 'REVIEW' && decision.category === category.value) {
      row.querySelector('select').value = action;
    }
  }
}
document.querySelector('#keep-category').onclick = () => bulk('KEEP');
document.querySelector('#trim-category').onclick = () => bulk('SHORTEN');
document.querySelector('#export-plan').onclick = () => {
  const status = document.querySelector('#review-status');
  const changed = [];
  for (const [i, row] of rows.entries()) {
    const original = plan.decisions[i];
    const action = row.querySelector('select').value;
    const [start, end] = [...row.querySelectorAll('input')].map(x => x.valueAsNumber);
    if (action === original.action && start === original.start && end === original.end) continue;
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start || end > plan.duration) {
      status.textContent = ' Corrige los límites del intervalo.';
      return;
    }
    changed.push({...original, action, start, end});
  }
  if (!changed.length) {
    status.textContent = ' No hay cambios que exportar.';
    return;
  }
  const confirmed = document.querySelector('#confirm-visual').checked;
  const file = new Blob([JSON.stringify({...plan, decisions:changed, confirm_visual_review:confirmed}, null, 2)],
                        {type:'application/json'});
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'reviewed-plan.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  status.textContent = ' Plan exportado.';
};
</script>"""
    css = ("input[type=number]{width:6rem}.timeline{height:1.25rem;position:relative;background:#4d736a}"
           ".timeline span{position:absolute;height:100%;min-width:2px}"
           ".REMOVE,.SHORTEN{background:#d47648}.REVIEW{background:#e5c963}.KEEP{background:#548ba8}")
    return css, top, bottom


def row_controls(decision) -> str:
    actions = "".join(f'<option{" selected" if action == decision.action else ""}>{action}</option>'
                      for action in ("KEEP", "REMOVE", "SHORTEN", "REVIEW"))
    return (f'<select aria-label="Acción">{actions}</select> '
            f'<input aria-label="Inicio" type="number" step="any" value="{decision.start}"> '
            f'<input aria-label="Final" type="number" step="any" value="{decision.end}">')
