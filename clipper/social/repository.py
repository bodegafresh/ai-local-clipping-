from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3

from .models import CollectionJob, SocialError, WINDOWS, utc


MIGRATIONS = (
    """
    CREATE TABLE accounts (
        id TEXT PRIMARY KEY, platform TEXT NOT NULL, external_id TEXT NOT NULL,
        name TEXT, provider TEXT NOT NULL, scopes TEXT NOT NULL, UNIQUE(platform, external_id)
    );
    CREATE TABLE pipeline_runs (
        id TEXT PRIMARY KEY, processed_at TEXT, pipeline_version TEXT, configuration TEXT NOT NULL,
        imported_at TEXT NOT NULL
    );
    CREATE TABLE clips (
        id TEXT PRIMARY KEY, source_key TEXT, start REAL, end REAL,
        CHECK(start IS NULL OR (start >= 0 AND end > start))
    );
    CREATE TABLE clip_versions (
        id TEXT PRIMARY KEY, clip_id TEXT NOT NULL REFERENCES clips(id), editorial_id TEXT NOT NULL,
        render_hash TEXT, title TEXT, description TEXT, hashtags TEXT NOT NULL, features TEXT NOT NULL
    );
    CREATE INDEX clip_versions_by_clip ON clip_versions(clip_id);
    CREATE TABLE run_clips (
        run_id TEXT NOT NULL REFERENCES pipeline_runs(id), local_id TEXT NOT NULL,
        version_id TEXT NOT NULL REFERENCES clip_versions(id), PRIMARY KEY(run_id, local_id)
    );
    CREATE TABLE publications (
        id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        external_id TEXT NOT NULL, published_at TEXT, title TEXT, description TEXT, duration REAL,
        url TEXT, promoted INTEGER CHECK(promoted IN (0, 1)), origin TEXT NOT NULL,
        version_id TEXT REFERENCES clip_versions(id), UNIQUE(account_id, external_id)
    );
    CREATE INDEX publications_by_age ON publications(account_id, published_at);
    CREATE TABLE publication_snapshots (
        publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
        observed_at TEXT NOT NULL, origin TEXT NOT NULL, metrics TEXT NOT NULL,
        PRIMARY KEY(publication_id, observed_at, origin)
    );
    CREATE TABLE account_snapshots (
        account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        observed_at TEXT NOT NULL, origin TEXT NOT NULL, metrics TEXT NOT NULL,
        PRIMARY KEY(account_id, observed_at, origin)
    );
    CREATE TABLE collection_jobs (
        publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
        hours INTEGER NOT NULL, due_at TEXT NOT NULL, observed_at TEXT,
        PRIMARY KEY(publication_id, hours)
    );
    CREATE INDEX collection_due ON collection_jobs(due_at) WHERE observed_at IS NULL;
    CREATE TABLE collection_runs (
        id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        started_at TEXT NOT NULL, finished_at TEXT, state TEXT NOT NULL, details TEXT NOT NULL
    );
    CREATE INDEX collection_runs_account ON collection_runs(account_id, started_at);
    """,
    """
    CREATE TABLE experiments (id TEXT PRIMARY KEY, specification TEXT NOT NULL);
    CREATE TABLE experiment_assignments (
        experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
        publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
        variant TEXT NOT NULL, PRIMARY KEY(experiment_id, publication_id)
    );
    CREATE TABLE recommendations (
        id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL, report TEXT NOT NULL
    );
    CREATE TABLE feedback_profiles (
        id TEXT NOT NULL, version INTEGER NOT NULL, account_id TEXT NOT NULL
        REFERENCES accounts(id) ON DELETE CASCADE, profile TEXT NOT NULL, PRIMARY KEY(id, version)
    );
    """,
    """
    ALTER TABLE collection_jobs ADD COLUMN skipped_at TEXT;
    """,
    """
    CREATE TABLE feature_annotations (
        version_id TEXT PRIMARY KEY REFERENCES clip_versions(id) ON DELETE CASCADE,
        observed_at TEXT NOT NULL, features TEXT NOT NULL
    );
    """,
)


def default_database() -> Path:
    configured = os.getenv("CLIPS_SOCIAL_DB")
    if configured:
        return Path(configured).expanduser()
    root = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    return root / "ai-local-clipping/social/analytics.sqlite3"


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def rows(db, sql, parameters=()):
    return [dict(row) for row in db.execute(sql, parameters)]


class Repository:
    def __init__(self, path: Path):
        self.path = path.expanduser().resolve()

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db
        finally:
            db.close()

    def migrate(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise SocialError("La base proviene de una versión más reciente", "configuration")
            for index, sql in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in sql.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(f"PRAGMA user_version={index}")
            return len(MIGRATIONS)

    def backup(self, destination: Path):
        destination = destination.expanduser().resolve()
        if destination == self.path:
            raise SocialError("El destino debe ser distinto de la base")
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        os.close(fd)
        try:
            with self.connect() as source:
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                finally:
                    target.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


def save_account(db, account):
    db.execute(
        """INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET
           name=coalesce(excluded.name, accounts.name), provider=excluded.provider, scopes=excluded.scopes
           WHERE excluded.provider <> 'manual' OR accounts.provider = 'manual'""",
        (account.id, account.platform, account.external_id, account.name, account.provider, encode(account.scopes)),
    )
    return account.id


def save_run(db, run, imported_at):
    db.execute(
        """INSERT INTO pipeline_runs VALUES(?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
           processed_at=coalesce(excluded.processed_at, pipeline_runs.processed_at),
           pipeline_version=coalesce(excluded.pipeline_version, pipeline_runs.pipeline_version),
           configuration=CASE WHEN excluded.configuration = '{}' THEN pipeline_runs.configuration
                              ELSE excluded.configuration END""",
        (run.id, run.processed_at, run.pipeline_version, encode(run.configuration), imported_at),
    )


def save_clip(db, clip, run_id, local_id):
    db.execute("INSERT OR IGNORE INTO clips VALUES(?, ?, ?, ?)", (clip.id, clip.source_key, clip.start, clip.end))
    db.execute(
        "INSERT OR IGNORE INTO clip_versions VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (clip.version_id, clip.id, clip.editorial_id, clip.render_hash, clip.title, clip.description,
         encode(clip.hashtags), encode(asdict(clip.features))),
    )
    db.execute("INSERT OR IGNORE INTO run_clips VALUES(?, ?, ?)", (run_id, local_id, clip.version_id))


def save_publication(db, post):
    db.execute(
        """INSERT INTO publications VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
           ON CONFLICT(id) DO UPDATE SET
           published_at=coalesce(publications.published_at, excluded.published_at),
           title=coalesce(excluded.title, publications.title),
           description=coalesce(excluded.description, publications.description),
           duration=coalesce(excluded.duration, publications.duration), url=coalesce(excluded.url, publications.url),
           promoted=coalesce(excluded.promoted, publications.promoted)""",
        (post.id, post.account_id, post.external_id, post.published_at, post.title,
         post.description, post.duration, post.url, post.promoted, post.origin),
    )
    stored = db.execute("SELECT published_at FROM publications WHERE id=?", (post.id,)).fetchone()[0]
    if stored:
        jobs = [CollectionJob(post.id, hours, utc(datetime.fromisoformat(stored) + timedelta(hours=hours)))
                for hours in WINDOWS]
        db.executemany("INSERT OR IGNORE INTO collection_jobs(publication_id, hours, due_at) VALUES(?, ?, ?)",
                       [(job.publication_id, job.hours, job.due_at) for job in jobs])
    return post.id


def link(db, publication_id, clip_id):
    versions = rows(db, "SELECT id FROM clip_versions WHERE id=? OR clip_id=?", (clip_id, clip_id))
    if len(versions) != 1:
        raise SocialError("Indica un ID de versión concreto: el clip no existe o tiene varias versiones")
    row = db.execute("SELECT version_id FROM publications WHERE id=?", (publication_id,)).fetchone()
    if row is None:
        raise SocialError("Publicación desconocida")
    version_id = versions[0]["id"]
    if row["version_id"] and row["version_id"] != version_id:
        raise SocialError("La publicación ya está asociada a otra versión")
    db.execute("UPDATE publications SET version_id=? WHERE id=?", (version_id, publication_id))
    return version_id


def save_snapshot(db, snapshot, *, account=False):
    table = "account_snapshots" if account else "publication_snapshots"
    key = snapshot.account_id if account else snapshot.publication_id
    observed = utc(snapshot.observed_at)
    encoded = encode(snapshot.values)
    cursor = db.execute(
        f"INSERT OR IGNORE INTO {table} VALUES(?, ?, ?, ?)",
        (key, observed, snapshot.origin, encoded),
    )
    if cursor.rowcount == 0:
        column = "account_id" if account else "publication_id"
        old = db.execute(f"SELECT metrics FROM {table} WHERE {column}=? AND observed_at=? AND origin=?",
                         (key, observed, snapshot.origin)).fetchone()
        if old is None or old[0] != encoded:
            raise SocialError("Ya existe una observación diferente para la misma fuente y hora")
    return cursor.rowcount
