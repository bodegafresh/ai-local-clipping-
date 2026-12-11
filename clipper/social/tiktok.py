"""Official TikTok Desktop Login Kit and read-only Display API adapter."""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import getpass
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import webbrowser

from ..checkpoints import atomic_json
from ..inference import InferenceError, strict_json
from .models import (
    AccountSnapshot, MetricCapabilities, PublicationSnapshot, SocialAccount, SocialError,
    SocialPublication, identifier, metrics, number, public_url, utc,
)

BASE = "https://open.tiktokapis.com"
AUTHORIZE = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN = "/v2/oauth/token/"
REVOKE = "/v2/oauth/revoke/"
REQUIRED = frozenset(("user.info.basic", "video.list"))
STATS = ("follower_count", "following_count", "likes_count", "video_count")
VIDEO_FIELDS = ("id", "create_time", "title", "video_description", "duration", "share_url",
                "view_count", "like_count", "comment_count", "share_count")
VIDEO_MAP = {"views": "view_count", "likes": "like_count", "comments": "comment_count", "shares": "share_count"}
ACCOUNT_MAP = dict(zip(("followers", "following", "likes", "videos"), STATS))
MAX_RESPONSE = 2 * 1024 * 1024


def api_text(value, limit):
    if value is None:
        return None
    if not isinstance(value, str):
        raise SocialError("Display API devolvió un campo de texto inválido", "network")
    return value[:limit]


@dataclass(frozen=True)
class TikTokConfig:
    client_key: str
    redirect_uri: str
    stats: bool = False

    @classmethod
    def from_environment(cls, stats: bool = False):
        key = os.getenv("CLIPS_TIKTOK_CLIENT_KEY", "")
        if not key or len(key) > 128 or not key.isascii() or not key.isalnum():
            raise SocialError("Configura CLIPS_TIKTOK_CLIENT_KEY", "configuration")
        redirect = os.getenv("CLIPS_TIKTOK_REDIRECT_URI", "http://127.0.0.1:8766/callback")
        result = cls(key, redirect, stats)
        result.loopback()
        return result

    def loopback(self):
        url = urlsplit(self.redirect_uri)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}
                or not url.port or not url.path or url.query or url.fragment or url.username or url.password):
            raise SocialError("Configura una URI Desktop HTTP loopback con puerto y ruta registrados", "configuration")
        return url

    @property
    def scopes(self):
        return sorted(REQUIRED | ({"user.info.stats"} if self.stats else set()))


def secret_root() -> Path:
    root = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "ai-local-clipping/social"


class SecretStore:
    """Secret Service by default; explicit owner-only file backend for headless systems."""

    def __init__(self):
        directory = os.getenv("CLIPS_SOCIAL_SECRET_DIR")
        self.directory = Path(directory).expanduser() if directory else None
        self.command = shutil.which("secret-tool") if self.directory is None else None
        if self.directory is None and not self.command:
            raise SocialError("Se requiere Secret Service (secret-tool) o CLIPS_SOCIAL_SECRET_DIR", "configuration")
        if self.directory is not None:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            info = self.directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise SocialError("El directorio de secretos debe pertenecer al usuario y tener modo 0700",
                                  "configuration")

    def _file(self, key):
        return self.directory / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def _secret_tool(self, action, key, value=None):
        command = [self.command, action]
        if action == "store":
            command.append("--label=AI Local Clipping TikTok")
        command.extend(["service", "ai-local-clipping-tiktok", "entry", key])
        try:
            result = subprocess.run(command, input=value, text=True, capture_output=True, timeout=25, check=False)
        except subprocess.TimeoutExpired:
            raise SocialError("Secret Service no respondió", "configuration") from None
        if result.returncode and (action == "store" or result.stderr):
            raise SocialError("Secret Service no está disponible o está bloqueado", "configuration")
        return result.stdout.strip() if result.returncode == 0 else None

    def get(self, key):
        if self.directory is None:
            result = self._secret_tool("lookup", key)
            return json.loads(result) if result else None
        try:
            fd = os.open(self._file(key), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise SocialError("Archivo de secretos inseguro; se requiere modo 0600", "configuration")
            return json.load(stream)

    def set(self, key, data):
        if self.directory is None:
            self._secret_tool("store", key, json.dumps(data))
        else:
            atomic_json(self._file(key), data)

    def delete(self, key):
        if self.directory is None:
            self._secret_tool("clear", key)
        else:
            self._file(key).unlink(missing_ok=True)

    def configure_client(self, config):
        if not sys.stdin.isatty():
            raise SocialError("Configura el secreto desde una terminal interactiva", "configuration")
        secret = getpass.getpass("Client secret de TikTok: ")
        if not secret.strip():
            raise SocialError("El secreto está vacío", "configuration")
        self.set("client:" + config.client_key, {"secret": secret})


@dataclass(frozen=True)
class Tokens:
    open_id: str = field(repr=False)
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    scopes: tuple[str, ...]
    expires_at: float
    refresh_expires_at: float

    @classmethod
    def parse(cls, raw, now=None, *, require_scopes=True):
        try:
            now = datetime.now(timezone.utc).timestamp() if now is None else now
            keys = [raw["open_id"], raw["access_token"], raw["refresh_token"]]
            granted = {scope.strip() for scope in raw["scope"].split(",")}
            scopes = tuple(sorted(granted & (REQUIRED | {"user.info.stats"})))
            access_lifetime = number(raw["expires_in"])
            refresh_lifetime = number(raw["refresh_expires_in"])
            if not all(isinstance(key, str) and key for key in keys) or not access_lifetime or not refresh_lifetime:
                raise ValueError()
        except (KeyError, ValueError, TypeError, AttributeError):
            raise SocialError("Respuesta OAuth inválida", "authorization") from None
        if require_scopes and not REQUIRED <= set(scopes):
            raise SocialError("TikTok no otorgó user.info.basic y video.list", "authorization")
        return cls(*keys, scopes, now + access_lifetime, now + refresh_lifetime)


@dataclass(frozen=True)
class Authorization:
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(48), repr=False)

    def url(self, config):
        parameters = {
            "client_key": config.client_key, "response_type": "code", "scope": ",".join(config.scopes),
            "redirect_uri": config.redirect_uri, "state": self.state,
            "code_challenge": hashlib.sha256(self.verifier.encode()).hexdigest(), "code_challenge_method": "S256",
        }
        return AUTHORIZE + "?" + urlencode(parameters)

    def code(self, query):
        values = parse_qs(query, max_num_fields=20)
        state = values.get("state", [])
        if len(state) != 1 or not hmac.compare_digest(state[0].encode(), self.state.encode()):
            raise SocialError("El state de TikTok no coincide", "authorization")
        codes = values.get("code", [])
        if "error" in values or len(codes) != 1 or not codes[0]:
            raise SocialError("La autorización de TikTok fue rechazada", "authorization")
        return codes[0]


class LoopbackServer(HTTPServer):
    def get_request(self):
        socket, address = super().get_request()
        socket.settimeout(3)
        return socket, address


def authorize_desktop(config, *, timeout=180, open_browser=webbrowser.open):
    url = config.loopback()
    authorization = Authorization()
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            location = urlsplit(self.path)
            accepted = False
            if self.headers.get("Host") == url.netloc and location.path == url.path:
                try:
                    result["code"] = authorization.code(location.query)
                    accepted = True
                except (SocialError, ValueError):
                    try:
                        query = parse_qs(location.query, max_num_fields=20)
                    except ValueError:
                        query = {}
                    if query.get("state") == [authorization.state] and "error" in query:
                        result["declined"] = True
            body = ("Autorización recibida. Vuelve a la terminal." if accepted else "Solicitud no válida.").encode()
            self.send_response(200 if accepted else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with LoopbackServer(("127.0.0.1", url.port), Callback) as server:
        # The URL contains a PKCE challenge and ephemeral state, never a credential.
        link = authorization.url(config)
        if not open_browser(link):
            print(f"Abre esta URL de autorización en el navegador: {link}", file=sys.stderr)
        deadline = monotonic() + timeout
        while not result and monotonic() < deadline:
            server.timeout = min(0.5, max(0, deadline - monotonic()))
            server.handle_request()
    if "code" not in result:
        raise SocialError("Autorización de TikTok cancelada o vencida", "authorization")
    return authorization, result["code"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class TikTokTransport:
    def __init__(self, opener=None, *, pause=sleep, clock=monotonic):
        self.opener = opener or build_opener(NoRedirect())
        self.pause = pause
        self.clock = clock
        self.next_request = 0.0
        self.stats = {"requests": 0, "retries": 0, "rate_limits": 0, "pages": 0, "refreshes": 0,
                      "listing_truncated": False}

    def request(self, path, *, token=None, fields=(), payload=None, form=None, oauth=False):
        url = BASE + path + ("?" + urlencode({"fields": ",".join(fields)}) if fields else "")
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        body = None
        if form is not None:
            body = urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        request = Request(url, body, headers)
        attempts = 1 if oauth else 3  # OAuth exchanges can consume a code or rotate a refresh token.
        for attempt in range(attempts):
            self.pause(max(0, self.next_request - self.clock()))
            self.next_request = self.clock() + 0.15
            self.stats["requests"] += 1
            delay = 2**attempt
            try:
                with self.opener.open(request, timeout=10) as response:
                    data = response.read(MAX_RESPONSE + 1)
                if len(data) > MAX_RESPONSE:
                    raise SocialError("Respuesta de TikTok demasiado grande", "network")
                if not data and path == REVOKE:
                    return {}
                try:
                    result = strict_json(data)
                except InferenceError:
                    raise SocialError("JSON inválido desde TikTok", "network") from None
                return self._checked(result, oauth)
            except HTTPError as exc:
                status = exc.code
                retry_after = exc.headers.get("Retry-After", "")
                exc.close()
                if status in (400, 401, 403) and (oauth or status != 400):
                    raise SocialError(f"TikTok rechazó la autorización o los scopes (HTTP {status})",
                                      "authorization") from None
                if status == 429:
                    self.stats["rate_limits"] += 1
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        try:
                            delay = (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()
                        except (ValueError, TypeError, OverflowError):
                            pass
                if status not in (429, 500, 502, 503, 504) or attempt + 1 == attempts or delay > 15:
                    raise SocialError(f"TikTok respondió HTTP {status}", "network") from None
            except (TimeoutError, URLError, ConnectionError):
                if attempt + 1 == attempts:
                    raise SocialError("TikTok no respondió dentro del plazo de red", "network") from None
            self.stats["retries"] += 1
            self.pause(max(0.25, delay) if math.isfinite(delay) else 1)
        raise AssertionError("unreachable")

    @staticmethod
    def _checked(result, oauth):
        error = result.get("error")
        if isinstance(error, dict):
            error = error.get("code")
        if error not in (None, "", "ok"):
            if oauth or error in ("scope_not_authorized", "access_token_invalid", "scope_permission_missed"):
                raise SocialError("TikTok rechazó el token o los scopes", "authorization")
            raise SocialError("TikTok devolvió un error de API", "network")
        return result


class TikTokProvider:
    def __init__(self, config, store, *, tokens=None, transport=None, max_pages=10):
        self.config = config
        self.store = store
        self.tokens = tokens
        self.transport = transport or TikTokTransport()
        self.max_pages = max_pages

    @property
    def account_id(self):
        return identifier("account", "tiktok", self.tokens.open_id)

    def _oauth(self, path, values):
        secret = self.store.get("client:" + self.config.client_key)
        if not secret:
            raise SocialError("Configura el client secret con account secret tiktok", "configuration")
        return self.transport.request(path, form={
            "client_key": self.config.client_key, "client_secret": secret["secret"], **values,
        }, oauth=True)

    def exchange(self, authorization, code, *, persist=True):
        raw = self._oauth(TOKEN, {"grant_type": "authorization_code", "code": code,
                                  "redirect_uri": self.config.redirect_uri,
                                  "code_verifier": authorization.verifier})
        tokens = Tokens.parse(raw, require_scopes=False)
        if not REQUIRED <= set(tokens.scopes):
            self._oauth(REVOKE, {"token": tokens.access_token})
            raise SocialError("TikTok no otorgó user.info.basic y video.list", "authorization")
        self.tokens = tokens
        if persist:
            self.store.set(self.account_id, asdict(tokens))
        return self.account_id

    def refresh(self):
        now = datetime.now(timezone.utc).timestamp()
        if self.tokens.expires_at > now + 60:
            return
        if self.tokens.refresh_expires_at <= now:
            raise SocialError("La autorización venció. Conecta la cuenta nuevamente", "authorization")
        raw = self._oauth(TOKEN, {"grant_type": "refresh_token", "refresh_token": self.tokens.refresh_token})
        tokens = Tokens.parse(raw, now, require_scopes=False)
        if tokens.open_id != self.tokens.open_id:
            raise SocialError("La identidad de la cuenta cambió durante OAuth", "authorization")
        # Rotation invalidates the previous token even when permissions changed.
        self.store.set(self.account_id, asdict(tokens))
        self.tokens = tokens
        self.transport.stats["refreshes"] += 1

    def revoke(self):
        self.refresh()
        self._oauth(REVOKE, {"token": self.tokens.access_token})
        self.store.delete(self.account_id)

    def capabilities(self):
        scopes = set(self.tokens.scopes)
        return MetricCapabilities(tuple(VIDEO_MAP) if "video.list" in scopes else (),
                                  tuple(ACCOUNT_MAP) if "user.info.stats" in scopes else (), True)

    def _data(self, path, scope, fields, payload=None):
        self.refresh()
        if scope not in self.tokens.scopes:
            raise SocialError(f"Permiso insuficiente: {scope}", "authorization")
        result = self.transport.request(path, token=self.tokens.access_token, fields=fields, payload=payload)
        data = result.get("data")
        if not isinstance(data, dict):
            raise SocialError("Estructura inesperada de Display API", "network")
        return data

    def account_info(self):
        self.refresh()
        include_stats = bool(self.capabilities().account)
        row = self._data("/v2/user/info/", "user.info.basic",
                         ("open_id", "display_name", *STATS) if include_stats else ("open_id", "display_name")).get("user")
        if not isinstance(row, dict) or row.get("open_id") != self.tokens.open_id:
            raise SocialError("Display API devolvió otra identidad de cuenta", "authorization")
        account = SocialAccount(self.account_id, "tiktok", self.tokens.open_id, api_text(row.get("display_name"), 255),
                                "tiktok", self.tokens.scopes)
        values = metrics({key: row.get(field) if include_stats else None
                          for key, field in ACCOUNT_MAP.items()}, account=True)
        return account, AccountSnapshot(account.id, utc(), values, "tiktok_display_api")

    def _videos(self, data, allowed_ids=None):
        observed = utc()
        videos = data.get("videos")
        if not isinstance(videos, list):
            raise SocialError("Display API no devolvió una lista de videos", "network")
        result = []
        for row in videos:
            try:
                external_id = row["id"]
                if not isinstance(external_id, str) or not external_id.isdigit():
                    raise ValueError()
                if allowed_ids is not None and external_id not in allowed_ids:
                    raise ValueError()
                created = row.get("create_time")
                published = utc(datetime.fromtimestamp(number(created, integer=True), timezone.utc)) if created else None
                if published and published > observed:
                    raise ValueError()
                post = SocialPublication(self.account_id, external_id, published, api_text(row.get("title"), 512),
                                         api_text(row.get("video_description"), 4096), number(row.get("duration")),
                                         public_url(row.get("share_url")), origin="tiktok_display_api")
                values = metrics({key: row.get(field) for key, field in VIDEO_MAP.items()})
            except (ValueError, TypeError, KeyError, OverflowError, OSError):
                raise SocialError("Video inválido desde Display API", "network") from None
            result.append((post, PublicationSnapshot(post.id, observed, values, post.origin)))
        return result

    def list_publications(self):
        result = {}
        payload = {"max_count": 20}
        seen = set()
        for _ in range(self.max_pages):
            data = self._data("/v2/video/list/", "video.list", VIDEO_FIELDS, payload)
            self.transport.stats["pages"] += 1
            for post, snapshot in self._videos(data):
                result[post.external_id] = (post, snapshot)
            if data.get("has_more") is False:
                return list(result.values())
            cursor = data.get("cursor")
            if data.get("has_more") is not True or type(cursor) is not int or cursor in seen:
                raise SocialError("Paginación inválida desde TikTok", "network")
            seen.add(cursor)
            payload = {"max_count": 20, "cursor": cursor}
        self.transport.stats["listing_truncated"] = True
        return list(result.values())

    def query_publications(self, ids):
        result = []
        for index in range(0, len(ids), 20):
            batch = ids[index:index + 20]
            data = self._data("/v2/video/query/", "video.list", VIDEO_FIELDS, {"filters": {"video_ids": batch}})
            result.extend(self._videos(data, set(batch)))
        return result
