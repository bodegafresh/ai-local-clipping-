from dataclasses import fields
from difflib import SequenceMatcher
import csv
import json
from pathlib import Path
import re

from ..checkpoints import file_hash
from .models import (
    AccountSnapshot, EditorialFeatures, GeneratedClip, MetricCapabilities, PipelineRun, PLATFORMS,
    PublicationSnapshot, SocialAccount, SocialError, SocialPublication, VIDEO_METRICS, ACCOUNT_COUNTS,
    identifier, metrics, number, public_url, utc,
)
from .repository import encode, rows, save_account, save_clip, save_publication, save_run, save_snapshot


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def ingest_clips(db, path: Path) -> dict:
    path = path.expanduser().resolve()
    data = read_json(path)
    if not isinstance(data, dict):
        raise SocialError("Se requiere un objeto de exportación de clips")
    manifest = isinstance(data.get("clips"), list) and "fuente" in data
    report = isinstance(data.get("run_id"), str) and not manifest
    if not manifest and not report:
        for candidate in (path.parent / "clips.json", path.parent.parent / "clips.json"):
            if candidate.is_file() and re.fullmatch(r"clip_\d+", path.stem):
                return _ingest_manifest(db, candidate, read_json(candidate), only=path.stem)

    if manifest:
        return _ingest_manifest(db, path, data)
    if report:
        save_run(db, PipelineRun(data["run_id"], _date(data.get("finished_at")), None, {}), utc())
        return {"run_id": data["run_id"], "clips": []}
    if not any(key in data for key in ("titulo_corto", "titulo", "publicacion")):
        raise SocialError("El archivo no parece ser clips.json, clip_XX.json ni clips.run.json")
    identity = data.get("trazabilidad") or {}
    render = path.with_suffix(".mp4")
    media_hash = file_hash(render) if render.is_file() else None
    run = PipelineRun(identity.get("run_id") or identifier("legacy_run", str(path.parent)), None, None, {})
    clip = _clip(data, run, identity.get("source_hash"), media_hash, path.stem)
    save_run(db, run, utc())
    save_clip(db, clip, run.id, path.stem)
    return {"run_id": run.id, "clips": [{"id": clip.id, "version_id": clip.version_id}]}


def _date(value):
    return utc(value) if value else None



def _run_configuration(raw):
    if not isinstance(raw, dict):
        return {}
    allowed = {"style", "min_duration", "max_duration", "framing", "diagram_zoom", "split_webcam",
               "enhance", "audio_mode", "encoder", "selector_model", "vision_model"}
    config = {name: value for name, value in raw.items()
              if name in allowed and (value is None or isinstance(value, (str, int, float, bool)))}
    feedback = raw.get("feedback")
    if isinstance(feedback, dict):
        config["feedback"] = {name: feedback[name] for name in ("id", "version", "configuration_hash")
                              if name in feedback and isinstance(feedback[name], (str, int))}
    return config

def _ingest_manifest(db, path, data, only=None):
    source = data.get("fuente") or {}
    identity = data.get("trazabilidad") or {}
    sibling = path.with_suffix(".run.json")
    report = read_json(sibling) if sibling.is_file() and not identity.get("run_id") else {}
    # Legacy run reports can be overwritten by a later execution. Only join
    # when the completion timestamp is consistent with the exported manifest.
    generated = _date(data.get("generado_en"))
    finished = _date(report.get("finished_at"))
    started = _date(report.get("started_at"))
    report_id = report.get("run_id") if generated and started and finished and started <= generated <= finished else None
    run = PipelineRun(identity.get("run_id") or report_id or identifier("legacy_run", str(path), generated),
                      generated, identity.get("pipeline_version"), _run_configuration(identity.get("configuration")))
    source_key = identity.get("source_hash") or (
        identifier("legacy_source", source.get("url") or source.get("entrada") or source.get("archivo") or str(path))
    )
    save_run(db, run, utc())
    imported = []
    for i, row in enumerate(data["clips"], start=1):
        local_id = row.get("id") or f"clip_{i:02d}"
        if only and only != local_id:
            continue
        shape = {**row, "estilo": data.get("estilo_aplicado"), "modelo": identity.get("editorial_model")}
        embedded = row.get("trazabilidad") or {}
        render_hash = embedded.get("render_hash")
        if not render_hash and row.get("archivo"):
            basename = Path(row["archivo"]).name
            candidates = (path.parent / basename, path.parent / "render" / basename)
            local = next((file for file in candidates if file.is_file()), None)
            render_hash = file_hash(local) if local else None
        clip = _clip(shape, run, source_key, render_hash, local_id)
        save_clip(db, clip, run.id, local_id)
        imported.append({"id": clip.id, "version_id": clip.version_id})
    if only and not imported:
        raise SocialError("El manifiesto no contiene ese clip")
    return {"run_id": run.id, "clips": imported}


def _clip(row, run, source_key, render_hash, local_id):
    identity = row.get("trazabilidad") or {}
    start = number(row.get("inicio", identity.get("start")))
    end = number(row.get("fin", identity.get("end")))
    if (start is None) != (end is None) or (start is not None and end <= start):
        raise SocialError("Rango temporal de clip inválido")
    if source_key and start is not None:
        clip_id = identifier("clip", source_key, round(start * 1000), round(end * 1000))
    else:
        clip_id = identifier("clip", run.id, local_id)
    title = row.get("titulo_corto") or row.get("titulo")
    description = row.get("descripcion_redes") or row.get("descripcion")
    tags = row.get("hashtags") or []
    hashtags = tuple(tags if isinstance(tags, list) else re.findall(r"#?\w+", tags))
    editorial_id = identifier("editorial", title, description, hashtags, row.get("hook_visual_pantalla"))
    visual = row.get("formato") or {}
    known = {key.name for key in fields(EditorialFeatures)}
    extra = {k: v for k, v in (identity.get("features") or {}).items() if k in known}
    feature_values = {
        "style": row.get("estilo") or row.get("subestilo"),
        "model": row.get("modelo"),
        "composition": visual.get("encuadre"),
        "subtitles": visual.get("subtitulos_incrustados"),
        **extra,
    }
    version = identifier("version", clip_id, editorial_id, render_hash, feature_values, run.pipeline_version)
    return GeneratedClip(clip_id, source_key, start, end, editorial_id, render_hash, version,
                         title, description, hashtags, EditorialFeatures(**feature_values))


def _bool(value):
    if value in (None, ""):
        return None
    if value in (True, "true", "1", "sí", "si"):
        return True
    if value in (False, "false", "0", "no"):
        return False
    raise SocialError("promoted debe ser true, false o vacío")


def manual_account(platform, external_id, name=None):
    if platform not in PLATFORMS or not str(external_id or "").strip():
        raise SocialError("Se requiere plataforma compatible e identificador de cuenta")
    external_id = str(external_id).strip()
    return SocialAccount(identifier("account", platform, external_id), platform, external_id, name)


def manual_publication(account_id, values):
    url = public_url(values.get("url") or values.get("share_url"))
    external_id = str(values.get("publication_id") or values.get("id") or "").strip()
    if not external_id and url:
        match = re.search(r"/video/(\d+)(?:/|$)", url)
        external_id = match.group(1) if match else url
    if not external_id:
        raise SocialError("Indica un ID de publicación o una URL pública")
    return SocialPublication(account_id, external_id, _date(values.get("published_at")), values.get("title") or None,
                             values.get("description") or None, number(values.get("duration")), url,
                             _bool(values.get("promoted")), "manual")


class ManualProvider:
    def __init__(self, db, account_id):
        self.db = db
        self.account_id = account_id

    def capabilities(self):
        return MetricCapabilities(VIDEO_METRICS + ("retention_intervals",), ACCOUNT_COUNTS, False)

    def account_info(self):
        row = self.db.execute("SELECT * FROM accounts WHERE id=?", (self.account_id,)).fetchone()
        if row is None:
            raise SocialError("Cuenta desconocida")
        account = SocialAccount(row["id"], row["platform"], row["external_id"], row["name"])
        snapshot = self.db.execute(
            "SELECT * FROM account_snapshots WHERE account_id=? ORDER BY observed_at DESC LIMIT 1",
            (self.account_id,),
        ).fetchone()
        if not snapshot:
            return account, None
        return account, AccountSnapshot(self.account_id, snapshot["observed_at"],
                                        json.loads(snapshot["metrics"]), snapshot["origin"])

    def list_publications(self):
        return self.query_publications([])

    def query_publications(self, ids):
        wanted = set(ids)
        result = []
        for row in rows(self.db, "SELECT * FROM publications WHERE account_id=?", (self.account_id,)):
            if wanted and row["external_id"] not in wanted:
                continue
            post = SocialPublication(self.account_id, row["external_id"], row["published_at"], row["title"],
                                     row["description"], row["duration"], row["url"], row["promoted"], row["origin"])
            latest = self.db.execute(
                "SELECT * FROM publication_snapshots WHERE publication_id=? ORDER BY observed_at DESC LIMIT 1",
                (post.id,),
            ).fetchone()
            result.append((post, PublicationSnapshot(post.id, latest["observed_at"], json.loads(latest["metrics"]),
                                                     latest["origin"]) if latest else None))
        return result

    def refresh(self):
        pass

    def revoke(self):
        pass


def ingest_metrics(db, path: Path, *, mapping: dict | None = None, origin="manual"):
    if origin not in ("manual", "official_export"):
        raise SocialError("Procedencia inválida")
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            records = list(csv.DictReader(stream))
    else:
        records = read_json(path)
        if isinstance(records, dict):
            records = records.get("snapshots")
    if not isinstance(records, list):
        raise SocialError("El archivo debe contener filas o un arreglo snapshots")
    saved = 0
    for raw in records:
        row = {**raw, **{target: raw[source] for target, source in (mapping or {}).items() if source in raw}}
        values = {**row, **(row.get("metrics") or {})}
        if not row.get("observed_at"):
            raise SocialError("Cada fila requiere la fecha real de observación")
        observed = utc(row["observed_at"])
        account_id = row.get("account_id")
        if not account_id:
            account = manual_account(row.get("platform"), row.get("account"), row.get("account_name"))
            account_id = save_account(db, account)
        if row.get("kind") == "account":
            saved += save_snapshot(db, AccountSnapshot(account_id, observed, metrics(values, account=True), origin),
                                   account=True)
        else:
            post = manual_publication(account_id, row)
            if post.published_at and observed < post.published_at:
                raise SocialError("La observación es anterior a la publicación")
            post_id = save_publication(db, post)
            saved += save_snapshot(db, PublicationSnapshot(post_id, observed, metrics(values), origin))
    return {"saved": saved, "duplicates": len(records) - saved}


def annotate(db, version_id, data):
    fields_by_name = {item.name for item in fields(EditorialFeatures)}
    flags = {"has_face", "diagram", "subtitles"}
    if (not isinstance(data, dict) or set(data) - fields_by_name or any(
        value is not None and not (type(value) is bool if key in flags else isinstance(value, str))
        for key, value in data.items()
    )):
        raise SocialError("Anotaciones editoriales inválidas")
    db.execute("""INSERT INTO feature_annotations VALUES(?, ?, ?)
                  ON CONFLICT(version_id) DO UPDATE SET observed_at=excluded.observed_at, features=excluded.features""",
               (version_id, utc(), encode(data)))
    return {"version_id": version_id, "annotations": data}


def suggestions(db, publication_id: str):
    post = db.execute("SELECT * FROM publications WHERE id=?", (publication_id,)).fetchone()
    if post is None:
        raise SocialError("Publicación desconocida")
    matches = []
    for clip in rows(db, """SELECT v.*, c.end-c.start AS duration,
                            max(r.processed_at) AS generated_at FROM clip_versions v JOIN clips c ON c.id=v.clip_id
                            JOIN run_clips j ON j.version_id=v.id JOIN pipeline_runs r ON r.id=j.run_id
                            GROUP BY v.id"""):
        def similarity(field):
            left, right = post[field], clip[field]
            return SequenceMatcher(None, left.casefold(), right.casefold()).ratio() if left and right else 0

        tags = set(re.findall(r"#(\w+)", (post["description"] or "").casefold()))
        clip_tags = {tag.lower().lstrip("#") for tag in json.loads(clip["hashtags"])}
        duration = clip["duration"]
        close_duration = duration and post["duration"] and abs(duration - post["duration"]) <= 2
        published = post["published_at"]
        generated = clip["generated_at"]
        if generated and published and generated > published:
            continue
        tag_score = len(tags & clip_tags) / len(tags | clip_tags) if tags and clip_tags else 0
        match = 0.50 * similarity("title") + 0.25 * similarity("description") + 0.15 * bool(close_duration)
        score = round(match + 0.10 * tag_score, 3)
        if score >= 0.35:
            matches.append({"version_id": clip["id"], "title": clip["title"], "confidence": score})
    matches.sort(key=lambda item: (-item["confidence"], item["version_id"]))
    return {"ambiguous": len(matches) > 1 and matches[0]["confidence"] - matches[1]["confidence"] < 0.10,
            "suggestions": matches[:10]}
