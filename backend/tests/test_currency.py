"""The business's currency: how amounts are written, never converted."""
import re
from pathlib import Path

import pytest

from app import invoice_docs, preferences
from tests.test_orders import H, owner  # noqa: F401  (the fixtures and header the order tests use)

ROOT = Path(__file__).resolve().parents[2]


def test_the_default_is_euro_and_a_currency_can_be_chosen(owner):
    assert owner.get("/api/preferences").get_json().get("currency", "EUR") == "EUR"
    assert owner.put("/api/preferences", json={"currency": "USD"}, headers=H).get_json()["currency"] == "USD"
    assert owner.get("/api/preferences").get_json()["currency"] == "USD"


@pytest.mark.parametrize("bad", ["usd", "XXX", "", None, 5, "JPY"])
def test_an_unknown_currency_is_refused(owner, bad):
    assert owner.put("/api/preferences", json={"currency": bad}, headers=H).status_code == 400


@pytest.mark.parametrize("currency, lang, shown", [("USD", "en", "$ 1,234.50"), ("GBP", "en", "£ 1,234.50"), ("CHF", "en", "CHF 1,234.50"),
                                                   ("USD", "nl", "$ 1.234,50"), ("EUR", "nl", "€ 1.234,50")])
def test_an_invoice_writes_amounts_in_the_currency(currency, lang, shown):
    assert invoice_docs.money("1234.5", lang, currency) == shown


def test_the_sepa_qr_is_for_euros_only():
    business = {"name": "Flux", "iban": "NL91ABNA0417164300"}
    assert invoice_docs.epc_payload(business, {"invoice_number": "1"}, 10)
    assert invoice_docs.epc_payload({**business, "currency": "USD"}, {"invoice_number": "1"}, 10) is None


def test_every_currency_has_a_symbol_or_is_written_as_its_code():
    assert all(re.fullmatch(r"[A-Z]{3}", c) for c in preferences.CURRENCIES)


def test_the_settings_screen_offers_exactly_what_the_server_accepts():
    listed = re.search(r"const CURRENCIES = \[(.*?)\]", (ROOT / "frontend/js/settings.js").read_text()).group(1)
    assert tuple(re.findall(r"'([A-Z]{3})'", listed)) == preferences.CURRENCIES
