from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
import os
import re
from time import monotonic
from uuid import uuid4

from ..checkpoints import destination_lock
from ..schema import ClipError
from .models import SocialError, utc
from .repository import encode, rows, save_account, save_publication, save_snapshot
from .tiktok import SecretStore, TikTokConfig, TikTokProvider, Tokens, authorize_desktop, secret_root


def require_approved_use():
    if os.getenv("CLIPS_TIKTOK_APPROVED_USE") != "1":
        raise SocialError("Habilita CLIPS_TIKTOK_APPROVED_USE=1 después de verificar el uso y la conservación aprobados",
                          "configuration")


@contextmanager
def account_lock(account_id):
    if not re.fullmatch(r"account_[a-f0-9]{64}", account_id):
        raise SocialError("Identificador de cuenta inválido")
    try:
        with destination_lock(secret_root() / "locks" / (account_id + ".lock")):
            yield
    except ClipError:
        raise SocialError("Hay otra operación de TikTok en curso para esta cuenta", "configuration") from None


def load_provider(account_id, max_pages=10):
    config = TikTokConfig.from_environment()
    store = SecretStore()
    data = store.get(account_id)
    if not data:
        raise SocialError("Cuenta sin autorización local de TikTok", "authorization")
    provider = TikTokProvider(config, store, tokens=Tokens(**data), max_pages=max_pages)
    if provider.account_id != account_id:
        raise SocialError("La autorización corresponde a otra cuenta", "authorization")
    return provider


def connect_account(repo, *, stats=False):
    require_approved_use()
    config = TikTokConfig.from_environment(stats)
    store = SecretStore()
    if not store.get("client:" + config.client_key):
        raise SocialError("Configura el client secret con account secret tiktok", "configuration")
    oauth, code = authorize_desktop(config)
    provider = TikTokProvider(config, store)
    account_id = provider.exchange(oauth, code, persist=False)
    with account_lock(account_id):
        store.set(account_id, asdict(provider.tokens))
        account, snapshot = provider.account_info()
        with repo.connect() as db:
            save_account(db, account)
            save_snapshot(db, snapshot, account=True)
    return {"account_id": account_id, "capabilities": provider.capabilities().__dict__}


def _mark_window(db, publication_id, observed_at):
    due = rows(db, """SELECT hours, due_at FROM collection_jobs WHERE publication_id=? AND due_at<=?
                       AND observed_at IS NULL AND skipped_at IS NULL ORDER BY due_at DESC""",
               (publication_id, observed_at))
    if due:
        db.execute("UPDATE collection_jobs SET observed_at=? WHERE publication_id=? AND hours=?",
                   (observed_at, publication_id, due[0]["hours"]))
        db.execute("""UPDATE collection_jobs SET skipped_at=? WHERE publication_id=? AND due_at<?
                      AND observed_at IS NULL AND skipped_at IS NULL""",
                   (observed_at, publication_id, due[0]["due_at"]))


def sync_account(repo, account_id, *, max_pages=10, force=False):
    require_approved_use()
    with account_lock(account_id):
        return collect(repo, load_provider(account_id, max_pages), account_id, force=force)


def collect(repo, provider, account_id, *, force=False):
    job = uuid4().hex
    now = utc()
    started = monotonic()
    state = "interrupted"
    details = {"new_publications": 0, "saved": 0, "duplicates": 0, "missing_metrics": 0, "missing_posts": 0}
    with repo.connect() as db:
        db.execute("UPDATE collection_runs SET state='interrupted', finished_at=? WHERE account_id=? AND state='running'",
                   (now, account_id))
        db.execute("INSERT INTO collection_runs VALUES(?, ?, ?, NULL, 'running', '{}')", (job, account_id, now))
        # Missing/deleted posts are retried at most once per hour. The timer may run more frequently
        # so that known target windows are honored without continuously rediscovering posts.
        due = rows(db, """SELECT DISTINCT p.external_id FROM publications p JOIN collection_jobs j
                          ON j.publication_id=p.id WHERE p.account_id=? AND j.due_at<=?
                          AND j.observed_at IS NULL AND j.skipped_at IS NULL""", (account_id, now))
        last = db.execute(
            "SELECT max(finished_at) FROM collection_runs WHERE account_id=? AND id<>? AND state<>'skipped'", (account_id, job)
        ).fetchone()[0]
    try:
        if not force and last and (datetime.fromisoformat(now) - datetime.fromisoformat(last)).total_seconds() < 3600:
            state = "skipped"
            return {"state": state, "account_id": account_id}
        account, observation = provider.account_info()
        if account.id != account_id:
            raise SocialError("El proveedor devolvió otra cuenta", "authorization")
        discovered = provider.list_publications()
        present = {post.external_id for post, _ in discovered}
        missing = [row["external_id"] for row in due if row["external_id"] not in present
                   and row["external_id"].isdigit()]
        specific = provider.query_publications(missing) if missing else []
        details["missing_posts"] = len(set(missing) - {post.external_id for post, _ in specific})
        with repo.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            save_account(db, account)
            if observation is not None:
                count = save_snapshot(db, observation, account=True)
                details["saved"] += count
                details["duplicates"] += 1 - count
                details["missing_metrics"] += sum(value is None for value in observation.values.values())
            for post, snapshot in [*discovered, *specific]:
                if post.account_id != account_id or (snapshot is not None and snapshot.publication_id != post.id):
                    raise SocialError("El proveedor devolvió una publicación de otra cuenta", "authorization")
                exists = db.execute("SELECT 1 FROM publications WHERE id=?", (post.id,)).fetchone()
                save_publication(db, post)
                details["new_publications"] += int(exists is None)
                if snapshot is None:
                    continue
                count = save_snapshot(db, snapshot)
                details["saved"] += count
                details["duplicates"] += 1 - count
                details["missing_metrics"] += sum(value is None for value in snapshot.values.values())
                _mark_window(db, post.id, snapshot.observed_at)
        state = "complete"
        return {"state": state, "account_id": account_id, **details, **getattr(getattr(provider, "transport", None), "stats", {})}
    except SocialError as exc:
        details["error_kind"] = exc.kind
        state = "failed"
        raise
    except Exception:
        details["error_kind"] = "unexpected"
        state = "failed"
        raise
    finally:
        details.update(getattr(getattr(provider, "transport", None), "stats", {}))
        details["seconds"] = round(monotonic() - started, 3)
        with repo.connect() as db:
            db.execute("UPDATE collection_runs SET finished_at=?, state=?, details=? WHERE id=?",
                       (utc(), state, encode(details), job))


def disconnect(repo, account_id, *, local_only=False):
    with account_lock(account_id):
        with repo.connect() as db:
            row = db.execute("SELECT provider FROM accounts WHERE id=?", (account_id,)).fetchone()
        if row is None:
            raise SocialError("Cuenta desconocida")
        if row["provider"] == "tiktok":
            if local_only:
                SecretStore().delete(account_id)
            else:
                load_provider(account_id).revoke()
        with repo.connect() as db:
            db.execute("DELETE FROM accounts WHERE id=?", (account_id,))
        return {"deleted": account_id, "remote_revocation": row["provider"] == "tiktok" and not local_only}


def account_status(db):
    accounts = rows(db, """
        SELECT a.id, a.platform, a.name, a.provider, a.scopes,
         (SELECT max(finished_at) FROM collection_runs WHERE account_id=a.id AND state='complete') AS last_success,
         (SELECT max(finished_at) FROM collection_runs WHERE account_id=a.id AND state<>'skipped') AS last_attempt,
         (SELECT state FROM collection_runs WHERE account_id=a.id AND state<>'skipped'
          ORDER BY started_at DESC LIMIT 1) AS last_state,
         (SELECT min(j.due_at) FROM collection_jobs j JOIN publications p ON p.id=j.publication_id
          WHERE p.account_id=a.id AND j.observed_at IS NULL AND j.skipped_at IS NULL) AS next_window
        FROM accounts a ORDER BY a.platform, a.id
    """)
    for account in accounts:
        last = account["last_attempt"]
        account["next_eligible_sync"] = utc(datetime.fromisoformat(last) + timedelta(hours=1)) if last else None
    return accounts
