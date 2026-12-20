"""Arguments and local management commands for source editing."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path

from ..schema import ClipCandidate, ClipError, normalize_source_url
from .plan import Interval
from .session import EditedSource, Session


def add_source_edit_options(parser: argparse.ArgumentParser) -> None:
    editing = parser.add_argument_group("Edición local del video largo")
    editing.add_argument("--source-edit", choices=("off", "plan", "only", "review", "on"), default="off")
    editing.add_argument("--source-edit-session", type=Path, help="Sesión existente o destino explícito")
    editing.add_argument("--source-edit-dir", type=Path, default=Path("workspace"))
    editing.add_argument("--source-edit-version", help="Versión depurada, por ejemplo v001")
    editing.add_argument("--source-edit-profile", choices=("conservative", "balanced", "aggressive"),
                         default="conservative")
    editing.add_argument("--source-edit-model")
    editing.add_argument("--source-edit-visual-model", help="Modelo Ollama opcional para revisar cambios ambiguos")
    editing.add_argument("--source-edit-budget", type=float, help="Presupuesto total en segundos; omitido se escala por duración")
    editing.add_argument("--source-edit-preferences", type=Path, help="Preferencias JSON por perfil")
    editing.add_argument("--source-edit-capture-inference", action="store_true",
                         help="Guarda prompts y respuestas estructurales en el diagnóstico local")
    editing.add_argument("--source-edit-silence-threshold", type=float, default=90)
    editing.add_argument("--source-edit-silence-retain", type=float, default=4)
    editing.add_argument("--source-edit-trim-silent-intro", action="store_true",
                         help="Autoriza cortar el silencio confirmado del inicio aunque cambie la imagen")
    editing.add_argument("--source-edit-fillers", choices=("on", "off"), default="on")
    editing.add_argument("--source-edit-repetitions", choices=("on", "off"), default="on")
    editing.add_argument("--source-edit-visual", choices=("auto", "on", "off"), default="auto")
    editing.add_argument("--source-edit-validation", choices=("quick", "full"), default="quick",
                         help="full añade decodificación por software, verificación DTS y búsquedas")
    editing.add_argument("--source-edit-plan-in", type=Path)
    editing.add_argument("--source-edit-plan-out", type=Path)
    editing.add_argument("--source-edit-fallback", choices=("original", "error"), default="error")
    editing.add_argument("--clip-source", choices=("original", "edited"))
    editing.add_argument("--source-edit-action", choices=("compare", "approve", "reject", "register-publication", "restore-artifact"))
    editing.add_argument("--source-edit-artifact", type=Path, help="Ubicación de un MP4 depurado movido")
    editing.add_argument("--source-edit-refresh", type=Path,
                         help="Actualiza localmente el copy de un manifiesto existente al registrar una publicación")
    editing.add_argument("--source-edit-evaluation", type=Path, help="Evaluación humana JSON al aprobar o rechazar")
    editing.add_argument("--source-url-domain", choices=("original", "edited"),
                         help="Línea temporal de la publicación declarada en --source-url")
    editing.add_argument("--offline", action="store_true", help="Usa archivos y modelos locales y Ollama en loopback")


def validate_source_edit_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.source_edit_version and args.source_edit in {"plan", "only", "on"}:
        parser.error("Elige una versión existente con --source-edit off o review")
    if (args.source_edit_plan_in or args.source_edit_plan_out) and args.source_edit not in {"plan", "only", "on"}:
        parser.error("El plan requiere --source-edit plan, only u on")
    if args.source_edit_trim_silent_intro and args.source_edit not in {"plan", "only", "on"}:
        parser.error("--source-edit-trim-silent-intro requiere --source-edit plan, only u on")
    if (args.source_edit_action or args.source_edit_evaluation) and args.source_edit != "review":
        parser.error("La gestión de revisiones requiere --source-edit review")
    if args.source_edit == "off" and args.source_edit_version and args.clip_source is None:
        args.clip_source = "edited"
    if args.source_edit_artifact and args.source_edit_action != "restore-artifact":
        parser.error("--source-edit-artifact requiere --source-edit-action restore-artifact")
    if args.source_edit_refresh and args.source_edit_action != "register-publication":
        parser.error("--source-edit-refresh requiere registrar una publicación")
    if args.clip_source == "edited" and args.source_edit == "off" and not args.source_edit_session:
        parser.error("Indica --source-edit-session o usa el MP4 depurado directamente")
    args.source_edit_budget_explicit = args.source_edit_budget is not None
    if args.source_edit_budget is None:
        args.source_edit_budget = 90
    for field, minimum in (("budget", 0), ("silence_threshold", 0.1), ("silence_retain", 0.5)):
        value = getattr(args, f"source_edit_{field}")
        if not math.isfinite(value) or value < minimum:
            parser.error(f"--source-edit-{field.replace('_', '-')} debe ser finito y >= {minimum}")


def check_source_edit_destinations(args: argparse.Namespace, session: Session, video: Path) -> None:
    immutable = session.root / "versions"
    protected = {video.resolve(), Path(session.source["source_path"]).resolve()}
    for item in (Path(args.output), args.source_edit_plan_out, args.transcript_out):
        if item:
            path = item.expanduser().resolve()
            if path in protected or path.is_relative_to(immutable) or path.is_relative_to(session.root / "source"):
                raise ClipError("El destino se superpone con la fuente o con una versión inmutable.")
            if path == session.root or path.is_relative_to(session.root) and path.relative_to(session.root).parts[0] in {
                "session.json", "review_history.json", "publications.json", "analysis", "plans"
            }:
                raise ClipError("El destino se superpone con un artefacto interno de la sesión.")
    if args.render_dir:
        directory = Path(args.render_dir).expanduser().resolve()
        if directory.is_relative_to(immutable) or directory.is_relative_to(session.root / "source"):
            raise ClipError("Usa un directorio de clips fuera de las versiones inmutables y del original.")


def clip_provenance(session: Session, edited: EditedSource | None, clip: ClipCandidate, intervals: list[Interval]) -> dict:
    return {
        "original_source_hash": session.source["source_sha256"],
        "source_hash": edited.manifest["hashes"][edited.video.name] if edited else session.source["source_sha256"],
        "session_id": session.source["session_id"], "source_version": edited.version if edited else "original",
        "edit_plan_hash": edited.manifest["edit_plan_sha256"] if edited else None,
        "source_edit_profile": edited.manifest.get("profile") if edited else None,
        "source_edit_model": edited.manifest.get("model") if edited else None,
        "features": {"source_kind": "edited" if edited else "original",
                     "source_edit_profile": edited.manifest.get("profile") if edited else None},
        "effective_interval": {"start": clip.start, "end": clip.end},
        "original_intervals": [asdict(interval) for interval in intervals],
    }


def review_source_edit(args: argparse.Namespace) -> int:
    session = Session.open(args.source_edit_session or Path(args.input))
    action = args.source_edit_action
    if action == "compare":
        print(json.dumps(session.compare(), ensure_ascii=False, indent=2))
        return 0
    if action == "restore-artifact":
        if not args.source_edit_version or not args.source_edit_artifact:
            raise ClipError("Indica --source-edit-version y --source-edit-artifact para recuperar un MP4.")
        session.restore_artifact(args.source_edit_version, args.source_edit_artifact)
        print(f"MP4 de {args.source_edit_version} recuperado y verificado.")
        return 0
    if action == "register-publication":
        if not args.source_url:
            raise ClipError("Indica --source-url para registrar la publicación.")
        version = args.source_edit_version or "original"
        session.register_publication(version, args.source_url)
        if args.source_edit_refresh:
            session.refresh_publication(args.source_edit_refresh, version, normalize_source_url(args.source_url))
        print("Referencia guardada en la sesión.")
        return 0
    edited = session.select(args.source_edit_version)
    if action in {"approve", "reject"}:
        session.update_review(edited.version, {"approve": "APPROVED", "reject": "REJECTED"}[action],
                              args.source_edit_evaluation)
    print(f"{edited.version} · {session.review_status(edited.version)}")
    print(f"Revisión: {edited.video.with_name('edit_report.html')}")
    return 0
