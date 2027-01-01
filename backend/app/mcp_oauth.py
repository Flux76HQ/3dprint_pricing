"""OAuth 2.1 for the MCP server: the store and the rules (no HTTP; `mcp_http.py` has the routes).

The method is App-Guidance's `mcp-oauth-server.md` (reference: MealieShopper). An assistant registers itself (dynamic client registration, RFC 7591),
sends the person to `/oauth/authorize` and, after their consent, exchanges a code with PKCE for an access token (1 hour) and a refresh token (30 days,
replaced at every use). Every code and token belongs to the person who consented and carries their session epoch, so a password reset or removing the
person ends their assistants. Only SHA-256 hashes are stored.

Two things differ from the reference, both for Microsoft Copilot Studio: a client may be confidential (`client_secret_post` / `client_secret_basic`), and
an administrator may make one by hand (client id and secret), which is the one case where PKCE may be left out, because the generic OAuth setup of the
Power Platform does not send it. A client that registers itself and is public must use PKCE, always."""
import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .http import pool

SCOPE = "printpricing"
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=30)
CODE_TTL = timedelta(minutes=5)
CONSENT_TTL = timedelta(minutes=15)                  # an open consent page keeps the registration of its app this long
MAX_CLIENTS = 100
MAX_REDIRECT_URIS = 10
AUTH_METHODS = ("none", "client_secret_post", "client_secret_basic")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
FORBIDDEN_SCHEMES = {"javascript", "data", "file", "vbscript", "about", "blob", "ftp", "ws", "wss"}
_PKCE = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class OAuthError(Exception):
    """An error with a code of RFC 6749 and an explanation for the developer of the client."""

    def __init__(self, code: str, description: str, status: int = 400):
        super().__init__(description)
        self.code, self.description, self.status = code, description, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def resource_ok(resource: str, resource_url: str) -> bool:
    """The resource (RFC 8707) is the MCP address itself or the site it is on."""
    origin = resource_url.rsplit("/", 1)[0]
    return resource.rstrip("/") in {resource_url.rstrip("/"), origin.rstrip("/")}


# --- clients -------------------------------------------------------------------------------------

def valid_redirect_uri(uri) -> bool:
    """https, http on this computer only (loopback), or an application's own scheme (`vscode://`)."""
    if not isinstance(uri, str) or not uri or len(uri) > 2000 or any(ch.isspace() for ch in uri):
        return False
    try:
        parts = urlsplit(uri)
        host = parts.hostname
    except ValueError:
        return False
    scheme = parts.scheme.lower()
    if not scheme or parts.fragment or parts.username or parts.password:
        return False
    if scheme == "https":
        return bool(host)
    if scheme == "http":
        return host in LOOPBACK_HOSTS
    if scheme in FORBIDDEN_SCHEMES:
        return False
    return bool(re.fullmatch(r"[a-z][a-z0-9+.-]*", scheme))


def same_redirect(registered: str, requested: str) -> bool:
    if registered == requested:
        return True
    a, b = urlsplit(registered), urlsplit(requested)            # RFC 8252: a native app picks a free loopback port at run time
    return a.scheme == b.scheme == "http" and a.hostname == b.hostname and a.hostname in LOOPBACK_HOSTS and (a.path, a.query) == (b.path, b.query)


def _clean_name(name) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(name or ""))).strip()[:80] or "Unknown app"


def _purge(conn) -> None:
    """Registrations that never got a grant go after a day; old codes and dead tokens go too."""
    now = _now()
    conn.execute("DELETE FROM oauth_codes WHERE expires_at < %s", (now - timedelta(hours=1),))
    conn.execute("DELETE FROM oauth_tokens WHERE refresh_expires < %s", (now,))
    conn.execute("DELETE FROM oauth_clients WHERE NOT manual AND created_at < %s AND client_id NOT IN (SELECT client_id FROM oauth_tokens)",
                 (now - timedelta(days=1),))


def _insert_client(conn, name, uris, method, manual) -> tuple[str, str]:
    client_id = "ppc_" + secrets.token_urlsafe(18)
    secret = "" if method == "none" else "pps_" + secrets.token_urlsafe(32)
    conn.execute("INSERT INTO oauth_clients (client_id, client_name, redirect_uris, auth_method, secret_hash, manual) VALUES (%s, %s, %s, %s, %s, %s)",
                 (client_id, name, _json(uris), method, digest(secret) if secret else "", manual))
    return client_id, secret


def _json(value) -> str:
    import json
    return json.dumps(value)


def register_client(metadata: dict) -> dict:
    uris = metadata.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > MAX_REDIRECT_URIS:
        raise OAuthError("invalid_redirect_uri", "redirect_uris must be a list of 1 to 10 addresses")
    if not all(valid_redirect_uri(uri) for uri in uris):
        raise OAuthError("invalid_redirect_uri", "A redirect address is not allowed (use https, http://localhost or an app scheme)")
    method = metadata.get("token_endpoint_auth_method") or "none"
    if method not in AUTH_METHODS:
        raise OAuthError("invalid_client_metadata", "Unsupported token_endpoint_auth_method")
    grants = metadata.get("grant_types") or ["authorization_code"]
    if not isinstance(grants, list) or not all(isinstance(g, str) for g in grants) or not set(grants) <= {"authorization_code", "refresh_token"} or "authorization_code" not in grants:
        raise OAuthError("invalid_client_metadata", "grant_types must be authorization_code (and optionally refresh_token)")
    name = _clean_name(metadata.get("client_name"))
    with pool().connection() as conn:
        _purge(conn)
        count = conn.execute("SELECT count(*) AS n FROM oauth_clients").fetchone()["n"]
        if count >= MAX_CLIENTS:
            # Nobody may block registration by filling the table: the oldest apps without a grant make room, never one with a consent under way.
            conn.execute("DELETE FROM oauth_clients WHERE client_id IN (SELECT client_id FROM oauth_clients WHERE NOT manual "
                         "AND (consent_at IS NULL OR consent_at < %s) AND client_id NOT IN (SELECT client_id FROM oauth_tokens) "
                         "AND client_id NOT IN (SELECT client_id FROM oauth_codes WHERE expires_at >= %s) ORDER BY created_at, rowid LIMIT %s)",
                         (_now() - CONSENT_TTL, _now(), count - MAX_CLIENTS + 1))
            if conn.execute("SELECT count(*) AS n FROM oauth_clients").fetchone()["n"] >= MAX_CLIENTS:
                raise OAuthError("temporarily_unavailable", "Too many registered apps; try again later", 503)
        client_id, secret = _insert_client(conn, name, uris, method, False)
    out = {"client_id": client_id, "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": method,
           "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": SCOPE}
    if secret:
        out.update(client_secret=secret, client_secret_expires_at=0)
    return out


def create_manual_client(name: str, redirect_uri: str) -> tuple[str, str]:
    """For an assistant that wants a client id and secret typed in (Copilot Studio, "Manual"). The redirect address is often only known after that:
    it can be set later (`set_redirect`)."""
    with pool().connection() as conn:
        if conn.execute("SELECT count(*) AS n FROM oauth_clients").fetchone()["n"] >= MAX_CLIENTS:
            raise OAuthError("temporarily_unavailable", "Too many registered apps", 503)
        return _insert_client(conn, _clean_name(name), [redirect_uri] if redirect_uri else [], "client_secret_post", True)


def set_redirect(client_id: str, redirect_uri: str) -> bool:
    with pool().connection() as conn:
        return conn.execute("UPDATE oauth_clients SET redirect_uris = %s WHERE client_id = %s AND manual RETURNING client_id",
                            (_json([redirect_uri]), client_id)).fetchone() is not None


def manual_clients() -> list[dict]:
    with pool().read() as conn:
        rows = conn.execute("SELECT client_id, client_name, redirect_uris, created_at FROM oauth_clients WHERE manual ORDER BY created_at").fetchall()
    return [{"client_id": r["client_id"], "name": r["client_name"], "redirect_uri": (r["redirect_uris"] or [""])[0] if r["redirect_uris"] else "",
             "created_at": r["created_at"].isoformat()} for r in rows]


def delete_manual_client(client_id: str) -> bool:
    with pool().connection() as conn:
        return conn.execute("DELETE FROM oauth_clients WHERE client_id = %s AND manual RETURNING client_id", (client_id,)).fetchone() is not None


def get_client(client_id: str) -> "dict | None":
    with pool().read() as conn:
        row = conn.execute("SELECT * FROM oauth_clients WHERE client_id = %s", (str(client_id or ""),)).fetchone()
    return dict(row) if row else None


def check_authorize_request(params: dict, resource_url: str) -> dict:
    """An authorization request, checked. An error about client_id or redirect_uri is raised (it must never be sent to the redirect address: that
    would be an open redirect); anything else comes back in `error`, to be sent there."""
    client = get_client(params.get("client_id", ""))
    if not client:
        raise OAuthError("invalid_client", "unknown_client")
    redirect_uri = params.get("redirect_uri", "")
    if not any(same_redirect(registered, redirect_uri) for registered in client["redirect_uris"]):
        raise OAuthError("invalid_request", "unknown_redirect")
    error = None
    challenge = params.get("code_challenge", "")
    pkce_optional = client["manual"] and client["auth_method"] != "none" and not challenge
    resource = params.get("resource")
    if params.get("response_type") != "code":
        error = OAuthError("unsupported_response_type", "Only response_type=code is supported")
    elif not pkce_optional and (params.get("code_challenge_method") != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge)):
        error = OAuthError("invalid_request", "PKCE with code_challenge_method=S256 is required")
    elif resource and not resource_ok(resource, resource_url):
        error = OAuthError("invalid_target", "Unknown resource")
    # Scopes a client adds by habit (offline_access, openid) are ignored: there is one thing to grant, and it is granted as a whole.
    return {"client": client, "redirect_uri": redirect_uri, "state": params.get("state", ""), "error": error,
            "code_challenge": challenge, "resource": resource or resource_url}


def begin_consent(client_id: str) -> None:
    with pool().connection() as conn:
        conn.execute("UPDATE oauth_clients SET consent_at = now() WHERE client_id = %s", (client_id,))


# --- codes and tokens ----------------------------------------------------------------------------

def issue_code(user_id, client_id: str, redirect_uri: str, code_challenge: str, resource: str) -> str:
    code = "ppo_" + secrets.token_urlsafe(32)
    with pool().connection() as conn:
        user = conn.execute("SELECT session_epoch FROM users WHERE id = %s", (user_id,)).fetchone()
        if user is None:
            raise OAuthError("access_denied", "Unknown user")
        conn.execute("INSERT INTO oauth_codes (code_hash, user_id, client_id, redirect_uri, code_challenge, resource, epoch, family, expires_at) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (digest(code), user_id, client_id, redirect_uri, code_challenge, resource, user["session_epoch"], secrets.token_hex(12), _now() + CODE_TTL))
    return code


def _authenticate_client(client_id: str, secret: str) -> dict:
    client = get_client(client_id)
    if not client:
        raise OAuthError("invalid_client", "Unknown client", 401)
    if client["auth_method"] != "none" and not hmac.compare_digest(digest(secret or ""), client["secret_hash"]):
        raise OAuthError("invalid_client", "Wrong client secret", 401)
    return client


def _new_tokens(conn, *, family, user_id, client_id, resource, epoch) -> dict:
    access, refresh = "ppa_" + secrets.token_urlsafe(32), "ppr_" + secrets.token_urlsafe(32)
    now = _now()
    conn.execute("INSERT INTO oauth_tokens (access_hash, refresh_hash, family, user_id, client_id, resource, epoch, access_expires, refresh_expires) "
                 "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                 (digest(access), digest(refresh), family, user_id, client_id, resource, epoch, now + ACCESS_TTL, now + REFRESH_TTL))
    return {"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()), "refresh_token": refresh, "scope": SCOPE}


def _user_epoch(conn, user_id):
    row = conn.execute("SELECT session_epoch FROM users WHERE id = %s", (user_id,)).fetchone()
    return row["session_epoch"] if row else None


def _pkce_ok(verifier: str, challenge: str) -> bool:
    if not _PKCE.fullmatch(verifier or ""):
        return False
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(expected, challenge)


def exchange_code(form: dict) -> dict:
    client = _authenticate_client(form.get("client_id", ""), form.get("client_secret", ""))
    reused = False
    with pool().connection() as conn:                 # a write transaction from the first read: two exchanges at once run one after the other
        row = conn.execute("SELECT * FROM oauth_codes WHERE code_hash = %s", (digest(form.get("code", "")),)).fetchone()
        if not row or row["client_id"] != client["client_id"]:
            raise OAuthError("invalid_grant", "Unknown or expired code")
        if row["used"]:
            # A code used twice was copied: revoke what came of it. Raised after the block, so the revocation is committed.
            conn.execute("UPDATE oauth_tokens SET revoked = 1 WHERE family = %s", (row["family"],))
            reused = True
        else:
            conn.execute("UPDATE oauth_codes SET used = 1 WHERE code_hash = %s", (row["code_hash"],))
            if row["expires_at"] < _now():
                raise OAuthError("invalid_grant", "This code has expired")
            if row["redirect_uri"] != form.get("redirect_uri", ""):
                raise OAuthError("invalid_grant", "redirect_uri does not match the authorization request")
            if row["code_challenge"]:
                if not _pkce_ok(form.get("code_verifier", ""), row["code_challenge"]):
                    raise OAuthError("invalid_grant", "PKCE check failed")
            elif form.get("code_verifier"):
                raise OAuthError("invalid_grant", "PKCE check failed")
            resource = form.get("resource")
            if resource and resource.rstrip("/") != row["resource"].rstrip("/"):
                raise OAuthError("invalid_target", "resource does not match the authorization request")
            if row["epoch"] != _user_epoch(conn, row["user_id"]):
                raise OAuthError("invalid_grant", "The sign-in changed since the consent; try again")
            return _new_tokens(conn, family=row["family"], user_id=row["user_id"], client_id=client["client_id"], resource=row["resource"], epoch=row["epoch"])
    assert reused
    raise OAuthError("invalid_grant", "This code was already used")


def refresh(form: dict) -> dict:
    client = _authenticate_client(form.get("client_id", ""), form.get("client_secret", ""))
    with pool().connection() as conn:
        row = conn.execute("SELECT * FROM oauth_tokens WHERE refresh_hash = %s", (digest(form.get("refresh_token", "")),)).fetchone()
        if not row or row["client_id"] != client["client_id"] or row["revoked"]:
            raise OAuthError("invalid_grant", "Unknown or revoked refresh token")
        if not row["rotated"]:
            if row["refresh_expires"] < _now():
                raise OAuthError("invalid_grant", "The refresh token has expired")
            if row["epoch"] != _user_epoch(conn, row["user_id"]):
                raise OAuthError("invalid_grant", "The sign-in changed; give the app permission again")
            conn.execute("UPDATE oauth_tokens SET rotated = 1 WHERE refresh_hash = %s", (row["refresh_hash"],))
            return _new_tokens(conn, family=row["family"], user_id=row["user_id"], client_id=client["client_id"], resource=row["resource"], epoch=row["epoch"])
        conn.execute("UPDATE oauth_tokens SET revoked = 1 WHERE family = %s", (row["family"],))          # an old one used again: somebody has a copy
    raise OAuthError("invalid_grant", "This refresh token was already used")


def token_request(form: dict) -> dict:
    grant = form.get("grant_type")
    if grant == "authorization_code":
        return exchange_code(form)
    if grant == "refresh_token":
        return refresh(form)
    raise OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token")


def verify_access_token(token: str, resource_url: str) -> "dict | None":
    """The person and app behind a valid access token, or None."""
    if not token.startswith("ppa_") or len(token) > 200:
        return None
    now = _now()
    with pool().read() as conn:
        row = conn.execute("SELECT t.access_hash, t.user_id, t.client_id, t.resource, t.epoch, t.access_expires, t.revoked, t.last_used_at, "
                           "c.client_name, u.session_epoch AS user_epoch FROM oauth_tokens t JOIN oauth_clients c ON c.client_id = t.client_id "
                           "JOIN users u ON u.id = t.user_id WHERE t.access_hash = %s", (digest(token),)).fetchone()
    if not row or row["revoked"] or row["access_expires"] < now or row["epoch"] != row["user_epoch"] or not resource_ok(row["resource"], resource_url):
        return None
    if row["last_used_at"] is None or row["last_used_at"] < now - timedelta(minutes=1):             # written at most once a minute
        with pool().connection() as conn:
            conn.execute("UPDATE oauth_tokens SET last_used_at = %s WHERE access_hash = %s", (now, row["access_hash"]))
    return {"user_id": row["user_id"], "client_id": row["client_id"], "client_name": row["client_name"]}


def revoke_token(token: str) -> None:
    """RFC 7009: never an error, also not for an unknown token. One token of a grant revokes the whole grant."""
    value = digest(token or "")
    with pool().connection() as conn:
        row = conn.execute("SELECT family FROM oauth_tokens WHERE access_hash = %s OR refresh_hash = %s", (value, value)).fetchone()
        if row:
            conn.execute("UPDATE oauth_tokens SET revoked = 1 WHERE family = %s", (row["family"],))


# --- the apps of one person ----------------------------------------------------------------------

def connected_apps(user_id) -> list[dict]:
    with pool().read() as conn:
        rows = conn.execute(
            "SELECT c.client_id, c.client_name, t.created_at, t.last_used_at FROM oauth_clients c JOIN oauth_tokens t ON t.client_id = c.client_id "
            "JOIN users u ON u.id = t.user_id WHERE t.user_id = %s AND t.refresh_expires > %s AND t.epoch = u.session_epoch "
            "AND t.family NOT IN (SELECT family FROM oauth_tokens WHERE revoked) ORDER BY t.created_at", (user_id, _now())).fetchall()
    apps: dict = {}
    for row in rows:
        app = apps.setdefault(row["client_id"], {"client_id": row["client_id"], "name": row["client_name"], "connected_at": row["created_at"].isoformat(), "last_used_at": None})
        used = row["last_used_at"].isoformat() if row["last_used_at"] else None
        if used and (app["last_used_at"] is None or used > app["last_used_at"]):
            app["last_used_at"] = used
    return sorted(apps.values(), key=lambda a: a["connected_at"], reverse=True)


def revoke_app(user_id, client_id: str) -> bool:
    """Takes away what this app may do for this person. False when the person has no such app."""
    with pool().connection() as conn:
        gone = conn.execute("DELETE FROM oauth_tokens WHERE user_id = %s AND client_id = %s RETURNING family", (user_id, client_id)).fetchall()
        conn.execute("DELETE FROM oauth_codes WHERE user_id = %s AND client_id = %s", (user_id, client_id))
    return bool(gone)


# --- upload links --------------------------------------------------------------------------------

UPLOAD_TTL = timedelta(minutes=30)


def create_upload(user_id, purpose: str, project_id=None) -> tuple[str, str]:
    """(the token of the link, the id by which the assistant asks what arrived)."""
    token, upload_id = "ppu_" + secrets.token_urlsafe(32), str(uuid.uuid4())
    with pool().connection() as conn:
        conn.execute("DELETE FROM mcp_uploads WHERE expires_at < %s", (_now() - timedelta(days=1),))
        epoch = _user_epoch(conn, user_id)
        conn.execute("INSERT INTO mcp_uploads (token_hash, id, user_id, epoch, purpose, project_id, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                     (digest(token), upload_id, user_id, epoch, purpose, project_id, _now() + UPLOAD_TTL))
    return token, upload_id


def open_upload(token: str) -> "dict | None":
    """The link behind a token while it can still be used."""
    with pool().read() as conn:
        row = conn.execute("SELECT m.* FROM mcp_uploads m JOIN users u ON u.id = m.user_id WHERE m.token_hash = %s AND NOT m.used "
                           "AND m.expires_at >= %s AND m.epoch = u.session_epoch", (digest(token), _now())).fetchone()
    return dict(row) if row else None


def claim_upload(token: str) -> bool:
    with pool().connection() as conn:
        return conn.execute("UPDATE mcp_uploads SET used = 1 WHERE token_hash = %s AND NOT used RETURNING id", (digest(token),)).fetchone() is not None


def finish_upload(token: str, result: "dict | None") -> None:
    """What arrived; None gives the link back (the file was refused, so it may be tried again)."""
    with pool().connection() as conn:
        if result is None:
            conn.execute("UPDATE mcp_uploads SET used = 0 WHERE token_hash = %s", (digest(token),))
        else:
            conn.execute("UPDATE mcp_uploads SET result = %s WHERE token_hash = %s", (_json(result), digest(token)))


def upload_status(user_id, upload_id: str) -> "dict | None":
    with pool().read() as conn:
        row = conn.execute("SELECT purpose, result, used, expires_at FROM mcp_uploads WHERE id = %s AND user_id = %s", (upload_id, user_id)).fetchone()
    if not row:
        return None
    state = "done" if row["result"] is not None else "expired" if row["expires_at"] < _now() else "waiting"
    return {"upload_id": upload_id, "state": state, "purpose": row["purpose"], "result": row["result"]}
