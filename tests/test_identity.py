"""Step 4: identity against a real Postgres and the mock shop's OAuth."""
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
import jwt
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from tests.conftest import agent, link, perms  # noqa: F401  (ucp is a fixture from conftest)
from ucp.api.main import app
from ucp.common.config import Settings, get_settings
from ucp.common.db import connect


def test_api_key_gives_read_catalog_only(ucp):
    agent_id, _, auth = agent(ucp)
    assert perms(ucp, agent_id, auth) == ["read_catalog"]


def test_api_key_is_hashed(ucp):
    _, key, _ = agent(ucp)
    with connect() as conn:
        assert conn.execute("SELECT api_key_hash FROM identity.agents").fetchone()["api_key_hash"] != key


def test_bad_api_key(ucp):
    r = ucp.post("/v1/auth/token", json={"grant_type": "api_key"}, headers={"X-API-Key": "nope"})
    assert (r.status_code, r.json()["error"]["code"]) == (401, "UCP_UNAUTHORIZED")


def test_token_lives_five_minutes_and_expires(ucp):
    agent_id, _, _ = agent(ucp)
    old = datetime.now(UTC) - timedelta(seconds=301)
    stale = jwt.encode({"sub": agent_id, "iat": old, "exp": old + timedelta(seconds=300)},
                       get_settings().jwt_secret, algorithm="HS256")
    r = ucp.get(f"/v1/agents/{agent_id}/permissions", headers={"Authorization": f"Bearer {stale}"})
    assert (r.status_code, r.json()["error"]["code"]) == (401, "UCP_SESSION_EXPIRED")


def test_forged_token_refused(ucp):
    agent_id, _, _ = agent(ucp)
    forged = jwt.encode({"sub": agent_id, "exp": datetime.now(UTC) + timedelta(minutes=5)}, "x" * 32, algorithm="HS256")
    r = ucp.get(f"/v1/agents/{agent_id}/permissions", headers={"Authorization": f"Bearer {forged}"})
    assert r.json()["error"]["code"] == "UCP_UNAUTHORIZED"


PUBLISHED = ["", "   ", "change-me", "dev-only-jwt-secret-change-me-32bytes", "ZGV2LW9ubHktZmVybmV0LWtleS1jaGFuZ2UtbWUhISE="]


@pytest.mark.parametrize("field", ["jwt_secret", "token_key", "mock_webhook_secret"])
@pytest.mark.parametrize("value", PUBLISHED)
def test_blank_or_published_secret_refused_without_echoing_it(field, value):
    with pytest.raises(ValidationError) as e:
        Settings(_env_file=None, **{field: value})
    if value.strip():
        assert value not in str(e.value)  # hard rule 13: the secret stays out of startup logs


def test_token_key_must_be_a_fernet_key():
    with pytest.raises(ValidationError) as e:
        Settings(_env_file=None, token_key="any-private-string")
    assert "any-private-string" not in str(e.value)


def test_private_secrets_accepted_and_unset_is_random(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("TOKEN_KEY", raising=False)
    key = Fernet.generate_key().decode()
    s = Settings(_env_file=None, jwt_secret="s3cret-private", token_key=key)
    assert (s.jwt_secret, s.token_key) == ("s3cret-private", key)
    a, b = Settings(_env_file=None), Settings(_env_file=None)
    assert a.jwt_secret != b.jwt_secret and a.token_key != b.token_key
    Fernet(a.token_key)  # a usable Fernet key


def test_confirmation_token_is_not_an_agent_session(ucp):
    agent_id, _, _ = agent(ucp)
    confirm = jwt.encode({"sub": agent_id, "purpose": "confirm", "exp": datetime.now(UTC) + timedelta(minutes=5)},
                         get_settings().jwt_secret, algorithm="HS256")
    r = ucp.get(f"/v1/agents/{agent_id}/permissions", headers={"Authorization": f"Bearer {confirm}"})
    assert (r.status_code, r.json()["error"]["code"]) == (401, "UCP_UNAUTHORIZED")


def test_other_agents_path_forbidden(ucp):
    _, _, auth = agent(ucp)
    other, _, _ = agent(ucp)
    r = ucp.get(f"/v1/agents/{other}/permissions", headers=auth)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "UCP_FORBIDDEN")


def test_suspended_agent_refused_on_next_call(ucp):
    agent_id, _, auth = agent(ucp)
    with connect() as conn:
        conn.execute("UPDATE identity.agents SET status = 'suspended' WHERE id = %s", (agent_id,))
    r = ucp.get(f"/v1/agents/{agent_id}/permissions", headers=auth)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "UCP_AGENT_SUSPENDED")


def test_link_grants_order_scopes_and_encrypts_tokens(ucp):
    agent_id, _, auth = agent(ucp)
    link(ucp, agent_id, auth)
    assert perms(ucp, agent_id, auth) == ["read_catalog", "view_order", "create_order", "cancel_order"]
    with connect() as conn:
        row = conn.execute("SELECT l.platform_user, t.access_token FROM identity.user_links l "
                           "JOIN identity.platform_tokens t ON t.link_id = l.id").fetchone()
    assert row["platform_user"] == "khang"
    shop = app.state.platform_http.app.state.platform
    assert not any(t.encode() in bytes(row["access_token"]) for t in shop.tokens)


def test_callback_state_is_single_use(ucp):
    agent_id, _, auth = agent(ucp)
    _, back = link(ucp, agent_id, auth)
    r = ucp.get("/oauth/callback", params={"code": back["code"][0], "state": back["state"][0]})
    assert (r.status_code, r.json()["error"]["code"]) == (400, "UCP_BAD_REQUEST")


def test_unlink_removes_scopes_and_tokens(ucp):
    agent_id, _, auth = agent(ucp)
    link_id, _ = link(ucp, agent_id, auth)
    assert ucp.delete(f"/v1/agents/{agent_id}/links/{link_id}", headers=auth).status_code == 204
    assert perms(ucp, agent_id, auth) == ["read_catalog"]
    with connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM identity.platform_tokens").fetchone()["n"] == 0
    assert ucp.delete(f"/v1/agents/{agent_id}/links/{link_id}", headers=auth).status_code == 404


def test_unknown_platform_and_bad_body(ucp):
    agent_id, _, auth = agent(ucp)
    r = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "shopee"}, headers=auth)
    assert r.json()["error"]["code"] == "UCP_NOT_FOUND"
    r = ucp.post("/v1/agents", json={})
    assert (r.status_code, r.json()["error"]["code"]) == (400, "UCP_BAD_REQUEST")


@pytest.mark.parametrize("tail", [")", ").", "**", "]"])
def test_punctuation_stuck_to_a_link_does_not_break_the_sign_in(ucp, tail):
    agent_id, _, auth = agent(ucp)
    url = ucp.post(f"/v1/agents/{agent_id}/links", json={"platform_id": "mock"}, headers=auth).json()["auth_url"]
    q = {k: v[0] for k, v in parse_qs(urlparse(url + tail).query).items()}
    assert q["state"].endswith(tail)
    login = ucp.shop.post("/oauth/authorize", data={**q, "username": "khang", "password": "khang123"},
                          follow_redirects=False)
    back = {k: v[0] for k, v in parse_qs(urlparse(login.headers["location"]).query).items()}
    assert ucp.get("/oauth/callback", params=back).status_code == 200
    assert "create_order" in perms(ucp, agent_id, auth)

