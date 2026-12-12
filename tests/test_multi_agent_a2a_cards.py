
"""
Testes automatizados dos Agent Cards A2A

Verifica
- Registro dos tres especialistas
- Identidade dos agentes
- Declaracao das Skills
- Formato JSON de comunicacao
- Interface JSON-RPC
- Configuracao dos endpoints
- Validacao das URLs
"""

import pytest

from src.architectures.multi_agent.a2a.cards import (
    create_agent_cards,
)

def test_cards_register_all_specialists():

    cards = create_agent_cards()

    assert set(cards.keys()) == {
        "investigator",
        "implementer",
        "tester",
    }

def test_each_agent_has_one_skill():

    cards = create_agent_cards()

    for card in cards.values():
        assert len(card.skills) == 1

def test_cards_use_json_input_and_output():

    cards = create_agent_cards()

    for card in cards.values():
        assert card.default_input_modes == ["application/json"]
        assert card.default_output_modes == ["application/json"]

        assert card.skills[0].input_modes == ["application/json"]
        assert card.skills[0].output_modes == ["application/json"]

def test_cards_use_jsonrpc_protocol():

    cards = create_agent_cards()

    for card in cards.values():
        interface = card.supported_interfaces[0]

        binding = getattr(
            interface.protocol_binding,
            "value",
            interface.protocol_binding,
        )

        assert binding == "JSONRPC"
        assert interface.protocol_version == "1.0"

def test_each_specialist_has_correct_skill():

    cards = create_agent_cards()

    assert cards["investigator"].skills[0].id == "investigate_issue"
    assert cards["implementer"].skills[0].id == "implement_issue"
    assert cards["tester"].skills[0].id == "test_issue_patch"

def test_agent_urls_can_be_configured(monkeypatch):

    monkeypatch.setenv(
        "A2A_INVESTIGATOR_URL",
        "http://localhost:9101",
    )

    monkeypatch.setenv(
        "A2A_IMPLEMENTER_URL",
        "http://localhost:9102",
    )

    monkeypatch.setenv(
        "A2A_TESTER_URL",
        "http://localhost:9103",
    )

    cards = create_agent_cards()

    assert (
        cards["investigator"].supported_interfaces[0].url
        == "http://localhost:9101"
    )

    assert (
        cards["implementer"].supported_interfaces[0].url
        == "http://localhost:9102"
    )

    assert (
        cards["tester"].supported_interfaces[0].url
        == "http://localhost:9103"
    )

def test_invalid_agent_url_is_rejected(monkeypatch):

    monkeypatch.setenv(
        "A2A_INVESTIGATOR_URL",
        "endereco-invalido",
    )

    with pytest.raises(ValueError):
        create_agent_cards()