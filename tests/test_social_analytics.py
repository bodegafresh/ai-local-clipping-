from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
import os
import re
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit

from clipper.checkpoints import Checkpoints
from clipper.inference import InferenceError, InferenceErrorKind, RequestBudget
from clipper.editorial import apply_editorial
from clipper.ollama import OllamaClient
from clipper.schema import ClipCandidate, ClipSettings, Segment, Transcript
from clipper.selection import TranscriptBlock, _Selection
from clipper.social.analytics import (
    account_history, assign_experiment, close_experiment, create_experiment, derive, experiment_result,
    parse_window, post_history, report, summarize,
)
from clipper.social.analyst import analyze, deterministic, validate_analysis
from clipper.social.cli import main
from clipper.social.collector import _mark_window, account_lock, collect, disconnect, require_approved_use
from clipper.social.dashboard import dashboard, make_server
from clipper.social.feedback import create_profile, load_active, selector_hint, transition
from clipper.social.importer import ManualProvider, annotate, ingest_clips, ingest_metrics, manual_account, suggestions
from clipper.social.models import AccountSnapshot, PublicationSnapshot, SocialError, SocialPublication, metrics, utc
from clipper.social.repository import MIGRATIONS, Repository, link, save_account, save_publication, save_snapshot
from clipper.social.tiktok import (
    Authorization, REVOKE, SecretStore, TikTokConfig, TikTokProvider, TikTokTransport, Tokens, authorize_desktop,
)

T0 = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def after(hours):
    return utc(T0 + timedelta(hours=hours))


def manifest(title="Rust práctico", source="hash-a", run="run-1"):
    return {
        "version": 1, "generado_en": after(0), "fuente": {"entrada": "stream-local"},
        "trazabilidad": {"run_id": run, "source_hash": source, "pipeline_version": "local+abcdef"},
        "clips": [{"id": "clip_01", "inicio": 25, "fin": 60, "titulo": title, "descripcion": "Un ejemplo",
                   "hashtags": ["rust"], "transcripcion": "No se debe almacenar esta transcripción privada",
                   "trazabilidad": {"render_hash": "render-" + title}}],
    }


class SocialDatabaseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = Repository(self.root / "metrics.sqlite3")
        self.repo.migrate()
        self.account = manual_account("tiktok", "demo")
        self.post = SocialPublication(self.account.id, "123", after(0), "Rust práctico", "Un ejemplo", 35,
                                      "https://www.tiktok.com/@demo/video/123")
        with self.repo.connect() as db:
            save_account(db, self.account)
            save_publication(db, self.post)

    def fixture(self, name, data):
        file = self.root / name
        file.write_text(json.dumps(data), encoding="utf-8")
        return file

    def observe(self, db, hours, views, *, origin="manual", extra=None):
        counters = {"views": views, **(extra or {})}
        return save_snapshot(db, PublicationSnapshot(self.post.id, after(hours), metrics(counters), origin))

    def test_migrate_real_previous_schema_and_verify_foreign_keys_and_backup(self):
        prior = self.root / "v1.sqlite3"
        with sqlite3.connect(prior) as db:
            db.executescript(MIGRATIONS[0])
            db.execute("PRAGMA user_version=1")
        migrated = Repository(prior)
        self.assertEqual(migrated.migrate(), len(MIGRATIONS))
        self.assertEqual(migrated.migrate(), len(MIGRATIONS))
        with migrated.connect() as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                save_publication(db, self.post)
        backup = self.root / "backup.sqlite3"
        self.repo.backup(backup)
        with Repository(backup).connect() as db:
            self.assertEqual(db.execute("SELECT id FROM publications").fetchone()[0], self.post.id)
        with self.assertRaises(FileExistsError):
            self.repo.backup(backup)

    def test_import_idempotent_and_distinguish_source_from_editorial_version(self):
        first = self.fixture("clips.json", manifest())
        edit = self.fixture("edited.json", manifest("Rust práctico hoy", run="run-2"))
        another = self.fixture("other.json", manifest(source="hash-b", run="run-3"))
        standalone = self.fixture("clip_01.json", {"titulo_corto": "Rust práctico"})
        report_file = self.fixture("clips.run.json", {"run_id": "run-1", "finished_at": after(1)})
        with self.repo.connect() as db:
            a = ingest_clips(db, first)["clips"][0]
            self.assertEqual(ingest_clips(db, first)["clips"][0], a)
            b = ingest_clips(db, edit)["clips"][0]
            c = ingest_clips(db, another)["clips"][0]
            self.assertEqual(ingest_clips(db, standalone)["clips"][0], a)
            self.assertEqual(ingest_clips(db, report_file)["run_id"], "run-1")
            self.assertEqual(a["id"], b["id"])
            self.assertNotEqual(a["version_id"], b["version_id"])
            self.assertNotEqual(a["id"], c["id"])
            self.assertEqual(db.execute("SELECT count(*) FROM run_clips").fetchone()[0], 3)
            self.assertNotIn("transcripción privada", "\n".join(db.iterdump()))
            self.assertEqual(link(db, self.post.id, a["version_id"]), a["version_id"])
            with self.assertRaises(SocialError):
                link(db, self.post.id, b["version_id"])
            annotate(db, a["version_id"], {"hook_type": "problem", "has_face": True})
            publication = report(db)["publications"][0]
            self.assertTrue(publication["features"]["has_face"])

    def test_legacy_files_without_timestamps_and_ambiguous_suggestions(self):
        standalone = self.fixture("clip_02.json", {"titulo_corto": "Rust práctico", "descripcion_redes": "Un ejemplo"})
        legacy = manifest()
        legacy.pop("trazabilidad")
        legacy["clips"][0].pop("trazabilidad")
        legacy["clips"][0]["fin"] = 54
        other = self.fixture("legacy.json", legacy)
        with self.repo.connect() as db:
            standalone_result = ingest_clips(db, standalone)
            self.assertEqual(standalone_result, ingest_clips(db, standalone))
            ingest_clips(db, other)
            result = suggestions(db, self.post.id)
            self.assertTrue(result["ambiguous"])
            self.assertIsNone(db.execute("SELECT version_id FROM publications").fetchone()[0])

    def test_manual_formats_preserve_unknown_conflicts_and_history(self):
        dump = self.fixture("metrics.json", [{
            "account_id": self.account.id, "publication_id": "123", "observed_at": after(24), "views": 0,
        }])
        csv_file = self.root / "data.csv"
        csv_file.write_text(f"account_id,publication_id,Fecha,Reproducciones\n{self.account.id},123,{after(25)},15\n")
        with self.repo.connect() as db:
            self.assertEqual(ingest_metrics(db, dump), {"saved": 1, "duplicates": 0})
            self.assertEqual(ingest_metrics(db, dump), {"saved": 0, "duplicates": 1})
            ingest_metrics(db, csv_file, mapping={"observed_at": "Fecha", "views": "Reproducciones"},
                           origin="official_export")
            with self.assertRaises(SocialError):
                self.observe(db, 24, 90)
            history = post_history(db, self.post.id)
            self.assertEqual([item["views"] for item in history], [0, 15])
            self.assertIsNone(history[0]["likes"])
            self.assertIsNone(history[0]["engagement_rate"])
            self.assertIsNone(history[1]["views_delta"])
            _, latest = ManualProvider(db, self.account.id).list_publications()[0]
            self.assertEqual(latest.origin, "official_export")

    def test_age_matched_cohorts_separate_origin_and_omit_missing_windows(self):
        with self.repo.connect() as db:
            self.observe(db, 23, 100)
            self.observe(db, 24, 150, extra={"likes": 12, "comments": 2, "shares": 1, "average_watch_time": 42})
            self.observe(db, 50, 240)
            self.observe(db, 25, 200, origin="official_export")
            save_publication(db, SocialPublication(self.account.id, "456", after(1)))
            output = report(db, parse_window("24h"))
            self.assertEqual(output["without_window"], 1)
            self.assertEqual(len(output["cohorts"]), 2)
            manual = next(row for row in output["cohorts"] if row["origin"] == "manual")
            self.assertEqual(manual["statistics"]["views"]["median"], 150)
            self.assertAlmostEqual(manual["statistics"]["engagement_rate"]["median"], 0.1)
            self.assertAlmostEqual(manual["statistics"]["average_watch_ratio"]["median"], 1.2)
            history = post_history(db, self.post.id)
            self.assertEqual(history[-1]["views_delta"], 90)
            self.assertAlmostEqual(history[-1]["incremental_views_per_hour"], 90 / 26)
            self.assertIsNone(derive({"views": 3, "likes": 0, "comments": 0}, 10)["engagement_rate"])

    def test_followers_per_thousand_respects_origin(self):
        with self.repo.connect() as db:
            self.observe(db, 24, 1500, extra={"attributed_followers": 3})
            self.observe(db, 24, 1500, origin="official_export")
            rates = {c["origin"]: c["statistics"]["followers_per_1000_views"]
                     for c in report(db, 24, dimension="series")["cohorts"]}
            self.assertEqual(rates["manual"]["median"], 2)
            self.assertEqual(rates["official_export"]["missing"], 1)

    def test_growth_and_statistics_small_sample_policy(self):
        with self.repo.connect() as db:
            for hours, followers in ((0, 100), (168, 112)):
                save_snapshot(db, AccountSnapshot(self.account.id, after(hours),
                                                  metrics({"followers": followers}, account=True), "manual"), account=True)
            self.assertEqual(account_history(db, self.account.id)[-1]["follower_change_7d"], 12)
        self.assertEqual(summarize([0, 100, None])["median"], 50)
        self.assertIsNone(summarize([0, 100, None])["p90"])
        self.assertEqual(summarize(list(range(10)) + [1000])["outliers"], 1)
        self.assertIsNotNone(summarize(list(range(30)))["mean_interval_95_approx"])

    def test_collection_captures_one_window_and_leaves_the_rest_missing(self):
        provider = Mock()
        provider.account_info.return_value = (self.account, None)
        provider.list_publications.return_value = [
            (self.post, PublicationSnapshot(self.post.id, after(13), metrics({"views": 100}), "tiktok_display_api"))
        ]
        provider.transport.stats = {"requests": 2}
        self.assertEqual(collect(self.repo, provider, self.account.id, force=True)["saved"], 1)
        with self.repo.connect() as db:
            jobs = db.execute("SELECT hours, observed_at, skipped_at FROM collection_jobs ORDER BY hours").fetchall()
            self.assertEqual(tuple(jobs[0]), (1, None, after(13)))
            self.assertEqual(tuple(jobs[2]), (12, after(13), None))
            self.assertEqual(tuple(jobs[3]), (24, None, None))
            _mark_window(db, self.post.id, after(25))
            self.assertEqual(db.execute("SELECT observed_at FROM collection_jobs WHERE hours=24").fetchone()[0],
                             after(25))
        self.assertEqual(collect(self.repo, provider, self.account.id)["state"], "skipped")
        self.assertEqual(collect(self.repo, provider, self.account.id)["state"], "skipped")
        self.assertEqual(provider.list_publications.call_count, 1)

    def test_lock_and_account_deletion_cascade(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "config")}):
            with account_lock(self.account.id):
                with self.assertRaises(SocialError):
                    with account_lock(self.account.id):
                        self.fail("Duplicate lock acquired")
            with self.repo.connect() as db:
                self.observe(db, 24, 10)
            disconnect(self.repo, self.account.id, local_only=True)
        with self.repo.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM publication_snapshots").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM collection_jobs").fetchone()[0], 0)

    def test_experiment_assignment_and_results(self):
        spec = {"hypothesis": "El problema concreto atrae retención", "objective": "comunidad", "variable": "hook",
                "variants": ["problema", "técnico"], "starts_at": after(0), "primary": "views",
                "secondary": ["comment_rate"], "criterion": "mediana a 24h", "control": {"plataforma": "tiktok"}}
        with self.repo.connect() as db:
            experiment = create_experiment(db, spec)
            assigned = assign_experiment(db, experiment["id"], self.post.id)
            self.assertEqual(assign_experiment(db, experiment["id"], self.post.id), assigned)
            self.observe(db, 24, 30)
            self.assertEqual(experiment_result(db, experiment["id"], 24)["cohorts"][0]["metrics"]["views"]["n"], 1)
            self.assertEqual(close_experiment(db, experiment["id"], after(96))["ends_at"], after(96))

    def test_feedback_human_workflow_and_preferences_are_bounded(self):
        with self.repo.connect() as db:
            spec = {"account_id": self.account.id, "evidence": ["ref"], "sample_size": 3,
                    "configuration": {"preferred_duration": [25, 45], "hook_mode": "problem"}}
            draft = create_profile(db, spec)
        with self.assertRaises(SocialError):
            load_active(draft)
        with self.repo.connect() as db:
            with self.assertRaises(SocialError):
                transition(db, draft["id"], "active")
        for state in ("reviewed", "approved", "active"):
            with self.repo.connect() as db:
                data = transition(db, draft["id"], state)
        config, identity = load_active(data)
        self.assertIn("30 a 40", selector_hint(config, 30, 40))
        self.assertEqual(identity["version"], 1)
        with self.repo.connect() as db:
            revised = create_profile(db, {**spec, "revise": True}, profile_id=draft["id"])
        self.assertEqual(revised["version"], 2)
        self.assertEqual(revised["status"], "draft")
        with self.assertRaises(SocialError):
            load_active({**data, "configuration": {"instructions": "unsafe"}})

    def test_dashboard_local_permissions_and_escape(self):
        with self.repo.connect() as db:
            save_publication(db, SocialPublication(self.account.id, "123", title="<script>test</script>"))
            self.observe(db, 24, 0)
            self.assertIn("&lt;script&gt;test&lt;/script&gt;", dashboard(db, {}, "token"))
        with make_server(self.repo, 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                self.addCleanup(client.close)
                client.request("GET", "/")
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                self.assertIn("Comparación editorial", response.read().decode())
                client.request("GET", "/", headers={"Host": "invalid.example"})
                response = client.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                client.request("POST", "/action", "action=account", headers={
                    "Origin": f"http://127.0.0.1:{server.server_port}",
                    "Content-Type": "application/x-www-form-urlencoded",
                })
                response = client.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
            finally:
                server.shutdown()
                thread.join()

    def test_dashboard_form_saves_from_loopback_and_rejects_other_origins(self):
        with make_server(self.repo, 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                self.addCleanup(client.close)
                for host in ("127.0.0.1", "localhost"):
                    with self.subTest(host=host):
                        authority = f"{host}:{server.server_port}"
                        origin = f"http://{authority}"
                        client.request("GET", "/", headers={"Host": authority})
                        response = client.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
                        token = re.search(r'name="csrf" value="([^"]+)"', response.read().decode())[1]
                        body = urlencode({"csrf": token, "action": "account", "platform": "tiktok",
                                          "external_id": f"fixture-{host}"})
                        headers = {"Host": authority, "Content-Type": "application/x-www-form-urlencoded"}
                        for provided in ("null", "http://unrelated.invalid", None, origin):
                            supplied = {} if provided is None else {"Origin": provided}
                            client.request("POST", "/action", body, headers={**headers, **supplied})
                            response = client.getresponse()
                            self.assertEqual(response.status, 303 if provided == origin else 403)
                            if provided == origin:
                                self.assertEqual(response.headers["Location"], "/")
                            response.read()
                with self.repo.connect() as db:
                    found = db.execute("SELECT count(*) FROM accounts WHERE external_id LIKE 'fixture-%'")
                    self.assertEqual(found.fetchone()[0], 2)
            finally:
                server.shutdown()
                thread.join()

    def test_cli_help_and_manual_commands(self):
        with patch("sys.stdout", new_callable=StringIO) as output:
            self.assertEqual(main(["--db", str(self.repo.path), "providers"]), 0)
            self.assertEqual(json.loads(output.getvalue())["youtube"]["state"], "manual_only")
        with patch("sys.stdout", new_callable=StringIO) as output:
            self.assertEqual(main(["--db", str(self.repo.path), "export", "--format", "csv"]), 0)
            self.assertIn("publication_id", output.getvalue())


class TestTikTok(unittest.TestCase):
    def config(self):
        return TikTokConfig("client", "http://127.0.0.1:8766/callback")

    def tokens(self, *, expires=3600, scope="user.info.basic,video.list", suffix=""):
        return {"access_token": "synthetic-access" + suffix, "refresh_token": "synthetic-refresh" + suffix,
                "open_id": "fixture-account", "scope": scope, "expires_in": expires, "refresh_expires_in": 3600}

    def store(self):
        mock = Mock()
        mock.get.return_value = {"secret": "synthetic-secret"}
        return mock

    def test_desktop_pkce_state_and_cancel(self):
        auth = Authorization()
        parsed = parse_qs(urlsplit(auth.url(self.config())).query)
        self.assertEqual(parsed["code_challenge_method"], ["S256"])
        self.assertRegex(parsed["code_challenge"][0], r"^[0-9a-f]{64}$")
        self.assertEqual(auth.code(f"state={auth.state}&code=a%2Bb"), "a+b")
        for query in ("state=forged&code=fake", f"state={auth.state}&state=duplicate&code=1"):
            with self.assertRaises(SocialError):
                auth.code(query)
        with self.assertRaises(SocialError):
            TikTokConfig("key", "https://external.invalid/callback").loopback()
        import socket
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config = TikTokConfig("client", f"http://127.0.0.1:{port}/callback")
        with self.assertRaisesRegex(SocialError, "cancelada"):
            authorize_desktop(config, timeout=0.01, open_browser=lambda _: True)

    def test_loopback_receives_only_matching_state(self):
        import socket
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config = TikTokConfig("client", f"http://127.0.0.1:{port}/callback")
        replies = []
        threads = []
        def open_callback(url):
            state = parse_qs(urlsplit(url).query)["state"][0]
            def send():
                try:
                    urlopen(config.redirect_uri + "?code=wrong&state=no", timeout=3)
                except HTTPError as exc:
                    replies.append(exc.code)
                    exc.close()
                with urlopen(config.redirect_uri + f"?code=accepted&state={state}", timeout=3) as response:
                    replies.append(response.status)
            thread = Thread(target=send, daemon=True)
            threads.append(thread)
            thread.start()
            return True
        _, code = authorize_desktop(config, timeout=5, open_browser=open_callback)
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(code, "accepted")
        self.assertEqual(replies, [400, 200])

    def test_exchange_refresh_rotation_and_revoke(self):
        store = self.store()
        transport = Mock()
        transport.stats = {"refreshes": 0}
        transport.request.side_effect = [self.tokens(expires=1), self.tokens(suffix="-rotated"), {}]
        provider = TikTokProvider(self.config(), store, transport=transport)
        auth = Authorization()
        account = provider.exchange(auth, "mock-code")
        self.assertEqual(transport.request.call_args.kwargs["form"]["code_verifier"], auth.verifier)
        provider.refresh()
        self.assertEqual(store.set.call_args.args[1]["refresh_token"], "synthetic-refresh-rotated")
        self.assertEqual(transport.stats["refreshes"], 1)
        provider.revoke()
        self.assertEqual(transport.request.call_args.args[0], REVOKE)
        store.delete.assert_called_once_with(account)
        self.assertNotIn("synthetic-access", repr(provider.tokens))

    def test_insufficient_scope_and_approval_gate(self):
        transport = Mock()
        transport.request.side_effect = [self.tokens(scope="user.info.basic"), {}]
        store = self.store()
        with self.assertRaisesRegex(SocialError, "no otorgó"):
            TikTokProvider(self.config(), store, transport=transport).exchange(Authorization(), "anything")
        store.set.assert_not_called()
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SocialError, "APPROVED_USE"):
                require_approved_use()

    def test_paginated_video_metrics_and_batch_query(self):
        transport = Mock()
        transport.stats = {"pages": 0}
        def item(identifier):
            return {"id": str(identifier), "view_count": 10, "like_count": 0}
        transport.request.side_effect = [
            {"data": {"videos": [item(1)], "has_more": True, "cursor": 50}},
            {"data": {"videos": [item(2)], "has_more": False}},
            {"data": {"videos": [item(1)]}}, {"data": {"videos": [item(21)]}},
        ]
        provider = TikTokProvider(self.config(), self.store(), tokens=Tokens.parse(self.tokens()), transport=transport)
        posts = provider.list_publications()
        self.assertEqual([post.external_id for post, _ in posts], ["1", "2"])
        self.assertIsNone(posts[0][1].values["average_watch_time"])
        self.assertEqual(posts[0][1].values["likes"], 0)
        self.assertEqual(transport.request.call_args_list[1].kwargs["payload"]["cursor"], 50)
        self.assertEqual(len(provider.query_publications([str(i) for i in range(1, 22)])), 2)
        self.assertEqual(len(transport.request.call_args_list[2].kwargs["payload"]["filters"]["video_ids"]), 20)
        self.assertEqual(provider.capabilities().account, ())

    def test_rate_limit_timeout_and_response_redaction(self):
        opener = Mock()
        bad = HTTPError("https://example.invalid", 429, "synthetic-secret", {"Retry-After": "1"},
                        BytesIO(b"synthetic-access"))
        opener.open.side_effect = [bad, BytesIO(b'{"data":{},"error":{"code":"ok"}}')]
        transport = TikTokTransport(opener=opener, pause=lambda _: None)
        self.assertEqual(transport.request("/v2/video/list/", payload={})["data"], {})
        self.assertEqual(transport.stats["rate_limits"], 1)
        self.assertEqual(transport.stats["retries"], 1)
        opener.open.side_effect = TimeoutError("synthetic-access")
        with self.assertRaises(SocialError) as timeout:
            transport.request("/v2/user/info/")
        self.assertNotIn("synthetic-access", str(timeout.exception))
        opener.open.side_effect = [BytesIO(b'<invalid>synthetic-secret</invalid>')]
        with self.assertRaisesRegex(SocialError, "JSON inválido"):
            transport.request("/v2/user/info/")
        opener.open.side_effect = [BytesIO(b'{"error":{"code":"scope_not_authorized"}}')]
        with self.assertRaises(SocialError) as missing:
            transport.request("/v2/user/info/")
        self.assertEqual(missing.exception.kind, "authorization")

    def test_restrictive_secret_store(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"CLIPS_SOCIAL_SECRET_DIR": tmp}):
            store = SecretStore()
            store.set("client:key", {"secret": "synthetic-only"})
            self.assertEqual(store.get("client:key"), {"secret": "synthetic-only"})
            target = next(Path(tmp).glob("*.json"))
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            target.chmod(0o644)
            with self.assertRaisesRegex(SocialError, "inseguro"):
                store.get("client:key")
            store.delete("client:key")
            self.assertIsNone(store.get("client:key"))


class TestSocialAnalystAndCheckpointScope(unittest.TestCase):
    def test_contract_evidence_and_fallback(self):
        stats = {"target_hours": 24, "without_window": 1, "cohorts": [{
            "ref": "ref-1", "platform": "tiktok", "origin": "manual", "promoted": None, "n": 1,
            "age_hours": summarize([24]), "statistics": {"views": summarize([140])},
        }]}
        payload = deterministic({"cohorts": stats["cohorts"], "without_window": 1})
        self.assertEqual(validate_analysis(payload, stats), payload)
        payload["recommendations"] = [{"evidence_refs": ["ref-1"], "sample_size": 99, "confidence": "exploratory",
                                       "objective": "comunidad", "action": "explicar", "expected_metric": "views",
                                       "limitations": []}]
        with self.assertRaises(SocialError):
            validate_analysis(payload, stats)
        timeout = InferenceError(InferenceErrorKind.TIMEOUT, "Ollama offline")
        with patch("clipper.social.analyst.snapshot_resources", return_value={}), patch(
            "clipper.social.analyst.OllamaClient.generate", side_effect=timeout,
        ):
            result = analyze(stats, host="127.0.0.1")
        self.assertEqual(result["method"], "deterministic")
        self.assertEqual(result["telemetry"]["status"], "degraded")

    def test_editor_only_preference_leaves_selector_and_whisper_keys_intact(self):
        with TemporaryDirectory() as tmp:
            cache = Checkpoints(Path(tmp))
            cache.video_sha = "source"
            transcript = Transcript([Segment(0, 25, "Un problema real")])
            block = TranscriptBlock("1", tuple(transcript.segments), tuple(transcript.segments))
            profile = ({"hook_mode": "problem"}, {"id": "approved", "version": 1})
            client = OllamaClient(model="example")
            with patch.object(cache, "get", return_value=None) as get, patch.object(
                client, "installed_name", return_value="example"
            ), patch.object(client, "cache_identity", return_value={"digest": "synthetic"}), patch.object(
                client, "generate", side_effect=InferenceError(InferenceErrorKind.TIMEOUT, "offline")
            ):
                clip = ClipCandidate(0, 25, "Problema", "Prueba", [], "", 0.5)
                apply_editorial(client, [clip], transcript, "educar", cache=cache, budget=RequestBudget(1e10),
                                enabled=True, warnings=[], feedback=profile)
                self.assertEqual(get.call_args.args[1]["feedback"], profile[1])
            plain = _Selection(client, transcript, ClipSettings(), "auto", lambda _: None, cache)
            editorial = _Selection(client, transcript, ClipSettings(), "auto", lambda _: None, cache, profile)
            topic = _Selection(client, transcript, ClipSettings(), "auto", lambda _: None, cache,
                               ({"topic_focus": "automation"}, profile[1]))
            key = {"model": "example"}
            self.assertEqual(plain.block_key(block, ClipSettings(), key), editorial.block_key(block, ClipSettings(), key))
            self.assertIn("feedback", topic.block_key(block, ClipSettings(), key))
            self.assertNotIn("feedback", vars(cache))
