"""Forgot password by email, and "your password was changed" notices (no real email is sent)."""
import re

import pytest

USER = {"full_name": "Nadeesha Perera", "email": "nadeesha@example.com", "password": "first-pass-1"}


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    async def fake_send(settings, to, subject, text, html):
        sent.append({"to": to, "subject": subject, "text": text, "html": html})
        return True

    import app.api.routes.admin_users as admin_routes
    import app.api.routes.auth as auth_routes
    monkeypatch.setattr(auth_routes, "send_email", fake_send)
    monkeypatch.setattr(admin_routes, "send_email", fake_send)
    auth_routes._last_reset_email.clear()
    return sent


def link_token(mail):
    return re.search(r"reset-password\?token=([\w.\-]+)", mail["text"]).group(1)


def login(client, password, email=USER["email"]):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_reset_by_email(client, outbox):
    client.post("/auth/register", json=USER)
    res = client.post("/auth/password/forgot", json={"email": "NADEESHA@example.com"})
    assert res.status_code == 202 and "If an account uses that email" in res.json()["detail"]
    assert len(outbox) == 1 and outbox[0]["to"] == USER["email"] and "Reset your Skillaro password" == outbox[0]["subject"]
    assert "http://localhost:3000/reset-password?token=" in outbox[0]["text"]
    token = link_token(outbox[0])

    assert client.post("/auth/password/reset", json={"token": token, "new_password": "short"}).status_code == 422
    assert client.post("/auth/password/reset", json={"token": token, "new_password": "second-pass-2"}).status_code == 204
    assert login(client, USER["password"]).status_code == 401
    assert login(client, "second-pass-2").status_code == 200
    assert outbox[-1]["subject"] == "Your Skillaro password was changed"
    # The link works once
    again = client.post("/auth/password/reset", json={"token": token, "new_password": "third-pass-3"})
    assert again.status_code == 400 and "expired or was already used" in again.json()["detail"]


def test_unknown_email_gets_the_same_answer(client, outbox):
    res = client.post("/auth/password/forgot", json={"email": "nobody@example.com"})
    assert res.status_code == 202 and "If an account uses that email" in res.json()["detail"]
    assert outbox == []


def test_cooldown_between_emails(client, outbox):
    client.post("/auth/register", json=USER)
    for _ in range(3):
        assert client.post("/auth/password/forgot", json={"email": USER["email"]}).status_code == 202
    assert len(outbox) == 1


def test_reset_link_is_not_a_login(client, outbox):
    client.post("/auth/register", json=USER)
    client.post("/auth/password/forgot", json={"email": USER["email"]})
    token = link_token(outbox[0])
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    # and a login token is not a reset link
    access = login(client, USER["password"]).json()["access_token"]
    assert client.post("/auth/password/reset", json={"token": access, "new_password": "second-pass-2"}).status_code == 400


def test_tampered_link_is_refused(client, outbox):
    client.post("/auth/register", json=USER)
    client.post("/auth/password/forgot", json={"email": USER["email"]})
    token = link_token(outbox[0])
    assert client.post("/auth/password/reset", json={"token": token[:-3] + "abc", "new_password": "second-pass-2"}).status_code == 400


def test_password_change_sends_a_notice(client, outbox):
    client.post("/auth/register", json=USER)
    h = {"Authorization": f"Bearer {login(client, USER['password']).json()['access_token']}"}
    assert client.post("/auth/me/password", json={"current_password": USER["password"], "new_password": "second-pass-2"}, headers=h).status_code == 204
    assert [m["subject"] for m in outbox] == ["Your Skillaro password was changed"]


def test_without_smtp_nothing_is_sent(client):
    """The real mailer skips sending when SMTP_HOST isn't set (local development, tests)."""
    client.post("/auth/register", json=USER)
    assert client.post("/auth/password/forgot", json={"email": USER["email"]}).status_code == 202
