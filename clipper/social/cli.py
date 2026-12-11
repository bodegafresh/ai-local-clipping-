import argparse
import csv
import json
from pathlib import Path
import sqlite3
import sys

from .analytics import DIMENSIONS, account_history, assign_experiment, close_experiment, create_experiment, experiment_result, parse_window, post_history, report
from .importer import annotate, ingest_clips, ingest_metrics, manual_account, manual_publication, read_json, suggestions
from .models import PLATFORMS, SocialError, public_url
from .repository import Repository, default_database, link, rows, save_account, save_publication


def parser():
    root = argparse.ArgumentParser(prog="clips-social", description="Analítica social local e independiente de clips")
    root.add_argument("--db", type=Path, default=default_database(), help="Base SQLite")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Crea o migra la base")
    commands.add_parser("providers", help="Muestra capacidades y estado de adaptadores")
    annotations = commands.add_parser("annotate", help="Anota características editoriales de una versión")
    annotations.add_argument("--version-id", required=True)
    annotations.add_argument("--file", required=True, type=Path)
    backup = commands.add_parser("backup", help="Crea una copia consistente en una ruta nueva")
    backup.add_argument("destination", type=Path)
    importer = commands.add_parser("import", help="Importa un manifiesto o metadatos anteriores")
    importer.add_argument("--clips", required=True, type=Path)
    accounts = commands.add_parser("account", help="Gestiona cuentas")
    account = accounts.add_subparsers(dest="action", required=True)
    register = account.add_parser("register", help="Registra una cuenta manual")
    register.add_argument("platform", choices=PLATFORMS)
    register.add_argument("external_id")
    register.add_argument("--name")
    secret = account.add_parser("secret", help="Guarda el secreto OAuth mediante una entrada oculta")
    secret.add_argument("platform", choices=("tiktok",))
    connect = account.add_parser("connect", help="Inicia autorización oficial en el navegador")
    connect.add_argument("platform", choices=("tiktok",))
    connect.add_argument("--stats", action="store_true", help="Solicita user.info.stats si fue aprobado")
    disconnect = account.add_parser("disconnect", help="Revoca y elimina los datos de la cuenta local")
    disconnect.add_argument("account_id")
    disconnect.add_argument("--purge", required=True, action="store_true", help="Confirma la eliminación local")
    disconnect.add_argument("--local-only", action="store_true", help="Omite la revocación remota")
    account.add_parser("status", help="Lista cuentas")
    sync = commands.add_parser("sync", help="Recolecta métricas oficiales por cuenta")
    sync.add_argument("--platform", choices=("tiktok",), default="tiktok")
    sync.add_argument("--account-id")
    sync.add_argument("--max-pages", type=int, choices=range(1, 51), metavar="1..50", default=10)
    sync.add_argument("--scheduled", action="store_true", help="Aplica el intervalo mínimo de recolección")
    jobs = commands.add_parser("jobs", help="Lista ventanas previstas, perdidas y observadas")
    jobs.add_argument("--account-id", required=True)
    publications = commands.add_parser("publication", help="Gestiona publicaciones y asociaciones")
    publication = publications.add_subparsers(dest="action", required=True)
    register = publication.add_parser("register", help="Registra una publicación manual")
    register.add_argument("--account-id", required=True)
    for key in ("publication-id", "url", "published-at", "title", "description", "duration", "promoted"):
        register.add_argument(f"--{key}")
    match = publication.add_parser("link", help="Confirma una asociación de publicación con clip o versión")
    publication_key = match.add_mutually_exclusive_group(required=True)
    publication_key.add_argument("--publication-id")
    publication_key.add_argument("--url")
    match.add_argument("--account-id", help="Cuenta para una asociación por URL")
    match.add_argument("--clip-id", required=True)
    guess = publication.add_parser("suggest", help="Busca asociaciones para confirmación humana")
    guess.add_argument("--publication-id", required=True)
    data = commands.add_parser("metrics", help="Importa observaciones")
    metrics = data.add_subparsers(dest="action", required=True)
    load = metrics.add_parser("import", help="Importa CSV o JSON con fecha real de observación")
    load.add_argument("--file", required=True, type=Path)
    load.add_argument("--mapping", type=Path, help="JSON de campos canónicos a encabezados oficiales")
    load.add_argument("--origin", choices=("manual", "official_export"), default="manual")
    for command in ("report", "export"):
        action = commands.add_parser(command, help="Compara observaciones de antigüedad equivalente")
        action.add_argument("--window", default="24h")
        action.add_argument("--account-id")
        action.add_argument("--group-by", choices=DIMENSIONS)
        if command == "export":
            action.add_argument("--format", choices=("csv", "json"), required=True)
    history = commands.add_parser("history", help="Muestra la serie histórica de una publicación o cuenta")
    target = history.add_mutually_exclusive_group(required=True)
    target.add_argument("--publication-id")
    target.add_argument("--account-id")
    history.add_argument("--format", choices=("json", "csv"), default="json")
    experiments = commands.add_parser("experiment", help="Registra y consulta experimentos editoriales")
    experiment = experiments.add_subparsers(dest="action", required=True)
    create = experiment.add_parser("create")
    create.add_argument("--file", required=True, type=Path)
    assign = experiment.add_parser("assign")
    assign.add_argument("id")
    assign.add_argument("--publication-id", required=True)
    assign.add_argument("--variant")
    result = experiment.add_parser("result")
    result.add_argument("id")
    result.add_argument("--window", default="24h")
    close = experiment.add_parser("close")
    close.add_argument("id")
    close.add_argument("--at", help="Fecha ISO 8601 con zona; por defecto, ahora")
    experiment.add_parser("list")
    analyst = commands.add_parser("analyze", help="Interpreta estadísticas agregadas con Ollama local")
    analyst.add_argument("--account-id", required=True)
    analyst.add_argument("--window", default="24h")
    analyst.add_argument("--group-by", choices=DIMENSIONS)
    analyst.add_argument("--host")
    analyst.add_argument("--model")
    analyst.add_argument("--offline", action="store_true")
    analyst.add_argument("--telemetry", type=Path, help="Guarda un informe de inferencia sin datos de publicaciones")
    feedback = commands.add_parser("feedback", help="Gestiona perfiles con revisión humana")
    workflow = feedback.add_subparsers(dest="action", required=True)
    workflow.add_parser("list")
    draft = workflow.add_parser("draft")
    draft.add_argument("--file", required=True, type=Path)
    draft.add_argument("--revise", help="ID del perfil cuya versión nueva se desea redactar")
    for action in ("review", "approve", "activate", "retire", "export"):
        human = workflow.add_parser(action)
        human.add_argument("id")
        human.add_argument("--version", type=int)
    dashboard = commands.add_parser("dashboard", help="Sirve un panel local en loopback")
    dashboard.add_argument("--port", type=int, default=8765)
    return root


def dispatch(args, repo):
    if args.command == "init":
        return {"database": str(repo.path), "schema_version": repo.migrate()}
    if args.command == "providers":
        from .models import ACCOUNT_COUNTS, VIDEO_METRICS
        return {
            "manual": {"state": "available", "publication": VIDEO_METRICS, "account": ACCOUNT_COUNTS},
            "tiktok": {"state": "requires_app_approval",
                       "publication": ["views", "likes", "comments", "shares"],
                       "account_with_stats_scope": ACCOUNT_COUNTS},
            "youtube": {"state": "manual_only"}, "instagram": {"state": "manual_only"},
        }
    if args.command == "backup":
        repo.backup(args.destination)
        return {"backup": str(args.destination)}
    if args.command == "sync" or (args.command == "account" and args.action in {"secret", "connect", "disconnect"}):
        return online(args, repo)
    if args.command == "dashboard":
        from .dashboard import serve
        serve(repo, args.port)
        return None
    if args.command == "analyze":
        from ..checkpoints import atomic_json
        from .analyst import analyze, save_analysis
        with repo.connect() as db:
            if db.execute("SELECT 1 FROM accounts WHERE id=?", (args.account_id,)).fetchone() is None:
                raise SocialError("Cuenta desconocida")
            data = report(db, parse_window(args.window), account_id=args.account_id, dimension=args.group_by)
        result = analyze(data, host=args.host, model=args.model, offline=args.offline)
        with repo.connect() as db:
            result["recommendation_id"] = save_analysis(db, args.account_id, result)
        if args.telemetry:
            path = args.telemetry.expanduser().resolve()
            if path == repo.path:
                raise SocialError("El informe debe escribirse fuera de la base")
            atomic_json(path, result["telemetry"])
        return result
    with repo.connect() as db:
        if args.command == "jobs":
            from .analytics import elapsed_seconds
            items = rows(db, """SELECT j.* FROM collection_jobs j JOIN publications p ON p.id=j.publication_id
                                 WHERE p.account_id=? ORDER BY j.due_at""", (args.account_id,))
            for item in items:
                observed = item["observed_at"]
                item["delay_hours"] = elapsed_seconds(item["due_at"], observed) / 3600 if observed else None
                item["state"] = ("late" if item["delay_hours"] > 0.25 else "observed") if observed else (
                    "missed" if item["skipped_at"] else "pending")
            return items
        if args.command == "annotate":
            return annotate(db, args.version_id, read_json(args.file))
        if args.command == "feedback":
            from .feedback import create_profile, get_profile, list_profiles, load_active, transition
            if args.action == "list":
                return list_profiles(db)
            if args.action == "draft":
                db.execute("BEGIN IMMEDIATE")
                spec = read_json(args.file)
                return create_profile(db, {**spec, "revise": bool(args.revise)}, profile_id=args.revise)
            if args.action == "export":
                item = get_profile(db, args.id, args.version)
                load_active(item)
                return item
            target = {"review": "reviewed", "approve": "approved", "activate": "active", "retire": "retired"}
            return transition(db, args.id, target[args.action], args.version)
        if args.command in {"export", "report"}:
            data = report(db, parse_window(args.window), account_id=args.account_id, dimension=args.group_by)
            if args.command == "export" and args.format == "csv":
                export_csv(data)
                return None
            return data
        if args.command == "history":
            data = post_history(db, args.publication_id) if args.publication_id else account_history(db, args.account_id)
            if args.format == "csv":
                history_fields = sorted({key for row in data for key in row if key != "retention_intervals"})
                if history_fields:
                    writer = csv.DictWriter(sys.stdout, fieldnames=history_fields, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(data)
                return None
            return data
        if args.command == "experiment":
            if args.action == "create":
                return create_experiment(db, read_json(args.file))
            if args.action == "assign":
                return assign_experiment(db, args.id, args.publication_id, args.variant)
            if args.action == "result":
                return experiment_result(db, args.id, parse_window(args.window))
            if args.action == "close":
                return close_experiment(db, args.id, args.at)
            return [json.loads(row["specification"]) for row in rows(db, "SELECT specification FROM experiments")]
        if args.command == "import":
            return ingest_clips(db, args.clips)
        if args.command == "account":
            if args.action == "register":
                return {"account_id": save_account(db, manual_account(args.platform, args.external_id, args.name))}
            from .collector import account_status
            return account_status(db)
        if args.command == "publication":
            if args.action == "register":
                return {"publication_id": save_publication(db, manual_publication(args.account_id, vars(args)))}
            if args.action == "link":
                publication_id = args.publication_id
                if args.url:
                    if not args.account_id:
                        raise SocialError("Una asociación por URL requiere --account-id")
                    matches = rows(db, "SELECT id FROM publications WHERE account_id=? AND url=?",
                                   (args.account_id, public_url(args.url)))
                    if len(matches) != 1:
                        raise SocialError("Registra la publicación y confirma su ID si la URL es ambigua")
                    publication_id = matches[0]["id"]
                return {"version_id": link(db, publication_id, args.clip_id)}
            return suggestions(db, args.publication_id)
        if args.command == "metrics":
            return ingest_metrics(db, args.file, mapping=read_json(args.mapping) if args.mapping else None,
                                  origin=args.origin)
    raise SocialError("Comando desconocido", "configuration")


def export_csv(report_data):
    fields = ["publication_id", "account_id", "platform", "published_at", "observed_at", "age_hours",
              "origin", "promoted", "views", "likes", "comments", "shares", "engagement_rate", "average_watch_ratio"]
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for post in report_data["publications"]:
        for observation in post["window_samples"] or [{}]:
            writer.writerow({**post, **observation, "publication_id": post["id"]})


def online(args, repo):
    from .collector import connect_account, disconnect, sync_account
    from .tiktok import SecretStore, TikTokConfig

    if args.command == "account":
        if args.action == "secret":
            SecretStore().configure_client(TikTokConfig.from_environment())
            return {"saved": True}
        if args.action == "connect":
            return connect_account(repo, stats=args.stats)
        return disconnect(repo, args.account_id, local_only=args.local_only)

    with repo.connect() as db:
        accounts = rows(db, "SELECT id FROM accounts WHERE provider='tiktok' AND (? IS NULL OR id=?)",
                        (args.account_id, args.account_id))
    if args.account_id and not accounts:
        raise SocialError("Cuenta TikTok no conectada", "authorization")
    result = []
    for account in accounts:
        try:
            result.append(sync_account(repo, account["id"], max_pages=args.max_pages, force=not args.scheduled))
        except SocialError as exc:
            if args.account_id or len(accounts) == 1:
                raise
            result.append({"account_id": account["id"], "error_kind": exc.kind, "state": "failed"})
    if any(item.get("state") == "failed" for item in result):
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        raise SocialError("Hubo fallos en la sincronización de una o más cuentas", "network")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    repo = Repository(args.db)
    try:
        if args.command not in {"init", "providers"}:
            repo.migrate()
        result = dispatch(args, repo)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except SocialError as exc:
        print(f"Error ({exc.kind}): {exc}", file=sys.stderr)
        return {"configuration": 2, "authorization": 3, "network": 4, "data": 5}.get(exc.kind, 1)
    except (ValueError, TypeError, KeyError, sqlite3.IntegrityError):
        print("Error (data): verifica los campos, fechas e identificadores", file=sys.stderr)
        return 5
    except (OSError, sqlite3.Error):
        print("Error (configuration): verifica rutas, permisos y disponibilidad de SQLite", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
