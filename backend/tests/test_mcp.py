"""The MCP server: how an AI app gets permission (OAuth 2.1), what its tools do, and what they can never do."""
import base64
import hashlib
import io
import json
import re
import secrets
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from app import mcp_fetch, mcp_server, mcp_tools
from app.mcp_bridge import ToolError
from tests import printfiles
from tests.conftest import ORIGIN
from tests.test_auth_api import H, onboard, post

RESOURCE = f"{ORIGIN}/mcp"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
GCODE = b"""; HEADER_BLOCK_START
; total estimated time: 1h 30m
; total filament weight [g] : 20.5,4.5
; HEADER_BLOCK_END
; CONFIG_BLOCK_START
; filament_type = PLA;PETG
; filament_colour = #000000;#FF0000
; CONFIG_BLOCK_END
G1 X1 Y1 E1
"""


def pkce():
    verifier = secrets.token_urlsafe(40)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def register(app, **over):
    metadata = {"client_name": "Claude", "redirect_uris": [CALLBACK], "token_endpoint_auth_method": "none", **over}
    return app.test_client().post("/oauth/register", json=metadata)


def ask(client_id, challenge, **over):
    return {"response_type": "code", "client_id": client_id, "redirect_uri": CALLBACK, "code_challenge": challenge, "code_challenge_method": "S256",
            "state": "abc", "resource": RESOURCE, **over}


def consent(client, params, decision="allow"):
    page = client.get("/oauth/authorize?" + urlencode(params), base_url=ORIGIN)
    assert page.status_code == 200, page.get_data(as_text=True)
    signed = re.search(r'name="request" value="([^"]+)"', page.get_data(as_text=True)).group(1)
    return page, client.post("/oauth/authorize", data={"request": signed, "decision": decision}, headers=H, base_url=ORIGIN)


def connect(app, client):
    """A registered app that the signed-in person allowed; returns (client_id, token response)."""
    client_id = register(app).get_json()["client_id"]
    verifier, challenge = pkce()
    _, answer = consent(client, ask(client_id, challenge))
    code = parse_qs(urlsplit(answer.headers["Location"]).query)["code"][0]
    tokens = app.test_client().post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "client_id": client_id,
                                                          "redirect_uri": CALLBACK, "code_verifier": verifier, "resource": RESOURCE})
    assert tokens.status_code == 200, tokens.get_json()
    return client_id, tokens.get_json()


class Assistant:
    """An AI app with a token: no cookie, no Origin."""

    def __init__(self, app, token):
        self.client, self.token, self.n = app.test_client(), token, 0

    def send(self, method, params=None, **kwargs):
        self.n += 1
        return self.client.post("/mcp", json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}},
                                headers={"Authorization": f"Bearer {self.token}"}, **kwargs)

    def call(self, tool, /, **arguments):
        reply = self.send("tools/call", {"name": tool, "arguments": arguments}).get_json()["result"]
        text = reply["content"][0]["text"]
        assert not reply["isError"], f"{tool}: {text}"
        return json.loads(text)

    def fails(self, tool, /, **arguments) -> str:
        reply = self.send("tools/call", {"name": tool, "arguments": arguments}).get_json()["result"]
        assert reply["isError"], reply
        return reply["content"][0]["text"]


@pytest.fixture
def owner(client):
    onboard(client)
    assert client.put("/api/preferences", json={"language": "en"}, headers=H).status_code == 200
    return client


@pytest.fixture
def assistant(app, owner):
    return Assistant(app, connect(app, owner)[1]["access_token"])


# --- discovery and permission ------------------------------------------------------------------------------

def test_without_a_token_the_app_is_told_where_to_get_one(app, owner):
    for sent in ({}, {"Authorization": "Bearer nonsense"}):
        reply = app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=sent)
        assert reply.status_code == 401
        assert f'resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource"' in reply.headers["WWW-Authenticate"]
        assert ('error="invalid_token"' in reply.headers["WWW-Authenticate"]) == bool(sent)
    assert owner.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=H).status_code == 401          # never the cookie
    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
        found = app.test_client().get(path).get_json()
        assert found["resource"] == RESOURCE and found["authorization_servers"] == [ORIGIN]
    server = app.test_client().get("/.well-known/oauth-authorization-server")
    assert server.get_json()["code_challenge_methods_supported"] == ["S256"] and server.get_json()["issuer"] == ORIGIN
    assert server.headers["Access-Control-Allow-Origin"] == "*"
    assert "Access-Control-Allow-Origin" not in owner.get("/api/preferences").headers
    assert app.test_client().options("/mcp", headers={"Origin": "https://claude.ai"}).status_code in (200, 204)


def test_the_consent_page_asks_and_sends_the_code_back(app, owner):
    client_id = register(app).get_json()["client_id"]
    _, challenge = pkce()
    page, answer = consent(owner, ask(client_id, challenge))
    assert "Claude" in page.get_data(as_text=True) and "Helmer" in page.get_data(as_text=True)
    assert "form-action 'self' https://claude.ai;" in page.headers["Content-Security-Policy"]
    assert page.headers["Referrer-Policy"] == "same-origin" and page.headers["X-Frame-Options"] == "DENY"
    back = parse_qs(urlsplit(answer.headers["Location"]).query)
    assert answer.status_code == 302 and back["state"] == ["abc"] and back["iss"] == [ORIGIN] and back["code"]
    _, denied = consent(owner, ask(client_id, challenge), "deny")
    assert parse_qs(urlsplit(denied.headers["Location"]).query)["error"] == ["access_denied"]


def test_without_a_session_the_app_page_comes_first(app):
    client_id = register(app).get_json()["client_id"]
    _, challenge = pkce()
    reply = app.test_client().get("/oauth/authorize?" + urlencode(ask(client_id, challenge)), base_url=ORIGIN)
    assert reply.status_code == 302
    back = parse_qs(urlsplit(reply.headers["Location"]).query)["next"][0]
    assert back.startswith("/oauth/authorize?") and client_id in back


def test_what_is_refused(app, owner):
    client_id = register(app).get_json()["client_id"]
    _, challenge = pkce()
    # an unknown app or address gets a page, never a redirect
    for params in (ask("ppc_nobody", challenge), ask(client_id, challenge, redirect_uri="https://evil.example/cb")):
        reply = owner.get("/oauth/authorize?" + urlencode(params), base_url=ORIGIN)
        assert reply.status_code == 400 and "Location" not in reply.headers
    for params in (ask(client_id, challenge, code_challenge_method="plain"), ask(client_id, challenge, resource="https://other.example/mcp")):
        reply = owner.get("/oauth/authorize?" + urlencode(params), base_url=ORIGIN)
        assert "error=" in reply.headers["Location"] and "code=" not in reply.headers["Location"]
    page = owner.get("/oauth/authorize?" + urlencode(ask(client_id, challenge)), base_url=ORIGIN).get_data(as_text=True)
    signed = re.search(r'name="request" value="([^"]+)"', page).group(1)
    foreign = owner.post("/oauth/authorize", data={"request": signed, "decision": "allow"}, headers={"Origin": "https://evil.example"}, base_url=ORIGIN)
    assert foreign.status_code == 403
    assert app.test_client().post("/oauth/authorize", data={"request": signed, "decision": "allow"}, base_url=ORIGIN).status_code == 401
    assert register(app, redirect_uris=["http://evil.example/cb"]).status_code == 400


def test_a_code_works_once_and_only_with_its_verifier(app, owner):
    client_id = register(app).get_json()["client_id"]
    verifier, challenge = pkce()
    _, answer = consent(owner, ask(client_id, challenge))
    code = parse_qs(urlsplit(answer.headers["Location"]).query)["code"][0]
    body = {"grant_type": "authorization_code", "code": code, "client_id": client_id, "redirect_uri": CALLBACK, "code_verifier": verifier}
    assert app.test_client().post("/oauth/token", data={**body, "code_verifier": "x" * 50}).get_json()["error"] == "invalid_grant"
    _, answer = consent(owner, ask(client_id, challenge))
    body["code"] = parse_qs(urlsplit(answer.headers["Location"]).query)["code"][0]
    first = app.test_client().post("/oauth/token", data=body)
    assert first.status_code == 200 and first.headers["Cache-Control"] == "no-store"
    token = first.get_json()["access_token"]
    assert app.test_client().post("/oauth/token", data=body).get_json()["error"] == "invalid_grant"
    assert Assistant(app, token).send("ping").status_code == 401                 # a code used twice takes its tokens with it


def test_refresh_rotates_and_a_stolen_one_ends_the_connection(app, owner):
    client_id, first = connect(app, owner)
    body = {"grant_type": "refresh_token", "refresh_token": first["refresh_token"], "client_id": client_id}
    second = app.test_client().post("/oauth/token", data=body).get_json()
    assert Assistant(app, second["access_token"]).send("ping").status_code == 200
    assert app.test_client().post("/oauth/token", data=body).get_json()["error"] == "invalid_grant"
    assert Assistant(app, second["access_token"]).send("ping").status_code == 401


def test_a_person_sees_and_withdraws_the_apps(app, owner):
    client_id, tokens = connect(app, owner)
    status = owner.get("/api/mcp").get_json()
    assert status["url"] == RESOURCE and status["enabled"] and [a["client_id"] for a in status["apps"]] == [client_id]
    assert {t["name"] for t in status["tools"]} == set(mcp_tools.TOOLS) and all("mcp.tool" not in t["title"] for t in status["tools"])
    assert owner.delete(f"/api/mcp/apps/{client_id}", headers=H).status_code == 200
    assert Assistant(app, tokens["access_token"]).send("ping").status_code == 401
    assert owner.get("/api/mcp").get_json()["apps"] == []


def test_the_administrator_switches_it_off(app, owner):
    assistant = Assistant(app, connect(app, owner)[1]["access_token"])
    assert owner.put("/api/mcp/settings", json={"enabled": False}, headers=H).status_code == 200
    assert assistant.send("ping").status_code == 404 and register(app).status_code == 404
    assert app.test_client().get("/.well-known/oauth-authorization-server").status_code == 404
    assert owner.put("/api/mcp/settings", json={"enabled": True, "public_url": "https://prints.example.com/"}, headers=H).status_code == 200
    assert owner.get("/api/mcp").get_json()["url"] == "https://prints.example.com/mcp"
    assert owner.put("/api/mcp/settings", json={"public_url": "https://x.example/path"}, headers=H).status_code == 400


def test_a_client_made_by_hand_signs_in_with_its_secret(app, owner):
    made = owner.post("/api/mcp/clients", json={"name": "Copilot Studio"}, headers=H).get_json()
    callback = "https://global.consent.azure-apim.net/redirect/abc"
    assert owner.put(f"/api/mcp/clients/{made['client_id']}", json={"redirect_uri": callback}, headers=H).status_code == 200
    page = owner.get("/oauth/authorize?" + urlencode({"response_type": "code", "client_id": made["client_id"], "redirect_uri": callback, "state": "s"}),
                     base_url=ORIGIN).get_data(as_text=True)                                      # no PKCE: this client proves itself with its secret
    signed = re.search(r'name="request" value="([^"]+)"', page).group(1)
    answer = owner.post("/oauth/authorize", data={"request": signed, "decision": "allow"}, headers=H, base_url=ORIGIN)
    code = parse_qs(urlsplit(answer.headers["Location"]).query)["code"][0]
    body = {"grant_type": "authorization_code", "code": code, "redirect_uri": callback}
    assert app.test_client().post("/oauth/token", data={**body, "client_id": made["client_id"], "client_secret": "wrong"}).status_code == 401
    basic = base64.b64encode(f"{made['client_id']}:{made['client_secret']}".encode()).decode()
    tokens = app.test_client().post("/oauth/token", data=body, headers={"Authorization": f"Basic {basic}"})
    assert tokens.status_code == 200, tokens.get_json()
    assert owner.get("/api/mcp/clients").get_json()[0]["client_id"] == made["client_id"]
    assert owner.delete(f"/api/mcp/clients/{made['client_id']}", headers=H).status_code == 200
    assert Assistant(app, tokens.get_json()["access_token"]).send("ping").status_code == 401


# --- the protocol ------------------------------------------------------------------------------------------

def test_the_protocol(assistant):
    started = assistant.send("initialize", {"protocolVersion": "2025-06-18"}).get_json()["result"]
    assert started["protocolVersion"] == "2025-06-18" and started["capabilities"] == {"tools": {}}
    assert assistant.send("initialize", {"protocolVersion": "1999-01-01"}).get_json()["result"]["protocolVersion"] == mcp_server.LATEST_PROTOCOL
    head = {"Authorization": f"Bearer {assistant.token}"}
    assert assistant.client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=head).status_code == 202
    assert assistant.client.get("/mcp", headers=head).status_code == 405
    assert assistant.client.post("/mcp", data="{", headers=head).get_json()["error"]["code"] == -32700
    assert assistant.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={**head, "Mcp-Protocol-Version": "1999-01-01"}).status_code == 400
    batch = assistant.client.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/x"}], headers=head)
    assert batch.get_json() == [{"jsonrpc": "2.0", "id": 1, "result": {}}]
    assert assistant.send("nope").get_json()["error"]["code"] == -32601
    assert "no field 'extra'" in assistant.fails("list_models", extra=1)
    assert "needs: customer" in assistant.fails("get_customer")


def test_no_tool_deletes_invoices_or_touches_settings(assistant):
    """The ceiling. A new tool that writes has to be added here, on purpose."""
    tools = assistant.send("tools/list").get_json()["result"]["tools"]
    writes = {t["name"] for t in tools if not t["annotations"]["readOnlyHint"]}
    assert writes == {"upload_print_file", "create_upload_link", "create_model", "update_model", "set_listing", "add_listing_photo",
                      "create_customer", "update_customer", "create_order", "update_order"}
    assert not [t["name"] for t in tools if re.search("delete|remove|invoice|user|backup|setting", t["name"])]
    assert all(t["securitySchemes"] and t["inputSchema"]["additionalProperties"] is False for t in tools)
    source = (mcp_tools.__file__ and open(mcp_tools.__file__, encoding="utf-8").read())
    assert '"DELETE"' not in source and "/invoice\"" not in source


# --- the tools ---------------------------------------------------------------------------------------------

def test_from_a_gcode_to_a_model_an_advertisement_and_an_order(assistant, owner):
    spool = {"brand": "Bambu Lab", "material": "PLA", "product_type": "PLA Basic", "colour": "Black", "colour_hex": "#000000", "roll_weight_g": 1000,
             "price": 20, "remaining_g": 800}
    assert owner.post("/api/spools", json=spool, headers=H).status_code == 201
    assert owner.post("/api/printers", json={"name": "X1C", "purchase_price": 1000, "lifetime_hours": 5000, "power_kw": 0.2}, headers=H).status_code == 201
    assert owner.post("/api/accessories", json={"name": "LED lamp", "price": 2.5, "unit": "stuks", "stock": 10}, headers=H).status_code == 201

    stock = assistant.call("get_filament_stock", colour="zwart", material="pla")
    assert stock["total"] == 1 and float(stock["total_remaining_g"]) == 800
    assert assistant.call("get_filament_stock", colour="rood")["total"] == 0

    uploaded = assistant.call("upload_print_file", filename="vaas.gcode", content_text=GCODE.decode())
    assert uploaded["filename"] == "vaas.gcode.3mf" and uploaded["plates"][0]["hours"] == 1.5
    assert [(f["type"], f["grams"]) for f in uploaded["plates"][0]["filaments"]] == [("PLA", 20.5), ("PETG", 4.5)]

    made = assistant.call("create_model", name="Vaas", file_ids=[uploaded["id"]], margin_pct=50, items=[{"kind": "accessory", "item": "led", "quantity": 1}])
    assert made["filament"][0]["label"] == "Bambu Lab PLA Basic Black" and made["filament"][0]["price_per_kg"] == "20.0"
    assert "no matching roll" in made["attention"][0]
    model = assistant.call("get_model", model=str(made["number"]))
    assert model["calculation"]["print"]["depreciation"][0]["hours"] == "2" and model["files"][0]["id"] == uploaded["id"]
    changed = assistant.call("update_model", model=made["id"], margin_pct=100)
    assert float(changed["totals"]["sell_price_incl_vat"]) > float(made["totals"]["sell_price_incl_vat"])
    assert len(assistant.call("get_model", model=made["id"])["files"]) == 1

    listing = assistant.call("set_listing", model=made["id"], title="Mooie vaas", description="Met lamp")
    assert listing["listing"]["title"] == "Mooie vaas"
    assert assistant.call("set_listing", model=made["id"], price=25)["listing"]["description"] == "Met lamp"

    customer = assistant.call("create_customer", name="Jan de Vries", city="Utrecht")
    assert assistant.call("update_customer", customer=customer["number"], email="jan@example.nl")["city"] == "Utrecht"
    assert assistant.call("list_customers", query="vries")["total"] == 1

    order = assistant.call("create_order", customer=customer["id"], subject="Vaas", lines=[{"model": made["id"], "quantity": 2},
                                                                                         {"description": "Verzenden", "unit_price": 6.95}])
    assert [line["quantity"] for line in order["lines"]] == [2, 2, 1] and order["lines"][1]["optional"]
    assert assistant.call("update_order", order=str(order["number"]), status="in_behandeling")["status"] == "in_behandeling"
    longer = assistant.call("update_order", order=order["id"], change_lines=[{"line": 3, "quantity": 2}], add_lines=[{"accessory": "LED lamp"}], notes="spoed")
    assert len(longer["lines"]) == 4 and longer["lines"][2]["quantity"] == 2 and longer["lines"][0]["quantity"] == 2 and longer["notes"] == "spoed"
    assert assistant.call("list_orders", status="in_behandeling")["total"] == 1
    assert "no line 9" in assistant.fails("update_order", order=order["id"], change_lines=[{"line": 9, "quantity": 1}])


def test_an_stl_is_priced_on_an_estimate_and_the_rest_reads(assistant):
    uploaded = assistant.call("upload_print_file", filename="cube.stl", content_base64=base64.b64encode(printfiles.stl_binary()).decode())
    assert assistant.call("get_print_file", file_id=uploaded["id"])["estimate"]["grams"] > 0
    made = assistant.call("create_model", name="Kubus", file_ids=[uploaded["id"]], print_hours=1,
                          filament=[{"material": "PLA", "grams": 2, "price_per_kg": 25}])
    assert made["totals"]["cost_price"] != "0.00"
    assert assistant.call("list_models", query="kub")["total"] == 1
    assert assistant.call("get_price_sources")["printers"] == []
    assert "No live connection" in assistant.call("get_printer_status")["note"]


def test_a_large_file_goes_through_a_one_time_link(app, assistant):
    link = assistant.call("create_upload_link")
    path = urlsplit(link["url"]).path
    browser = app.test_client()
    assert 'type="file"' in browser.get(path, headers={"Accept": "text/html"}).get_data(as_text=True)
    assert assistant.call("get_upload", upload_id=link["upload_id"])["state"] == "waiting"
    sent = browser.post(path, data={"file": (io.BytesIO(printfiles.stl_binary()), "cube.stl")}, content_type="multipart/form-data")
    assert sent.status_code == 200, sent.get_json()
    done = assistant.call("get_upload", upload_id=link["upload_id"])
    assert done["state"] == "done" and done["result"]["file_id"] == sent.get_json()["file_id"]
    assert browser.get(path).status_code == 404


def test_downloads_are_only_from_public_https():
    for url in ("http://example.com/a.stl", "https://127.0.0.1/a.stl", "https://10.0.0.5/a.stl", "https://[::1]/a.stl", "file:///etc/passwd"):
        with pytest.raises(ToolError):
            mcp_fetch.fetch(url, 1000)


def test_a_browser_based_assistant_may_call_the_cookieless_endpoints(app, owner):
    elsewhere = {"Origin": "https://inspector.example"}
    assert app.test_client().post("/oauth/register", json={"client_name": "x", "redirect_uris": [CALLBACK]}, headers=elsewhere).status_code == 201
    token = connect(app, owner)[1]["access_token"]
    reply = app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={**elsewhere, "Authorization": f"Bearer {token}"})
    assert reply.status_code == 200 and reply.headers["Access-Control-Allow-Origin"] == "*"


def test_a_question_put_to_one_account_cannot_be_answered_by_another(app, owner):
    from app import mcp_http
    client_id = register(app).get_json()["client_id"]
    with app.app_context():
        signed = mcp_http._signer().dumps({"client_id": client_id, "user_id": "00000000-0000-0000-0000-000000000001", "redirect_uri": CALLBACK,
                                           "state": "", "code_challenge": pkce()[1], "resource": RESOURCE})
    reply = owner.post("/oauth/authorize", data={"request": signed, "decision": "allow"}, headers=H, base_url=ORIGIN)
    assert reply.status_code == 403 and "Location" not in reply.headers
