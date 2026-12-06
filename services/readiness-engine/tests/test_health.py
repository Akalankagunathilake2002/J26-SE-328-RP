"""Health endpoint smoke tests using synchronous isolated ASGI test client."""


def test_health_check_root(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "readiness-engine"}


def test_health_check_prefixed(client):
    response = client.get("/readiness/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "readiness-engine"}
