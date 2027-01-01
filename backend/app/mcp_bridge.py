"""A tool of the MCP server does its work by calling the app's own API handlers in the name of the person who gave permission.

Not over the network: the request is made and dispatched inside the process, so the checks, the validation, the calculations, the stock bookings and the
webhooks are the very same code as for the screens, and an assistant can never do more than that person can. The person is named in the WSGI environment
under `ACTOR`, a key no request from outside can set (every header arrives as `HTTP_...`)."""
import io

from flask import current_app

ACTOR = "printpricing.mcp_actor"


class ToolError(Exception):
    """An error the assistant may read: it comes back as a result with `isError`, never as a protocol error."""


def call(user_id, method: str, path: str, *, body=None, query=None, upload=None, language="nl"):
    """The JSON the handler answered. `upload`: (filename, bytes) sent as the form field `file`. A refusal is raised as `ToolError` with its words."""
    app = current_app._get_current_object()
    kwargs = {"method": method, "headers": {"X-Lang": language}, "environ_overrides": {ACTOR: str(user_id)}}
    if query:
        kwargs["query_string"] = query
    if upload is not None:
        kwargs["data"] = {"file": (io.BytesIO(upload[1]), upload[0])}
        kwargs["content_type"] = "multipart/form-data"
    elif body is not None:
        kwargs["json"] = body
    with app.app_context():                         # an app context of its own: `g` of the outer request is not shared
        with app.test_request_context(path, **kwargs):
            response = app.full_dispatch_request()
            data = response.get_json(silent=True)
            status = response.status_code
    if status >= 400:
        message = data.get("error") if isinstance(data, dict) else None
        raise ToolError(message or f"The app refused this ({status}).")
    return data
