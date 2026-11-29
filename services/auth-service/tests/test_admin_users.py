"""User management for admins (app/api/routes/admin_users.py)."""
import sqlite3

import pytest

ADMIN = {"full_name": "Ada Admin", "email": "ada@example.com", "password": "admin-pass-1"}
STUDENT = {"full_name": "Sam Student", "email": "sam@example.com", "password": "student-pass-1"}


def token(client, user):
    return client.post("/auth/login", json={"email": user["email"], "password": user["password"]}).json()["access_token"]


def auth(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def admin(client, tmp_path):
    assert client.post("/auth/register", json=ADMIN).status_code == 201
    with sqlite3.connect(tmp_path / "auth.db") as db:  # admins are made by hand, as in production
        db.execute("UPDATE users SET role = 'admin' WHERE email = ?", (ADMIN["email"],))
    return auth(token(client, ADMIN))


@pytest.fixture
def student(client):
    body = client.post("/auth/register", json=STUDENT).json()
    return body["id"]


def test_only_admins_can_manage_users(client, admin, student):
    assert client.get("/auth/admin/users").status_code == 401
    as_student = auth(token(client, STUDENT))
    assert client.get("/auth/admin/users", headers=as_student).status_code == 403
    assert client.patch(f"/auth/admin/users/{student}", json={"role": "admin"}, headers=as_student).status_code == 403


def test_list_search_and_counts(client, admin, student):
    body = client.get("/auth/admin/users", headers=admin).json()
    assert body["total"] == 2 and body["counts"] == {"admin": 1, "user": 1}
    assert "password_hash" not in body["users"][0]
    found = client.get("/auth/admin/users", params={"q": "SAM"}, headers=admin).json()
    assert [u["email"] for u in found["users"]] == ["sam@example.com"]
    admins = client.get("/auth/admin/users", params={"role": "admin"}, headers=admin).json()
    assert admins["total"] == 1
    page = client.get("/auth/admin/users", params={"limit": 1, "offset": 1}, headers=admin).json()
    assert page["total"] == 2 and len(page["users"]) == 1


def test_create_user_with_a_role(client, admin):
    res = client.post("/auth/admin/users", headers=admin,
                      json={"full_name": "Hana HR", "email": "Hana@Example.com", "password": "hr-pass-12", "role": "hr"})
    assert res.status_code == 201 and res.json()["role"] == "hr" and res.json()["email"] == "hana@example.com"
    assert client.post("/auth/login", json={"email": "hana@example.com", "password": "hr-pass-12"}).status_code == 200
    dup = client.post("/auth/admin/users", headers=admin,
                      json={"full_name": "Hana Again", "email": "hana@example.com", "password": "hr-pass-12"})
    assert dup.status_code == 409


def test_change_role_and_name(client, admin, student):
    res = client.patch(f"/auth/admin/users/{student}", json={"role": "admin", "full_name": " Samantha "}, headers=admin)
    assert res.status_code == 200 and res.json()["role"] == "admin" and res.json()["full_name"] == "Samantha"
    # The new role applies straight away: tokens don't carry it
    assert client.get("/auth/me", headers=auth(token(client, STUDENT))).json()["role"] == "admin"


def test_reset_password(client, admin, student):
    assert client.post(f"/auth/admin/users/{student}/password", json={"password": "short"}, headers=admin).status_code == 422
    assert client.post(f"/auth/admin/users/{student}/password", json={"password": "brand-new-pass"}, headers=admin).status_code == 204
    assert client.post("/auth/login", json={"email": STUDENT["email"], "password": STUDENT["password"]}).status_code == 401
    assert client.post("/auth/login", json={"email": STUDENT["email"], "password": "brand-new-pass"}).status_code == 200


def test_delete_user(client, admin, student):
    assert client.delete(f"/auth/admin/users/{student}", headers=admin).status_code == 204
    assert client.post("/auth/login", json={"email": STUDENT["email"], "password": STUDENT["password"]}).status_code == 401
    assert client.delete(f"/auth/admin/users/{student}", headers=admin).status_code == 404


def test_admins_cannot_lock_themselves_out(client, admin):
    me = client.get("/auth/me", headers=admin).json()["id"]
    assert client.patch(f"/auth/admin/users/{me}", json={"role": "user"}, headers=admin).status_code == 409
    assert client.delete(f"/auth/admin/users/{me}", headers=admin).status_code == 409
    # A second admin can't remove the only other admin either once it is the last one
    other = client.post("/auth/admin/users", headers=admin,
                        json={"full_name": "Bob Admin", "email": "bob@example.com", "password": "bob-pass-12", "role": "admin"}).json()
    bob = auth(token(client, {"email": "bob@example.com", "password": "bob-pass-12"}))
    assert client.delete(f"/auth/admin/users/{me}", headers=bob).status_code == 204       # two admins: allowed
    assert client.patch(f"/auth/admin/users/{other['id']}", json={"role": "user"}, headers=bob).status_code == 409  # own role
