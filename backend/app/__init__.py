"""3D Print Pricing: Flask application factory."""
import os
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from . import about, access, ai_images, api, api_keys, auth, auto_backup, backup, bambu_catalog, bambu_cloud, bambu_live, customers, filament_groups, filament_library, files, haspelsync, invoice_logo, invites, invoice_template, labels, listings, mcp_http, orders, packaging_images, password_api, printdone, printplan, public_api, push, push_api, relying_party, reports, sources, spool_labels, spoolman, spoolmandb, system, updates, users, webhooks, whatsnew
from .config import Config, build_channel, load_config
from .db import make_pool
from .http import KEEP_FOREVER, ApiError, compressed, error_response
from .i18n import tr
from .static_files import REVALIDATE, Assets, Build

def _read_version() -> str:
    # /app/VERSION in the container, the repository root in a checkout.
    for parent in Path(__file__).resolve().parents[1:3]:
        if (parent / "VERSION").exists():
            return (parent / "VERSION").read_text().strip()
    return "dev"


VERSION = _read_version()


def _commit() -> str:
    """Short commit this image was built from (build arg GIT_COMMIT); "dev" for local runs."""
    return (os.environ.get("APP_COMMIT") or "dev")[:7]


def create_app(config: Config | None = None, pool=None) -> Flask:
    cfg = config or load_config()
    app = Flask(__name__, static_folder=None)
    app.config["APP_CONFIG"] = cfg
    app.config["MAX_CONTENT_LENGTH"] = (cfg.max_upload_mb + 1) * 1024 * 1024
    hops = int(os.environ.get("PROXY_HOPS", "0"))
    if hops:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)
    app.extensions["pool"] = pool or make_pool(cfg.database_path)

    @app.before_request
    def _guard():
        auth.load_session()
        access.check(request.path, request.method)         # the routes only an administrator may call (access.py)
        # State-changing calls must come from our own origin. Together with the
        # SameSite=Strict cookie this is the CSRF defence.
        if request.method not in ("GET", "HEAD", "OPTIONS") and not mcp_http.cookieless(request.path):
            origin = request.headers.get("Origin")
            if origin and not relying_party.origin_allowed(origin):
                raise ApiError(403, "err.origin")

    @app.after_request
    def _headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        # The camera is the barcode scanner (frontend/js/scanner.js), for this origin only; `camera=()` made Chrome refuse it.
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if request.path.startswith("/api/"):
            # Nothing the API says may be kept (prices must be live), except an answer that can never change and says so itself (http.keep_forever).
            kept = getattr(g, "keep_forever", False) and response.status_code in (200, 304)
            response.headers["Cache-Control"] = KEEP_FOREVER if kept else "no-store"
            return compressed(response)
        return response

    app.register_blueprint(auth.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(backup.bp)
    app.register_blueprint(auto_backup.bp)
    app.register_blueprint(files.bp)
    app.register_blueprint(filament_library.bp)
    app.register_blueprint(filament_groups.bp)
    app.register_blueprint(bambu_catalog.bp)
    app.register_blueprint(customers.bp)
    app.register_blueprint(orders.bp)
    app.register_blueprint(printplan.bp)
    app.register_blueprint(reports.bp)
    app.register_blueprint(invoice_template.bp)
    app.register_blueprint(invoice_logo.bp)
    app.register_blueprint(labels.bp)
    app.register_blueprint(packaging_images.bp)
    app.register_blueprint(listings.bp)
    app.register_blueprint(push_api.bp)
    app.register_blueprint(password_api.bp)
    app.register_blueprint(ai_images.bp)
    app.register_blueprint(spool_labels.bp)
    app.register_blueprint(spoolman.bp)
    app.register_blueprint(spoolmandb.bp)
    app.register_blueprint(haspelsync.bp)
    app.register_blueprint(bambu_cloud.bp)
    app.register_blueprint(bambu_live.bp)
    app.register_blueprint(sources.bp)
    app.register_blueprint(system.bp)
    app.register_blueprint(updates.bp)
    app.register_blueprint(whatsnew.bp)
    app.register_blueprint(about.bp)
    app.register_blueprint(users.bp)
    app.register_blueprint(invites.bp)
    app.register_blueprint(api_keys.bp)
    app.register_blueprint(webhooks.bp)
    app.register_blueprint(public_api.bp)
    app.register_blueprint(mcp_http.bp)
    app.extensions["update_checker"] = updates.Checker(VERSION, enabled=cfg.update_check)
    app.register_error_handler(ApiError, error_response)

    if cfg.push_configured and not app.testing and os.environ.get("PUSH_WORKER", "on") != "off":
        push.start_outbox_worker(app)          # delivers notifications held back by quiet hours
        printdone.start_worker(app)            # tells a person when a print is finished (printdone.py), when they asked for it
    if webhooks.worker_wanted(app):
        webhooks.start_worker(app)             # tells other applications what happened (webhooks.py)
    if not app.testing and os.environ.get("AUTO_BACKUP_WORKER", "on") != "off":
        auto_backup.start_worker(app)          # a backup of everything every 12 hours, the newest 14 kept (auto_backup.py)

    @app.errorhandler(404)
    def _not_found(_):
        if request.path.startswith("/api/"):
            return jsonify({"error": tr("err.not_found")}), 404
        return _spa()

    @app.errorhandler(413)
    def _too_large(_):
        return jsonify({"error": tr("err.too_large", mb=cfg.max_upload_mb)}), 413

    @app.errorhandler(405)
    def _method(_):
        return jsonify({"error": tr("err.method")}), 405

    @app.errorhandler(Exception)
    def _unexpected(exc):
        from werkzeug.exceptions import HTTPException
        if isinstance(exc, HTTPException):
            return jsonify({"error": exc.description}), exc.code
        app.logger.exception("Unhandled error")
        return jsonify({"error": tr("err.server")}), 500

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "version": VERSION, "commit": _commit()})

    @app.get("/readyz")
    def readyz():
        try:
            with app.extensions["pool"].read() as conn:
                conn.execute("SELECT 1")
        except Exception:
            return jsonify({"status": "database unavailable"}), 503
        return jsonify({"status": "ready", "version": VERSION, "commit": _commit()})

    @app.get("/api/version")
    def version():
        return jsonify({"version": VERSION, "commit": _commit(), "channel": build_channel()})

    assets = Assets(cfg.static_dir)

    def _build() -> Build:
        return Build(VERSION, _commit(), build_channel())

    def _spa():
        return assets.index(_build())

    @app.get("/sw.js")
    def service_worker():
        """The worker file carries the release (static_files.stamped), and is checked with the server every time: it is how a browser notices one."""
        response = assets.respond(assets.text("sw.js", _build()), REVALIDATE)
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    # Where browsers and iOS look when a page does not say: real images, never the app's HTML page.
    root_icons = {"apple-touch-icon.png": "icons/apple-touch-icon.png", "apple-touch-icon-precomposed.png": "icons/apple-touch-icon.png",
                  "favicon.ico": "icons/favicon-32.png"}
    asset_types = (".png", ".ico", ".svg", ".jpg", ".jpeg", ".gif", ".webp", ".js", ".css", ".json", ".map", ".txt", ".woff", ".woff2",
                   ".webmanifest")

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def static_files(path):
        if path.startswith("api/"):
            return jsonify({"error": tr("err.not_found")}), 404
        if path in root_icons and (Path(cfg.static_dir) / root_icons[path]).is_file():
            return send_from_directory(cfg.static_dir, root_icons[path], max_age=0)
        if path != "index.html" and assets.path(path):
            return assets.file(path, _build())        # stamped, compressed and cached as static_files.py says
        if path.lower().endswith(asset_types):
            return jsonify({"error": tr("err.not_found")}), 404        # a missing file is missing, not the app's HTML page
        return _spa()

    return app
