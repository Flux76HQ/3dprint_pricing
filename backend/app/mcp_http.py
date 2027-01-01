"""The HTTP side of the MCP server: `/mcp`, the OAuth endpoints and their metadata, the consent page, the one-time upload page and the small API of the
settings screen (`/api/mcp`).

Cookies and OAuth tokens never stand in for each other: `/mcp` takes a token only, the web API takes a session only. CORS is given only to the
endpoints that use no cookie."""
import html
import json
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from flask import Blueprint, Response, current_app, g, jsonify, make_response, redirect, request
from itsdangerous import BadData, URLSafeTimedSerializer

from . import mcp_oauth, mcp_server, mcp_tools, relying_party as rp
from .http import ApiError, RateLimiter, config, json_body, login_required, pool
from .i18n import tr, user_language
from .mcp_bridge import ToolError, call
from .mcp_oauth import OAuthError, SCOPE

bp = Blueprint("mcp", __name__)
SETTINGS_KEY = "mcp:settings"
MAX_MCP_BODY = 9 * 1024 * 1024                        # the largest file sent inside a request, as base64
UPLOAD_EXTENSIONS = ".stl,.3mf,.gcode"
registrations = RateLimiter(20, 900)
token_requests = RateLimiter(300, 60)
CORS_PATHS = ("/mcp", "/oauth/register", "/oauth/token", "/oauth/revoke", "/.well-known/oauth-")
# Reached by other programs without a cookie, so the same-origin check of the app (CSRF) does not apply to them.
COOKIELESS = ("/mcp", "/oauth/register", "/oauth/token", "/oauth/revoke", "/mcp-upload/")


def cookieless(path: str) -> bool:
    return path == "/mcp" or path.startswith(COOKIELESS[1:])


# --- settings ------------------------------------------------------------------------------------

def settings() -> dict:
    with pool().read() as conn:
        row = conn.execute("SELECT value FROM app_state WHERE key = %s", (SETTINGS_KEY,)).fetchone()
    try:
        stored = json.loads(row["value"]) if row else {}
    except ValueError:
        stored = {}
    return {"enabled": bool(stored.get("enabled", True)), "public_url": str(stored.get("public_url") or "")}


def base_url() -> str:
    """The public address of the app, which every URL an assistant gets is built from: what an administrator set, else the address the app is pinned to
    (`RP_ORIGINS`), else the one this request came in on (the proxy's word)."""
    return (settings()["public_url"] or rp.public_origin()).rstrip("/")


def mcp_url() -> str:
    return f"{base_url()}/mcp"


def _clean_url(value) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018 - raises for a port that is not one
    except ValueError:
        raise ApiError(400, "mcp.err_url") from None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        raise ApiError(400, "mcp.err_url")
    return f"{parts.scheme}://{parts.netloc}".lower()


def _off() -> "Response | None":
    if settings()["enabled"]:
        return None
    return make_response(jsonify({"error": tr("mcp.off")}), 404)


@bp.after_app_request
def _cors(response):
    if request.path.startswith(CORS_PATHS):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Mcp-Protocol-Version, Mcp-Session-Id"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        response.headers["Access-Control-Expose-Headers"] = "WWW-Authenticate"
        response.headers["Cache-Control"] = "no-store"
    return response


# --- metadata (RFC 9728 and RFC 8414) ------------------------------------------------------------

@bp.route("/.well-known/oauth-protected-resource", methods=["GET", "OPTIONS"])
@bp.route("/.well-known/oauth-protected-resource/mcp", methods=["GET", "OPTIONS"])
def protected_resource():
    if request.method == "OPTIONS":
        return "", 204
    return _off() or jsonify({"resource": mcp_url(), "authorization_servers": [base_url()], "scopes_supported": [SCOPE],
                              "bearer_methods_supported": ["header"], "resource_name": "3D Print Pricing"})


@bp.route("/.well-known/oauth-authorization-server", methods=["GET", "OPTIONS"])
@bp.route("/.well-known/oauth-authorization-server/mcp", methods=["GET", "OPTIONS"])
def authorization_server():
    if request.method == "OPTIONS":
        return "", 204
    base = base_url()
    return _off() or jsonify({
        "issuer": base, "authorization_endpoint": f"{base}/oauth/authorize", "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register", "revocation_endpoint": f"{base}/oauth/revoke", "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": list(mcp_oauth.AUTH_METHODS), "scopes_supported": [SCOPE],
        "authorization_response_iss_parameter_supported": True})


# --- OAuth ---------------------------------------------------------------------------------------

def _oauth_error(exc: OAuthError):
    response = make_response(jsonify({"error": exc.code, "error_description": exc.description}), exc.status)
    if exc.status == 401:
        response.headers["WWW-Authenticate"] = "Basic"
    return response


def _form() -> dict:
    if request.is_json:
        data = request.get_json(silent=True)
        values = {str(k): v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
    else:
        values = request.form.to_dict()
    basic = request.authorization
    if basic and basic.type == "basic" and basic.username:
        values["client_id"], values["client_secret"] = basic.username, basic.password or ""
    return values


@bp.route("/oauth/register", methods=["POST", "OPTIONS"])
def register():
    if request.method == "OPTIONS":
        return "", 204
    off = _off()
    if off:
        return off
    metadata = request.get_json(silent=True)
    if not isinstance(metadata, dict):
        return _oauth_error(OAuthError("invalid_client_metadata", "Send a JSON object"))
    try:
        registrations.check(request.remote_addr or "?")
        return jsonify(mcp_oauth.register_client(metadata)), 201
    except ApiError:
        return _oauth_error(OAuthError("temporarily_unavailable", "Too many registrations from this address", 429))
    except OAuthError as exc:
        return _oauth_error(exc)


@bp.route("/oauth/token", methods=["POST", "OPTIONS"])
def token():
    if request.method == "OPTIONS":
        return "", 204
    off = _off()
    if off:
        return off
    token_requests.check(request.remote_addr or "?")
    try:
        response = jsonify(mcp_oauth.token_request(_form()))
    except OAuthError as exc:
        return _oauth_error(exc)
    response.headers["Pragma"] = "no-cache"
    return response


@bp.route("/oauth/revoke", methods=["POST", "OPTIONS"])
def revoke():
    if request.method == "OPTIONS":
        return "", 204
    token_requests.check(request.remote_addr or "?")
    mcp_oauth.revoke_token(_form().get("token", ""))
    return "", 200


# --- the consent page ----------------------------------------------------------------------------

def _page(title: str, body: str, status: int = 200, form_action: str = "'self'") -> Response:
    """A page of the server itself: no script, its own strict policy, never framed, never kept."""
    document = (f"<!DOCTYPE html><html lang=\"{html.escape(_language())}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                f"<title>{html.escape(title)}</title><link rel=\"stylesheet\" href=\"/css/consent.css\"></head><body><main><h1>{html.escape(title)}</h1>{body}</main></body></html>")
    response = make_response(document, status)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = f"default-src 'none'; style-src 'self'; form-action {form_action}; base-uri 'none'; frame-ancestors 'none'"
    response.headers["Referrer-Policy"] = "same-origin"         # with no-referrer a browser sends Origin: null with the form
    return response


def _language() -> str:
    from .i18n import request_language
    return request_language()


def _p(key: str, **params) -> str:
    return f"<p>{html.escape(tr(key, **params))}</p>"


def _error_page(key: str, status: int = 400) -> Response:
    return _page(tr("mcp.consent_title"), _p(key), status)


def _callback_source(uri: str) -> str:
    """The one outside source the consent form may end up at: a browser checks `form-action` against the redirect that follows the post."""
    parts = urlsplit(uri)
    if parts.scheme in ("http", "https"):
        host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
        source = f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port else "")
    else:
        source = f"{parts.scheme}:"
    return source if all(c not in source for c in " ;,'\"") else ""


def _redirect_with(uri: str, **params):
    parts = urlsplit(uri)
    query = parse_qsl(parts.query, keep_blank_values=True) + [(k, v) for k, v in params.items() if v]
    return redirect(urlunsplit(parts._replace(query=urlencode(query))), 302)


def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config().session_secret, salt="printpricing-oauth-consent")


@bp.get("/oauth/authorize")
def authorize():
    if not settings()["enabled"]:
        return _error_page("mcp.off", 404)
    try:
        info = mcp_oauth.check_authorize_request(request.args.to_dict(), mcp_url())
    except OAuthError as exc:
        return _error_page("mcp.unknown_client" if exc.description == "unknown_client" else "mcp.unknown_redirect")
    if info["error"]:
        return _redirect_with(info["redirect_uri"], error=info["error"].code, error_description=info["error"].description, state=info["state"], iss=base_url())
    if not g.user_id:
        # Also for someone who is signed in: the session cookie is SameSite=Strict, so it does not come along from another site. The app's own page
        # does have it, and comes straight back here (main.js).
        return redirect("/?" + urlencode({"next": request.full_path.rstrip("?")}), 302)
    mcp_oauth.begin_consent(info["client"]["client_id"])
    signed = _signer().dumps({**{k: info[k] for k in ("redirect_uri", "state", "code_challenge", "resource")},
                              "client_id": info["client"]["client_id"], "user_id": str(g.user_id)})
    with pool().read() as conn:
        name = conn.execute("SELECT display_name FROM users WHERE id = %s", (g.user_id,)).fetchone()["display_name"]
    parts = urlsplit(info["redirect_uri"])
    body = (_p("mcp.consent_intro", app=info["client"]["client_name"], user=name)
            + _p("mcp.consent_can") + _p("mcp.consent_cannot")
            + _p("mcp.consent_returns", host=parts.netloc or parts.scheme + ":") + _p("mcp.consent_revoke")
            + '<form method="post" action="/oauth/authorize">'
            + f'<input type="hidden" name="request" value="{html.escape(signed)}">'
            + f'<button name="decision" value="allow" class="primary">{html.escape(tr("mcp.allow"))}</button> '
            + f'<button name="decision" value="deny">{html.escape(tr("mcp.deny"))}</button></form>')
    return _page(tr("mcp.consent_title"), body, form_action=f"'self' {_callback_source(info['redirect_uri'])}".strip())


@bp.post("/oauth/authorize")
def decide():
    if not settings()["enabled"]:
        return _error_page("mcp.off", 404)
    if not g.user_id:
        return _error_page("mcp.not_signed_in", 401)
    try:
        data = _signer().loads(request.form.get("request", ""), max_age=600)
    except BadData:
        return _error_page("mcp.expired")
    if data.get("user_id") != str(g.user_id):
        return _error_page("mcp.other_user", 403)
    client = mcp_oauth.get_client(data["client_id"])
    if not client or not any(mcp_oauth.same_redirect(u, data["redirect_uri"]) for u in client["redirect_uris"]):
        return _error_page("mcp.unknown_client")
    if request.form.get("decision") != "allow":
        return _redirect_with(data["redirect_uri"], error="access_denied", state=data["state"], iss=base_url())
    code = mcp_oauth.issue_code(g.user_id, data["client_id"], data["redirect_uri"], data["code_challenge"], data["resource"])
    return _redirect_with(data["redirect_uri"], code=code, state=data["state"], iss=base_url())


# --- MCP -----------------------------------------------------------------------------------------

def _unauthorized(invalid: bool):
    challenge = f'Bearer resource_metadata="{base_url()}/.well-known/oauth-protected-resource", scope="{SCOPE}"'
    if invalid:
        challenge += ', error="invalid_token", error_description="The access token is not valid"'
    response = make_response(jsonify({"error": "unauthorized"}), 401)
    response.headers["WWW-Authenticate"] = challenge
    return response


@bp.route("/mcp", methods=["POST", "GET", "DELETE", "OPTIONS"])
def endpoint():
    if request.method == "OPTIONS":
        return "", 204
    off = _off()
    if off:
        return off
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    value = value.strip() if scheme.lower() == "bearer" else ""
    identity = mcp_oauth.verify_access_token(value, mcp_url()) if value else None
    if not identity:
        return _unauthorized(bool(value))
    if request.method != "POST":
        response = make_response(jsonify({"error": "Method not allowed"}), 405)       # no streams and no sessions
        response.headers["Allow"] = "POST"
        return response
    version = request.headers.get("Mcp-Protocol-Version")
    if version and version not in mcp_server.SUPPORTED_PROTOCOLS:
        return jsonify({"error": "Unsupported MCP protocol version"}), 400
    if (request.content_length or 0) > MAX_MCP_BODY:
        return jsonify({"error": "Request too large"}), 413
    try:
        message = json.loads(request.get_data(as_text=True))
    except ValueError:
        return jsonify({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}), 400
    from . import VERSION
    context = mcp_tools.Context(identity["user_id"], user_language(identity["user_id"]) or "nl", base_url(), config().max_upload_mb * 1024 * 1024)
    if isinstance(message, list):
        if not 1 <= len(message) <= 20:
            return jsonify({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid batch"}}), 400
        replies = [r for r in (mcp_server.handle(m, context, VERSION) for m in message) if r is not None]
        return jsonify(replies) if replies else ("", 202)
    reply = mcp_server.handle(message, context, VERSION)
    return jsonify(reply) if reply is not None else ("", 202)


# --- one-time upload links -----------------------------------------------------------------------

def _upload_form(link: dict, message: str = "", status: int = 200) -> Response:
    accept = "image/*" if link["purpose"] == "photo" else UPLOAD_EXTENSIONS
    body = (message + _p("mcp.upload_intro_photo" if link["purpose"] == "photo" else "mcp.upload_intro")
            + '<form method="post" enctype="multipart/form-data">'
            + f'<input type="file" name="file" accept="{accept}" required> <button class="primary">{html.escape(tr("mcp.upload_send"))}</button></form>')
    return _page(tr("mcp.upload_title"), body, status)


@bp.route("/mcp-upload/<token>", methods=["GET", "POST"])
def upload(token):
    """The link is the permission (32 random bytes, 30 minutes, one file): it acts for the person whose assistant made it, and does only this."""
    token_requests.check(request.remote_addr or "?")
    wants_page = "text/html" in request.headers.get("Accept", "")
    link = mcp_oauth.open_upload(token) if settings()["enabled"] else None
    if not link:
        return _error_page("mcp.upload_gone", 404) if wants_page else (jsonify({"error": tr("mcp.upload_gone")}), 404)
    if request.method == "GET":
        return _upload_form(link)
    file = request.files.get("file")
    if file is None or not file.filename:
        return (_upload_form(link, _p("files.pick"), 400) if wants_page else (jsonify({"error": tr("files.pick")}), 400))
    if not mcp_oauth.claim_upload(token):
        return jsonify({"error": tr("mcp.upload_gone")}), 409
    result = None
    try:
        data = file.stream.read(config().max_upload_mb * 1024 * 1024 + 1)
        language = user_language(link["user_id"]) or "nl"
        if link["purpose"] == "photo":
            call(link["user_id"], "POST", f"/api/projects/{link['project_id']}/listing/photos", upload=(file.filename, data), language=language)
            result = {"photo_added": True}
        else:
            stored = call(link["user_id"], "POST", "/api/print-files", upload=(file.filename, data), language=language)
            result = {"file_id": stored["id"], "filename": stored["filename"]}
    except ToolError as exc:
        message = str(exc)
        return (_upload_form(link, f"<p class=\"error\">{html.escape(message)}</p>", 400) if wants_page else (jsonify({"error": message}), 400))
    finally:
        mcp_oauth.finish_upload(token, result)
    return _page(tr("mcp.upload_title"), _p("mcp.upload_done")) if wants_page else jsonify(result)


# --- the settings screen -------------------------------------------------------------------------

def _tool_titles() -> list[dict]:
    return [{"name": name, "title": tr(f"mcp.tool.{name}"), "kind": tool["kind"]} for name, tool in mcp_tools.TOOLS.items()]


@bp.get("/api/mcp")
@login_required
def status():
    found = settings()
    base = base_url()
    host = urlsplit(base).hostname or ""
    return jsonify({"enabled": found["enabled"], "url": f"{base}/mcp", "secure": base.startswith("https://") or host in mcp_oauth.LOOPBACK_HOSTS,
                    "can_configure": g.role == "admin", "public_url": found["public_url"] if g.role == "admin" else None,
                    "tools": _tool_titles(), "apps": mcp_oauth.connected_apps(g.user_id)})


@bp.delete("/api/mcp/apps/<client_id>")
@login_required
def revoke_app(client_id):
    if not mcp_oauth.revoke_app(g.user_id, client_id):
        raise ApiError(404, "err.not_found")
    return jsonify({"ok": True})


@bp.put("/api/mcp/settings")                       # administrators (access.ADMIN_ONLY)
def save_settings():
    body = json_body()
    found = settings()
    if "enabled" in body:
        found["enabled"] = body["enabled"] is True
    if "public_url" in body:
        found["public_url"] = _clean_url(body["public_url"])
    with pool().connection() as conn:
        conn.execute("INSERT INTO app_state (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                     (SETTINGS_KEY, json.dumps(found)))
    return jsonify({"ok": True})


@bp.get("/api/mcp/clients")                        # administrators (access.ADMIN_ONLY)
def clients():
    return jsonify(mcp_oauth.manual_clients())


def _redirect_value(value) -> str:
    text = str(value or "").strip()
    if text and not mcp_oauth.valid_redirect_uri(text):
        raise ApiError(400, "mcp.err_redirect")
    return text


@bp.post("/api/mcp/clients")
def create_client():
    body = json_body()
    name = str(body.get("name") or "").strip()
    if not name:
        raise ApiError(400, "mcp.err_name")
    try:
        client_id, secret = mcp_oauth.create_manual_client(name, _redirect_value(body.get("redirect_uri")))
    except OAuthError:
        raise ApiError(409, "mcp.too_many") from None
    return jsonify({"client_id": client_id, "client_secret": secret}), 201           # the only time the secret leaves the server


@bp.put("/api/mcp/clients/<client_id>")
def update_client(client_id):
    if not mcp_oauth.set_redirect(client_id, _redirect_value(json_body().get("redirect_uri"))):
        raise ApiError(404, "err.not_found")
    return jsonify({"ok": True})


@bp.delete("/api/mcp/clients/<client_id>")
def delete_client(client_id):
    if not mcp_oauth.delete_manual_client(client_id):
        raise ApiError(404, "err.not_found")
    return jsonify({"ok": True})
