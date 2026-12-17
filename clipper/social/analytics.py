"""Deterministic analytics. Every comparison keeps platform and metric source explicit."""
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime
from statistics import mean, median, quantiles, stdev
from zoneinfo import ZoneInfo
import json
import math
import re

from .models import Experiment, ExperimentAssignment, SocialError, VIDEO_METRICS, identifier, utc
from .repository import encode, rows

DIMENSIONS = ("topic", "duration", "style", "hook_type", "cta_type", "model", "model_digest", "prompt_hash",
              "pipeline_version", "has_face", "diagram", "subtitles", "composition", "weekday", "hour", "hashtag",
              "source_kind", "source_edit_profile", "series")
OUTCOMES = (*VIDEO_METRICS, "followers_per_1000_views", "engagement_rate", "comment_rate", "like_rate", "share_rate", "average_watch_ratio")
LOCAL_ZONE = "America/Santiago"


def ratio(numerator, denominator):
    return numerator / denominator if numerator is not None and denominator not in (None, 0) else None


def derive(raw, duration):
    values = {name: raw.get(name) for name in VIDEO_METRICS}
    views = values["views"]
    followers = values["attributed_followers"]
    actions = [values[key] for key in ("likes", "comments", "shares")]
    values.update({
        "engagement_rate": ratio(sum(actions) if None not in actions else None, views),
        "followers_per_1000_views": ratio(1000 * followers if followers is not None else None, views),
        "like_rate": ratio(values["likes"], views),
        "comment_rate": ratio(values["comments"], views),
        "share_rate": ratio(values["shares"], views),
        "average_watch_ratio": ratio(values["average_watch_time"], duration),
        "retention_intervals": raw.get("retention_intervals"),
    })
    return values


def summarize(values):
    known = [value for value in values if value is not None]
    n = len(known)
    median_value = median(known) if n else None
    mad = median([abs(value - median_value) for value in known]) if n else None
    average = mean(known) if n else None
    sd = stdev(known) if n >= 2 else None
    margin = 1.96 * sd / math.sqrt(n) if n >= 30 else None
    percentiles = quantiles(known, n=10, method="inclusive") if n >= 10 else None
    return {
        "n": n, "missing": len(values) - n, "mean": average, "median": median_value, "mad": mad, "sd": sd,
        "p10": percentiles[0] if percentiles else None, "p90": percentiles[-1] if percentiles else None,
        "mean_interval_95_approx": [average - margin, average + margin] if margin is not None else None,
        "outliers": sum(abs(value - median_value) > 3.5 * mad / 0.6745 for value in known) if mad else None,
    }


def parse_window(value):
    matched = re.fullmatch(r"(\d+)(h|d)", value)
    if not matched:
        raise SocialError("Ventana inválida. Usa 24h o 7d")
    hours = int(matched[1]) * (24 if matched[2] == "d" else 1)
    if not 1 <= hours <= 720:
        raise SocialError("La ventana debe estar entre 1h y 30d")
    return hours


def elapsed_seconds(first, last):
    return (datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()


def age_at(publication, observation):
    return elapsed_seconds(publication, observation) / 3600 if publication else None


def post_history(db, publication_id):
    query = """
        SELECT s.publication_id, s.observed_at, s.origin, s.metrics, p.published_at, p.duration
        FROM publication_snapshots s JOIN publications p ON p.id=s.publication_id
        WHERE p.id=? ORDER BY s.observed_at, s.origin
    """
    previous = {}
    result = []
    for row in rows(db, query, (publication_id,)):
        values = derive(json.loads(row.pop("metrics")), row["duration"])
        age = age_at(row["published_at"], row["observed_at"])
        origin = row["origin"]
        prior = previous.get(origin)
        views = values["views"]
        delta = views - prior["views"] if prior and views is not None and prior["views"] is not None else None
        growth_hours = elapsed_seconds(prior["observed_at"], row["observed_at"]) / 3600 if prior else None
        row.update(values)
        row.update(age_hours=age, views_per_hour=ratio(views, age), views_delta=delta,
                   views_change_ratio=ratio(delta, prior["views"]) if prior else None,
                   incremental_views_per_hour=ratio(delta, growth_hours))
        previous[origin] = row
        result.append(row)
    return result


def account_history(db, account_id):
    data = rows(db, """SELECT observed_at, origin, metrics FROM account_snapshots
                       WHERE account_id=? ORDER BY observed_at, origin""", (account_id,))
    for item in data:
        item.update(json.loads(item.pop("metrics")))
    for index, latest in enumerate(data):
        for period in (7, 30):
            candidates = []
            for older in data[:index]:
                if older["origin"] != latest["origin"] or older["followers"] is None:
                    continue
                age = elapsed_seconds(older["observed_at"], latest["observed_at"]) / 86400
                if abs(age - period) <= period * 0.10:
                    candidates.append((abs(age - period), age, older["followers"]))
            match = min(candidates) if candidates and latest["followers"] is not None else None
            delta = latest["followers"] - match[2] if match else None
            latest[f"follower_change_{period}d"] = delta
            latest[f"follower_change_{period}d_ratio"] = ratio(delta, match[2]) if match else None
            latest[f"follower_change_{period}d_actual_days"] = match[1] if match else None
    return data


def report(db, hours=24, *, account_id=None, dimension=None):
    if dimension is not None and dimension not in DIMENSIONS:
        raise SocialError("Dimensión de comparación inválida")
    publication_rows = rows(db, """
        SELECT p.*, a.platform, v.features, v.hashtags, annotation.features AS annotation,
        (SELECT r.pipeline_version FROM run_clips j JOIN pipeline_runs r ON r.id=j.run_id
         WHERE j.version_id=p.version_id ORDER BY r.processed_at DESC LIMIT 1) AS pipeline_version
        FROM publications p JOIN accounts a ON a.id=p.account_id LEFT JOIN clip_versions v ON v.id=p.version_id
        LEFT JOIN feature_annotations annotation ON annotation.version_id=v.id
        WHERE (? IS NULL OR p.account_id=?) ORDER BY p.published_at DESC, p.id
    """, (account_id, account_id))
    by_platform = defaultdict(list)
    selected = []
    missing = 0
    tolerance = min(24, max(0.25, hours * 0.10))
    for row in publication_rows:
        row["features"] = {**json.loads(row["features"] or "{}"), **json.loads(row.pop("annotation") or "{}")}
        row["hashtags"] = json.loads(row["hashtags"] or "[]")
        row["published_local"] = (
            datetime.fromisoformat(row["published_at"]).astimezone(ZoneInfo(LOCAL_ZONE)).isoformat()
            if row["published_at"] else None
        )
        history = post_history(db, row["id"])
        by_origin = {}
        for sample in history:
            age = sample["age_hours"]
            if age is None or abs(age - hours) > tolerance:
                continue
            score = (abs(age - hours), sample["observed_at"])
            previous = by_origin.get(sample["origin"])
            if previous is None or score < previous[0]:
                by_origin[sample["origin"]] = (score, sample)
        if not by_origin:
            missing += 1
        row["latest"] = history[-1] if history else None
        row["window_samples"] = [item[1] for item in by_origin.values()]
        selected.append(row)
        item_groups = _dimension_values(row, dimension)
        for source, (_, sample) in by_origin.items():
            for group in item_groups:
                cohort = (row["platform"], row["account_id"], source, row["promoted"], group)
                by_platform[cohort].append(sample)

    cohorts = []
    for (platform, account, origin, promoted, group), samples in sorted(by_platform.items(), key=lambda item: repr(item[0])):
        refs = [f'{sample["publication_id"]}@{sample["observed_at"]}' for sample in samples]
        cohorts.append({
            "ref": identifier("cohort", platform, account, origin, promoted, dimension, group, hours, refs),
            "platform": platform, "account_id": account, "origin": origin, "promoted": promoted, "group": group,
            "n": len(samples), "age_hours": summarize([s["age_hours"] for s in samples]),
            "statistics": {metric: summarize([sample.get(metric) for sample in samples]) for metric in OUTCOMES},
            "evidence_refs": refs,
        })
    return {"target_hours": hours, "tolerance_hours": tolerance, "dimension": dimension, "cohorts": cohorts,
            "publications": selected, "without_window": missing,
            "limitations": ["Comparación descriptiva; selección y exposición pueden diferir.",
                            "Las ventanas ausentes se excluyen de los indicadores y se contabilizan."]}


def _dimension_values(row, dimension):
    if dimension == "weekday":
        return [datetime.fromisoformat(row["published_local"]).weekday() if row["published_local"] else None]
    if dimension == "hour":
        return [datetime.fromisoformat(row["published_local"]).hour if row["published_local"] else None]
    if dimension == "duration":
        duration = row["duration"]
        return [f"{int(duration // 10) * 10}–{int(duration // 10) * 10 + 10}s" if duration is not None else None]
    if dimension == "pipeline_version":
        return [row["pipeline_version"]]
    if dimension == "hashtag":
        return sorted(set(row["hashtags"])) or [None]
    return [row["features"].get(dimension)]


def create_experiment(db, spec):
    variants = spec.get("variants")
    if (not isinstance(variants, list) or len(variants) < 2
            or any(not isinstance(value, str) or not value.strip() for value in variants)
            or len(set(variants)) != len(variants)):
        raise SocialError("Define al menos dos variantes diferentes")
    if spec["primary"] not in OUTCOMES or not all(value in OUTCOMES for value in spec.get("secondary", [])):
        raise SocialError("Métrica de evaluación inválida")
    experiment_id = identifier("experiment", spec["hypothesis"], utc())
    start = utc(spec["starts_at"])
    end = utc(spec["ends_at"]) if spec.get("ends_at") else None
    if end and end <= start:
        raise SocialError("El cierre debe ser posterior al inicio")
    experiment = Experiment(experiment_id, spec["hypothesis"], spec["objective"], spec["variable"],
                            tuple(variants), spec.get("control") or {}, spec["primary"],
                            tuple(spec.get("secondary", [])), spec["criterion"], start, end,
                            tuple(spec.get("limitations", [])))
    db.execute("INSERT INTO experiments VALUES(?, ?)", (experiment_id, encode(asdict(experiment))))
    return asdict(experiment)


def _specification(db, experiment_id):
    row = db.execute("SELECT specification FROM experiments WHERE id=?", (experiment_id,)).fetchone()
    if row is None:
        raise SocialError("Experimento desconocido")
    return json.loads(row["specification"])


def close_experiment(db, experiment_id, at):
    spec = _specification(db, experiment_id)
    closed = utc(at)
    latest = db.execute("""SELECT max(p.published_at) FROM experiment_assignments a
                          JOIN publications p ON p.id=a.publication_id WHERE a.experiment_id=?""",
                       (experiment_id,)).fetchone()[0]
    if closed <= spec["starts_at"] or (latest and closed < latest):
        raise SocialError("El cierre no puede excluir publicaciones asignadas")
    if spec["ends_at"] and spec["ends_at"] < utc():
        raise SocialError("El experimento ya terminó")
    spec["ends_at"] = closed
    db.execute("UPDATE experiments SET specification=? WHERE id=?", (encode(spec), experiment_id))
    return spec


def assign_experiment(db, experiment_id, publication_id, variant=None):
    spec = _specification(db, experiment_id)
    post = db.execute("SELECT published_at FROM publications WHERE id=?", (publication_id,)).fetchone()
    if post is None:
        raise SocialError("Publicación desconocida")
    when = post["published_at"]
    if when and (when < spec["starts_at"] or (spec["ends_at"] and when > spec["ends_at"])):
        raise SocialError("Publicación fuera del período declarado")
    variants = spec["variants"]
    if variant is None:
        key = identifier("assignment", experiment_id, publication_id).split("_")[1]
        variant = variants[int(key, 16) % len(variants)]
    if variant not in variants:
        raise SocialError("Variante desconocida")
    db.execute("INSERT OR IGNORE INTO experiment_assignments VALUES(?, ?, ?)", (experiment_id, publication_id, variant))
    stored = db.execute("SELECT variant FROM experiment_assignments WHERE experiment_id=? AND publication_id=?",
                        (experiment_id, publication_id)).fetchone()[0]
    if stored != variant:
        raise SocialError("La publicación ya tiene otra variante")
    return asdict(ExperimentAssignment(experiment_id, publication_id, stored))


def experiment_result(db, experiment_id, hours):
    spec = _specification(db, experiment_id)
    assignments = rows(db, "SELECT * FROM experiment_assignments WHERE experiment_id=?", (experiment_id,))
    samples = {post["id"]: post for post in report(db, hours)["publications"]}
    grouped = defaultdict(list)
    missing = defaultdict(int)
    for assignment in assignments:
        post = samples[assignment["publication_id"]]
        if not post["window_samples"]:
            missing[assignment["variant"]] += 1
        for sample in post["window_samples"]:
            key = (assignment["variant"], post["platform"], post["account_id"], sample["origin"], post["promoted"])
            grouped[key].append(sample)
    return {"experiment": spec, "target_hours": hours, "assignments": len(assignments), "missing": dict(missing),
            "cohorts": [
                {"variant": key[0], "platform": key[1], "account_id": key[2], "origin": key[3], "promoted": key[4],
                 "n": len(data), "metrics": {metric: summarize([item.get(metric) for item in data])
                                             for metric in [spec["primary"], *spec["secondary"]]}}
                for key, data in grouped.items()
            ], "limitation": "La asignación reproducible y la comparación descriptiva no prueban causalidad."}
