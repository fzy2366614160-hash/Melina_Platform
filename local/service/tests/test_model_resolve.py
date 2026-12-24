"""Backend model_resolve parity tests."""

from __future__ import annotations

from app.agent.model_resolve import resolve_model_for_role


def test_role_model_id_beats_config_default():
    models = [
        {"id": "m_role", "api_key": "k1"},
        {"id": "m_cfg", "api_key": "k2"},
    ]
    role = {"model_id": "m_role"}
    cfg = {"current_model_id": "m_cfg"}
    found = resolve_model_for_role(role, models, cfg, require_api_key=True)
    assert found is not None
    assert found["id"] == "m_role"


def test_config_default_when_role_unbound():
    models = [{"id": "m_cfg", "api_key": "k2"}]
    role = {}
    cfg = {"current_model_id": "m_cfg"}
    found = resolve_model_for_role(role, models, cfg, require_api_key=True)
    assert found is not None
    assert found["id"] == "m_cfg"
