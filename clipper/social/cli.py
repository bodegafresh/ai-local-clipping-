import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .importer import ingest_clips, ingest_metrics, manual_account, manual_publication, read_json, suggestions
from .models import PLATFORMS, SocialError
from .repository import Repository, default_database, link, rows, save_account, save_publication


def parser():
    root = argparse.ArgumentParser(prog="clips-social", description="Analítica social local e independiente de clips")
    root.add_argument("--db", type=Path, default=default_database(), help="Base SQLite")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Crea o migra la base")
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
    account.add_parser("status", help="Lista cuentas")
    publications = commands.add_parser("publication", help="Gestiona publicaciones y asociaciones")
    publication = publications.add_subparsers(dest="action", required=True)
    register = publication.add_parser("register", help="Registra una publicación manual")
    register.add_argument("--account-id", required=True)
    for key in ("publication-id", "url", "published-at", "title", "description", "duration", "promoted"):
        register.add_argument(f"--{key}")
    match = publication.add_parser("link", help="Confirma una asociación de publicación con clip o versión")
    match.add_argument("--publication-id", required=True)
    match.add_argument("--clip-id", required=True)
    guess = publication.add_parser("suggest", help="Busca asociaciones para confirmación humana")
    guess.add_argument("--publication-id", required=True)
    data = commands.add_parser("metrics", help="Importa observaciones")
    metrics = data.add_subparsers(dest="action", required=True)
    load = metrics.add_parser("import", help="Importa CSV o JSON con fecha real de observación")
    load.add_argument("--file", required=True, type=Path)
    load.add_argument("--mapping", type=Path, help="JSON de campos canónicos a encabezados oficiales")
    load.add_argument("--origin", choices=("manual", "official_export"), default="manual")
    return root


def dispatch(args, repo):
    if args.command == "init":
        return {"database": str(repo.path), "schema_version": repo.migrate()}
    if args.command == "backup":
        repo.backup(args.destination)
        return {"backup": str(args.destination)}
    with repo.connect() as db:
        if args.command == "import":
            return ingest_clips(db, args.clips)
        if args.command == "account":
            if args.action == "register":
                return {"account_id": save_account(db, manual_account(args.platform, args.external_id, args.name))}
            return rows(db, "SELECT id, platform, name, provider, scopes FROM accounts ORDER BY platform, id")
        if args.command == "publication":
            if args.action == "register":
                return {"publication_id": save_publication(db, manual_publication(args.account_id, vars(args)))}
            if args.action == "link":
                return {"version_id": link(db, args.publication_id, args.clip_id)}
            return suggestions(db, args.publication_id)
        if args.command == "metrics":
            return ingest_metrics(db, args.file, mapping=read_json(args.mapping) if args.mapping else None,
                                  origin=args.origin)
    raise SocialError("Comando desconocido", "configuration")


def main(argv=None):
    args = parser().parse_args(argv)
    repo = Repository(args.db)
    try:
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
