"""Every user can edit their own profile and password (PATCH /auth/me, POST /auth/me/password)."""
USER = {"full_name": "Kamal Silva", "email": "kamal@example.com", "password": "first-pass-1"}


def login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def headers(client, email=USER["email"], password=USER["password"]):
    return {"Authorization": f"Bearer {login(client, email, password).json()['access_token']}"}


def register(client, user=USER):
    assert client.post("/auth/register", json=user).status_code == 201


def test_needs_a_login(client):
    assert client.patch("/auth/me", json={"full_name": "X Y"}).status_code == 401
    assert client.post("/auth/me/password", json={"current_password": "a", "new_password": "bbbbbbbb"}).status_code == 401


def test_change_name(client):
    register(client)
    res = client.patch("/auth/me", json={"full_name": "  Kamal P. Silva "}, headers=headers(client))
    assert res.status_code == 200 and res.json()["full_name"] == "Kamal P. Silva"
    assert client.patch("/auth/me", json={"full_name": " x "}, headers=headers(client)).status_code == 422


def test_change_email_needs_the_current_password(client):
    register(client)
    h = headers(client)
    assert client.patch("/auth/me", json={"email": "new@example.com"}, headers=h).status_code == 400
    assert client.patch("/auth/me", json={"email": "new@example.com", "current_password": "wrong"}, headers=h).status_code == 400
    res = client.patch("/auth/me", json={"email": "New@Example.com", "current_password": USER["password"]}, headers=h)
    assert res.status_code == 200 and res.json()["email"] == "new@example.com"
    assert login(client, "new@example.com", USER["password"]).status_code == 200
    assert login(client, USER["email"], USER["password"]).status_code == 401
    # Saving the same email (any case) needs no password
    assert client.patch("/auth/me", json={"email": "NEW@example.com", "full_name": "Kamal"}, headers=h).status_code == 200


def test_email_already_taken(client):
    register(client)
    register(client, {"full_name": "Other Person", "email": "other@example.com", "password": "other-pass-1"})
    res = client.patch("/auth/me", json={"email": "other@example.com", "current_password": USER["password"]}, headers=headers(client))
    assert res.status_code == 409


def test_role_cannot_be_changed_here(client):
    register(client)
    res = client.patch("/auth/me", json={"role": "admin"}, headers=headers(client))
    assert res.status_code == 200 and res.json()["role"] == "user"


def test_change_password(client):
    register(client)
    h = headers(client)
    bad = client.post("/auth/me/password", json={"current_password": "wrong", "new_password": "second-pass-2"}, headers=h)
    assert bad.status_code == 400
    assert client.post("/auth/me/password", json={"current_password": USER["password"], "new_password": "short"}, headers=h).status_code == 422
    ok = client.post("/auth/me/password", json={"current_password": USER["password"], "new_password": "second-pass-2"}, headers=h)
    assert ok.status_code == 204
    assert login(client, USER["email"], USER["password"]).status_code == 401
    assert login(client, USER["email"], "second-pass-2").status_code == 200
