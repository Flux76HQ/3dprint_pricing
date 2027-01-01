"""Passkey authentication: onboarding, login, recovery codes, step-up.

The first person to set the app up is the owner (an administrator who cannot be removed); onboarding is closed as soon as
that user exists, and is guarded by SETUP_CODE from the environment so that whoever reaches the URL first cannot claim the app.
Everyone else comes in through an invitation (`invites.py`) and is managed in `users.py`. Everybody may hold several passkeys.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from flask import Blueprint, g, jsonify, make_response, request

from . import mcp_bridge, passwords, relying_party as rp
from . import webauthn as wa
from .http import ApiError, RateLimiter, config, json_body, login_required, pool

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
log = logging.getLogger(__name__)

COOKIE = "pp_session"
CHALLENGE_TTL = 300
RECOVERY_CODE_COUNT = 8
# No 0/O/1/I: these are copied off paper, so the alphabet avoids look-alikes.
RECOVERY_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_DASHES = "-‐‑‒–—−"  # hyphen-minus and typographic dashes are transcription noise

setup_limiter = RateLimiter(limit=10, window_seconds=900)


# --- sessions ---------------------------------------------------------------

def issue_session(response, user_id, conn=None) -> None:
    """Call after the transaction that made or changed the user has committed: the session carries the user's epoch as it is now.
    A caller that is still inside its own transaction passes it as `conn` (a second connection would wait for it)."""
    cfg = config()
    now = datetime.now(timezone.utc)
    if conn is None:
        with pool().connection() as own:
            epoch = own.execute("SELECT session_epoch FROM users WHERE id = %s", (user_id,)).fetchone()["session_epoch"]
    else:
        epoch = conn.execute("SELECT session_epoch FROM users WHERE id = %s", (user_id,)).fetchone()["session_epoch"]
    token = jwt.encode(
        {"sub": str(user_id), "ep": epoch, "iat": now, "exp": now + timedelta(hours=cfg.session_hours)},
        cfg.session_secret,
        algorithm="HS256",
    )
    response.set_cookie(
        COOKIE, token, max_age=cfg.session_hours * 3600, httponly=True,
        secure=rp.cookie_secure(), samesite="Strict", path="/",
    )


def load_session() -> None:
    """Who is calling: the cookie says which user, the database says whether that user still exists, is still in the same
    epoch (a reset signs a person out everywhere) and what role they have now (a demotion takes effect at once)."""
    g.user_id, g.role, g.is_owner = None, None, False
    actor = request.environ.get(mcp_bridge.ACTOR)            # a tool of the MCP server, made inside this process (mcp_bridge.py)
    if actor:
        with pool().read() as conn:
            row = conn.execute("SELECT role, is_owner FROM users WHERE id = %s", (uuid.UUID(actor),)).fetchone()
        if row is not None:
            g.user_id, g.role, g.is_owner = uuid.UUID(actor), row["role"], row["is_owner"]
        return
    token = request.cookies.get(COOKIE)
    if not token or not (request.path.startswith("/api/") or request.path == "/oauth/authorize"):
        return
    try:
        claims = jwt.decode(token, config().session_secret, algorithms=["HS256"])
        user_id = uuid.UUID(claims["sub"])
        epoch = int(claims.get("ep", 0))            # a session from before epochs existed is epoch 0
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        return
    with pool().read() as conn:
        row = conn.execute("SELECT role, is_owner, session_epoch FROM users WHERE id = %s", (user_id,)).fetchone()
    if row is not None and row["session_epoch"] == epoch:
        g.user_id, g.role, g.is_owner = user_id, row["role"], row["is_owner"]


# --- challenges ---------------------------------------------------------------

def _store_challenge(conn, kind, *, purpose=None, user_id=None, data=None) -> bytes:
    challenge = wa.new_challenge()
    conn.execute("DELETE FROM webauthn_challenges WHERE expires_at < now()")
    conn.execute(
        "INSERT INTO webauthn_challenges (challenge, kind, purpose, user_id, data, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (challenge, kind, purpose, user_id, json.dumps(data or {}), datetime.now(timezone.utc) + timedelta(seconds=CHALLENGE_TTL)),
    )
    return challenge


def _consume_challenge(conn, client_data_json: bytes, kind, *, purpose=None, user_id=None):
    """Single-use. Purpose and user are matched in the query, not checked afterwards."""
    try:
        challenge = wa.b64u_decode(json.loads(client_data_json)["challenge"])
    except Exception:
        raise ApiError(400, "auth.bad_request") from None
    row = conn.execute(
        "DELETE FROM webauthn_challenges WHERE challenge = %s AND kind = %s "
        "AND purpose IS %s AND user_id IS %s "
        "AND expires_at > now() RETURNING challenge, data",
        (challenge, kind, purpose, user_id),
    ).fetchone()
    if row is None:
        raise ApiError(400, "auth.challenge_expired")
    return row


def _credential_payload(body: dict) -> dict:
    cred = body.get("credential")
    if not isinstance(cred, dict) or not isinstance(cred.get("response"), dict):
        raise ApiError(400, "auth.bad_passkey_data")
    return cred


def _registration_options(user_id, name, display_name, challenge, exclude) -> dict:
    cfg = config()
    return {
        "challenge": wa.b64u_encode(challenge),
        "rp": {"id": rp.rp_id(), "name": cfg.rp_name},
        "user": {"id": wa.b64u_encode(user_id.bytes), "name": name, "displayName": display_name},
        "pubKeyCredParams": [{"type": "public-key", "alg": -7}],
        "authenticatorSelection": {"residentKey": "preferred", "userVerification": "preferred"},
        "attestation": "none",
        "timeout": 120000,
        "excludeCredentials": [
            {"type": "public-key", "id": wa.b64u_encode(bytes(c))} for c in exclude
        ],
    }


def _verify_registration(conn, cred: dict, challenge_row_kind, *, purpose=None, user_id=None):
    try:
        client_data = wa.b64u_decode(cred["response"]["clientDataJSON"])
        raw_id = wa.b64u_decode(cred["rawId"])
    except (KeyError, wa.WebAuthnError, ValueError):
        raise ApiError(400, "auth.bad_passkey_data") from None
    row = _consume_challenge(conn, client_data, challenge_row_kind, purpose=purpose, user_id=user_id)
    try:
        result = wa.verify_registration(cred, bytes(row["challenge"]), rp.rp_id(), rp.rp_origins())
    except wa.WebAuthnError as exc:
        raise ApiError(400, "auth.passkey_refused", reason=exc) from None
    if result["credential_id"] != raw_id:
        raise ApiError(400, "auth.cred_id_mismatch")
    return result, row


def _verify_assertion(conn, cred: dict, kind, *, purpose=None, user_id=None):
    """Return (credential row, new counter). One message for every refusal; why it was refused goes to the process log only
    (`docker compose logs app`), so a passkey that keeps being refused can be explained without telling the browser more."""
    fail = ApiError(401 if kind == "login" else 403, "auth.verification_failed")

    def refused(reason: str, *args):
        log.warning("passkey %s refused (%s): " + reason, kind, purpose or "-", *args)
        return fail

    try:
        r = cred["response"]
        raw_id = wa.b64u_decode(cred["rawId"])
        client_data = wa.b64u_decode(r["clientDataJSON"])
    except (KeyError, wa.WebAuthnError, ValueError):
        raise refused("the answer is not a passkey answer") from None
    stored = conn.execute(
        "SELECT id, user_id, public_key, sign_count FROM webauthn_credentials WHERE credential_id = %s",
        (raw_id,),
    ).fetchone()
    # A confirmation must come from one of the signed-in user's own credentials.
    if stored is None:
        raise refused("this passkey is not registered here (removed, or made for an earlier installation); the password manager offered a stale one")
    if user_id is not None and stored["user_id"] != user_id:
        raise refused("this passkey belongs to another person than the one signed in")
    try:
        row = _consume_challenge(conn, client_data, kind, purpose=purpose, user_id=user_id)
    except ApiError:
        raise refused("no open challenge matches it (older than %d s, already used, or asked for another action)", CHALLENGE_TTL) from None
    try:
        count = wa.verify_assertion(cred, bytes(row["challenge"]), rp.rp_id(), rp.rp_origins(),
                                    bytes(stored["public_key"]), stored["sign_count"])
    except wa.WebAuthnError as exc:
        raise refused("the signature did not check out: %s (stored counter %s)", getattr(exc, "detail", exc), stored["sign_count"]) from None
    conn.execute(
        "UPDATE webauthn_credentials SET sign_count = %s, last_used_at = now() WHERE id = %s",
        (count, stored["id"]),
    )
    return stored


def _save_credential(conn, user_id, result, cred, label) -> None:
    transports = cred["response"].get("transports")
    transports = [t for t in transports if isinstance(t, str)] if isinstance(transports, list) else []
    conn.execute(
        "INSERT INTO webauthn_credentials (user_id, credential_id, public_key, sign_count, transports, label) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (user_id, result["credential_id"], result["public_key"], result["sign_count"],
         json.dumps(transports), (label or "Passkey")[:60]),
    )


# --- recovery codes -----------------------------------------------------------

def normalise_code(raw: str) -> str:
    """Strip spaces and dashes, uppercase. Deliberately does NOT map look-alikes."""
    cleaned = re.sub(rf"[\s{re.escape(_DASHES)}]", "", str(raw))
    return cleaned.upper()


def generate_code() -> str:
    raw = "".join(RECOVERY_ALPHABET[b % len(RECOVERY_ALPHABET)] for b in os.urandom(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def _hash_code(salt: bytes, code: str) -> bytes:
    return hashlib.sha256(salt + normalise_code(code).encode()).digest()


def _create_recovery_codes(conn, user_id) -> list[str]:
    conn.execute("DELETE FROM recovery_codes WHERE user_id = %s", (user_id,))
    codes = [generate_code() for _ in range(RECOVERY_CODE_COUNT)]
    for code in codes:
        salt = os.urandom(16)
        conn.execute(
            "INSERT INTO recovery_codes (user_id, salt, code_hash) VALUES (%s, %s, %s)",
            (user_id, salt, _hash_code(salt, code)),
        )
    return codes


# --- routes -------------------------------------------------------------------

@bp.get("/status")
def status():
    with pool().read() as conn:
        onboarded = bool(conn.execute("SELECT EXISTS (SELECT 1 FROM users) AS e").fetchone()["e"])
        user = None
        if g.user_id:
            row = conn.execute("SELECT id, display_name, role, is_owner FROM users WHERE id = %s", (g.user_id,)).fetchone()
            user = ({"id": str(row["id"]), "display_name": row["display_name"], "role": row["role"], "is_owner": row["is_owner"]}
                    if row else None)
        password_login = bool(conn.execute("SELECT EXISTS (SELECT 1 FROM password_credentials WHERE enabled) AS e").fetchone()["e"])
        passkey_login = bool(conn.execute("SELECT EXISTS (SELECT 1 FROM webauthn_credentials) AS e").fetchone()["e"])
        # With one person a password login needs no name; with more the screen asks which of them is signing in.
        several = bool(conn.execute("SELECT count(*) > 1 AS m FROM users").fetchone()["m"])
    return jsonify({"onboarded": onboarded, "authenticated": user is not None, "user": user,
                    "rp_id": rp.rp_id(), "passkey_problem": rp.passkey_problem(), "passkey_login": passkey_login,
                    "password_login": password_login, "login_name_required": several,
                    "ai_images": config().ai_images_enabled})


def _check_setup_code(body: dict) -> None:
    """Whoever reaches the URL first must not be able to claim the app: the code is in `.env`, on the server."""
    setup_limiter.check(request.remote_addr or "?")
    supplied = hashlib.sha256(str(body.get("setup_code", "")).encode()).digest()
    expected = hashlib.sha256(config().setup_code.encode()).digest()
    if not hmac.compare_digest(supplied, expected):
        raise ApiError(403, "auth.bad_setup_code")


def _owner_name(body: dict) -> str:
    display_name = str(body.get("display_name", "")).strip()
    if not 1 <= len(display_name) <= 60:
        raise ApiError(400, "auth.name_required")
    return display_name


def store_password(conn, user_id, password: str) -> None:
    """Give a person a password login (no second factor yet). The caller has checked the policy and that they have none."""
    conn.execute("INSERT INTO password_credentials (user_id, password_hash, enabled) VALUES (%s, %s, true)",
                 (user_id, passwords.hash_password(password)))


@bp.post("/onboarding/options")
def onboarding_options():
    body = json_body()
    _check_setup_code(body)
    display_name = _owner_name(body)
    with pool().connection() as conn:
        if bool(conn.execute("SELECT EXISTS (SELECT 1 FROM users) AS e").fetchone()["e"]):
            raise ApiError(409, "auth.onboarded")
        user_id = uuid.uuid4()
        challenge = _store_challenge(conn, "onboarding",
                                     data={"user_id": str(user_id), "display_name": display_name})
    return jsonify(_registration_options(user_id, display_name, display_name, challenge, []))


@bp.post("/onboarding/verify")
def onboarding_verify():
    body = json_body()
    cred = _credential_payload(body)
    with pool().connection() as conn:
        result, row = _verify_registration(conn, cred, "onboarding")
        # The transaction holds the database's write lock from its first statement: two onboardings at once, one wins.
        if bool(conn.execute("SELECT EXISTS (SELECT 1 FROM users) AS e").fetchone()["e"]):
            raise ApiError(409, "auth.onboarded")
        data = row["data"]
        user_id = uuid.UUID(data["user_id"])
        conn.execute("INSERT INTO users (id, display_name, role, is_owner) VALUES (%s, %s, 'admin', true)",
                     (user_id, data["display_name"]))
        _save_credential(conn, user_id, result, cred, str(body.get("label") or "Eerste passkey"))
        codes = _create_recovery_codes(conn, user_id)
    response = make_response(jsonify({"ok": True, "recovery_codes": codes}))
    issue_session(response, user_id)
    return response


@bp.post("/onboarding/password")
def onboarding_password():
    """The owner's way in when no passkey can work on the address in use: a name and a password, guarded by the same setup code.
    Two-step verification can be added afterwards (Settings); the recovery codes are the way back in."""
    body = json_body()
    _check_setup_code(body)
    display_name = _owner_name(body)
    password = str(body.get("password", ""))
    try:
        passwords.check_policy(password, display_name)
    except ValueError as exc:
        raise ApiError(400, exc) from None
    with pool().connection() as conn:
        # The transaction holds the database's write lock from its first statement: two onboardings at once, one wins.
        if bool(conn.execute("SELECT EXISTS (SELECT 1 FROM users) AS e").fetchone()["e"]):
            raise ApiError(409, "auth.onboarded")
        user_id = uuid.uuid4()
        conn.execute("INSERT INTO users (id, display_name, role, is_owner) VALUES (%s, %s, 'admin', true)", (user_id, display_name))
        store_password(conn, user_id, password)
        codes = _create_recovery_codes(conn, user_id)
    response = make_response(jsonify({"ok": True, "recovery_codes": codes}))
    issue_session(response, user_id)
    return response


@bp.post("/login/options")
def login_options():
    # Naming every stored credential lets a passkey that is not discoverable sign in too (a credential id is no secret);
    # with none registered yet the list is empty and the browser looks itself.
    with pool().connection() as conn:
        creds = [r["credential_id"] for r in conn.execute(
            "SELECT credential_id FROM webauthn_credentials").fetchall()]
        challenge = _store_challenge(conn, "login")
    return jsonify({
        "challenge": wa.b64u_encode(challenge), "rpId": rp.rp_id(),
        "userVerification": "preferred", "timeout": 120000,
        "allowCredentials": [{"type": "public-key", "id": wa.b64u_encode(bytes(c))} for c in creds],
    })


@bp.post("/login/verify")
def login_verify():
    cred = _credential_payload(json_body())
    with pool().connection() as conn:
        stored = _verify_assertion(conn, cred, "login")
    response = make_response(jsonify({"ok": True}))
    issue_session(response, stored["user_id"])
    return response


@bp.post("/logout")
def logout():
    response = make_response(jsonify({"ok": True}))
    response.delete_cookie(COOKIE, path="/")
    return response


@bp.post("/recovery/redeem")
def recovery_redeem():
    code = json_body().get("code", "")
    refusal = ApiError(401, "auth.bad_recovery")  # same text for every rejection
    if not normalise_code(code):
        raise refusal
    with pool().connection() as conn:
        rows = conn.execute(
            "SELECT id, user_id, salt, code_hash FROM recovery_codes WHERE used_at IS NULL"
        ).fetchall()
        match = None
        for row in rows:
            if hmac.compare_digest(bytes(row["code_hash"]), _hash_code(bytes(row["salt"]), code)):
                match = row
        if match is None:
            raise refusal
        # Consume first, so a code cannot be retried after any later failure.
        used = conn.execute(
            "UPDATE recovery_codes SET used_at = now() WHERE id = %s AND used_at IS NULL RETURNING user_id",
            (match["id"],),
        ).fetchone()
        if used is None:
            raise refusal
    response = make_response(jsonify({"ok": True}))
    issue_session(response, used["user_id"])
    return response


@bp.get("/credentials")
@login_required
def list_credentials():
    with pool().read() as conn:
        rows = conn.execute(
            "SELECT id, label, created_at, last_used_at FROM webauthn_credentials "
            "WHERE user_id = %s ORDER BY created_at", (g.user_id,)).fetchall()
        remaining = conn.execute(
            "SELECT count(*) AS n FROM recovery_codes WHERE user_id = %s AND used_at IS NULL",
            (g.user_id,)).fetchone()["n"]
    return jsonify({
        "credentials": [{"id": str(r["id"]), "label": r["label"], "created_at": r["created_at"].isoformat(),
                         "last_used_at": r["last_used_at"].isoformat() if r["last_used_at"] else None}
                        for r in rows],
        "recovery_codes_remaining": remaining,
    })


@bp.post("/credentials/options")
@login_required
def add_credential_options():
    with pool().connection() as conn:
        user = conn.execute("SELECT display_name FROM users WHERE id = %s", (g.user_id,)).fetchone()
        existing = [r["credential_id"] for r in conn.execute(
            "SELECT credential_id FROM webauthn_credentials WHERE user_id = %s", (g.user_id,)).fetchall()]
        challenge = _store_challenge(conn, "register", user_id=g.user_id)
    return jsonify(_registration_options(g.user_id, user["display_name"], user["display_name"],
                                         challenge, existing))


@bp.post("/credentials/verify")
@login_required
def add_credential_verify():
    body = json_body()
    cred = _credential_payload(body)
    with pool().connection() as conn:
        result, _ = _verify_registration(conn, cred, "register", user_id=g.user_id)
        _save_credential(conn, g.user_id, result, cred, str(body.get("label") or "Passkey"))
    return jsonify({"ok": True})


def _purpose(action: str, target: str | None) -> str:
    """Composed server-side from the thing acted on; never taken from the request."""
    if action == "delete-credential" and target:
        return f"credential:{target}:delete"
    if action == "regenerate-recovery":
        return "recovery:regenerate"
    if action == "factory-reset":
        return "system:reset"
    if action in ("password-disable", "password-change", "password-backup-codes", "password-totp-disable"):
        return f"password:{action.split('-', 1)[1]}"
    if action in ("user-promote", "user-reset") and target:       # bound to the person it is done to
        return f"user:{target}:{action.split('-', 1)[1]}"
    if action == "backup-delete" and isinstance(target, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", target):   # bound to the one backup it removes
        return f"backup:{target}:delete"
    # What lets another application in, or tells one what happens here: making one, and (bound to that one) taking it away or giving it a new key.
    if action in ("api-key-create", "webhook-create"):
        return f"{action.rsplit('-', 1)[0]}:create"
    if action in ("api-key-revoke", "webhook-delete", "webhook-rotate") and isinstance(target, str) and re.fullmatch(r"[0-9a-f-]{36}", target):
        return f"{action.rsplit('-', 1)[0]}:{target}:{action.rsplit('-', 1)[1]}"
    raise ApiError(400, "auth.unknown_action")


@bp.post("/stepup/options")
@login_required
def stepup_options():
    body = json_body()
    purpose = _purpose(str(body.get("action", "")), body.get("target"))
    # No credential list: the browser (and a password manager such as Enpass) finds the passkey itself, as
    # it does at login. `_verify_assertion` only accepts one of this user's own credentials, so nothing is lost.
    with pool().connection() as conn:
        challenge = _store_challenge(conn, "confirm", purpose=purpose, user_id=g.user_id)
    return jsonify({
        "challenge": wa.b64u_encode(challenge), "rpId": rp.rp_id(),
        "userVerification": "preferred", "timeout": 120000, "allowCredentials": [],
    })


@bp.delete("/credentials/<credential_id>")
@login_required
def delete_credential(credential_id):
    try:
        target = str(uuid.UUID(credential_id))
    except ValueError:
        raise ApiError(404, "auth.passkey_not_found") from None
    cred = _credential_payload(json_body())
    with pool().connection() as conn:
        _verify_assertion(conn, cred, "confirm", purpose=_purpose("delete-credential", target),
                          user_id=g.user_id)
        count = conn.execute("SELECT count(*) AS n FROM webauthn_credentials WHERE user_id = %s",
                             (g.user_id,)).fetchone()["n"]
        if count <= 1 and not conn.execute("SELECT 1 FROM password_credentials WHERE user_id = %s AND enabled", (g.user_id,)).fetchone():
            raise ApiError(409, "auth.last_passkey")                # the last way in; with a password there is another
        deleted = conn.execute("DELETE FROM webauthn_credentials WHERE id = %s AND user_id = %s",
                               (target, g.user_id)).rowcount
        if not deleted:
            raise ApiError(404, "auth.passkey_not_found")
    return jsonify({"ok": True})


@bp.post("/recovery/regenerate")
@login_required
def recovery_regenerate():
    from .password_api import _confirm                          # a person without a passkey confirms with their password
    _confirm(json_body(), "regenerate-recovery")
    with pool().connection() as conn:
        codes = _create_recovery_codes(conn, g.user_id)
    return jsonify({"recovery_codes": codes})
