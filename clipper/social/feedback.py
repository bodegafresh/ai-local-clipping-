"""Human-approved, bounded preferences shared by the social CLI and clipping CLI."""
from dataclasses import asdict
import json
import re

from .models import FeedbackProfile, SocialError, identifier, utc
from .repository import encode, rows


OPTIONS = {
    "topic_focus": {
        "automation": "utilidad cotidiana de la automatización",
        "engineering": "ingeniería de software explicada con ejemplos",
        "productivity": "productividad aplicable al trabajo cotidiano",
        "community": "aprendizajes que ayuden a la comunidad",
    },
    "hook_mode": {
        "problem": "Prioriza un gancho centrado en el problema concreto que resuelve el fragmento.",
        "technical": "Prioriza un gancho sobre la técnica demostrada y su utilidad.",
        "result": "Prioriza un gancho que mencione el resultado observado en el extracto.",
    },
    "cta_mode": {
        "community": "Cierra con una pregunta abierta que invite a compartir experiencias de la comunidad.",
        "comments": "Cierra con una pregunta abierta específica para los comentarios.",
    },
}
TRANSITIONS = {"draft": {"reviewed", "retired"}, "reviewed": {"approved", "retired"},
               "approved": {"active", "retired"}, "active": {"retired"}, "retired": set()}


def configuration(values):
    if not isinstance(values, dict) or not values or set(values) - {*OPTIONS, "preferred_duration"}:
        raise SocialError("El perfil contiene preferencias desconocidas")
    clean = {}
    for key, selection in values.items():
        if key == "preferred_duration":
            if (not isinstance(selection, (list, tuple)) or len(selection) != 2
                    or any(type(value) is not int for value in selection)
                    or not 1 <= selection[0] <= selection[1] <= 120):
                raise SocialError("preferred_duration debe ser [mínimo, máximo] en segundos enteros entre 1 y 120")
            clean[key] = list(selection)
        elif not isinstance(selection, str) or selection not in OPTIONS[key]:
            raise SocialError(f"Valor no reconocido para {key}")
        else:
            clean[key] = selection
    return clean


def selector_hint(values, minimum, maximum):
    clauses = []
    topic = values.get("topic_focus")
    if topic:
        clauses.append(f"Entre cortes elegibles, prioriza {OPTIONS['topic_focus'][topic]}.")
    preferred = values.get("preferred_duration")
    if preferred:
        low, high = max(minimum, preferred[0]), min(maximum, preferred[1])
        if low <= high:
            clauses.append(f"Si la idea cierra naturalmente, favorece duraciones de {low:g} a {high:g} segundos.")
    return " ".join(clauses)


def editorial_hint(values):
    return " ".join(OPTIONS[key][values[key]] for key in ("hook_mode", "cta_mode") if key in values)


def create_profile(db, spec, *, profile_id=None):
    account_id = spec["account_id"]
    account = db.execute("SELECT platform FROM accounts WHERE id=?", (account_id,)).fetchone()
    if account is None:
        raise SocialError("Cuenta desconocida")
    evidence = spec["evidence"]
    sample = spec["sample_size"]
    if (not isinstance(evidence, list) or not evidence or any(not isinstance(ref, str) or not ref for ref in evidence)
            or type(sample) is not int or sample < 1):
        raise SocialError("Se requieren referencias de evidencia y tamaño de muestra")
    now = utc()
    expires_at = utc(spec["expires_at"]) if spec.get("expires_at") else None
    if expires_at and expires_at <= now:
        raise SocialError("La vigencia debe terminar en el futuro")
    profile_id = profile_id or identifier("feedback", account_id, now)
    previous = db.execute("SELECT max(version) FROM feedback_profiles WHERE id=? AND account_id=?",
                          (profile_id, account_id)).fetchone()[0]
    if previous is None and spec.get("revise"):
        raise SocialError("El perfil a revisar no existe en esa cuenta")
    item = FeedbackProfile(profile_id, (previous or 0) + 1, account_id, account["platform"], now, expires_at,
                           evidence, sample, configuration(spec["configuration"]), history=[{"state": "draft", "at": now}])
    db.execute("INSERT INTO feedback_profiles VALUES(?, ?, ?, ?)",
               (item.id, item.version, item.account_id, encode(asdict(item))))
    return asdict(item)


def list_profiles(db):
    return [json.loads(row["profile"]) for row in rows(db, "SELECT profile FROM feedback_profiles ORDER BY id, version")]


def get_profile(db, profile_id, version=None):
    row = db.execute("""SELECT profile FROM feedback_profiles WHERE id=? AND (? IS NULL OR version=?)
                        ORDER BY version DESC LIMIT 1""", (profile_id, version, version)).fetchone()
    if row is None:
        raise SocialError("Perfil de feedback desconocido")
    return json.loads(row["profile"])


def transition(db, profile_id, target, version=None):
    db.execute("BEGIN IMMEDIATE")
    data = get_profile(db, profile_id, version)
    if target not in TRANSITIONS[data["status"]]:
        raise SocialError("Transición de perfil no permitida")
    now = utc()
    if target in ("approved", "active") and data["expires_at"] and data["expires_at"] <= now:
        raise SocialError("La vigencia del perfil terminó")
    if target == "active":
        for row in rows(db, "SELECT * FROM feedback_profiles WHERE id=?", (profile_id,)):
            old = json.loads(row["profile"])
            if old["status"] == "active":
                write_status(db, old, "retired", now)
    return write_status(db, data, target, now)


def write_status(db, data, target, now):
    data["status"] = target
    data["history"].append({"state": target, "at": now})
    db.execute("UPDATE feedback_profiles SET profile=? WHERE id=? AND version=?",
               (encode(data), data["id"], data["version"]))
    return data


def load_active(data):
    if not isinstance(data, dict) or data.get("status") != "active":
        raise SocialError("El perfil debe estar activo y aprobado")
    if not re.fullmatch(r"feedback_[a-f0-9]{64}", str(data.get("id"))):
        raise SocialError("Identificador de perfil inválido")
    if type(data.get("version")) is not int or data["version"] < 1:
        raise SocialError("Versión de perfil inválida")
    history = data.get("history")
    if (not isinstance(history, list)
            or [entry.get("state") for entry in history if isinstance(entry, dict)]
            != ["draft", "reviewed", "approved", "active"]):
        raise SocialError("El perfil requiere un historial de aprobación humana")
    if data.get("expires_at") and utc(data["expires_at"]) <= utc():
        raise SocialError("El perfil de feedback venció")
    config = configuration(data["configuration"])
    return config, {"id": data["id"], "version": data["version"],
                    "configuration_hash": identifier("config", config)}
