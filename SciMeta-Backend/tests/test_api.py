from fastapi.testclient import TestClient
from app.main import app


client = TestClient(app)


def test_upload_and_metadata():
    content = (
        "Example Research Title\n"
        "John Doe, Jane Roe\n\n"
        "Abstract: This is a simple test abstract.\n"
        "Keywords: test, example\n\n"
        "1. Introduction\nThis is a test body.\n\nReferences\n1. Some ref"
    )
    files = {"file": ("test.txt", content, "text/plain")}
    r = client.post("/upload", files=files)
    assert r.status_code == 200
    data = r.json()
    assert "id" in data
    pub_id = data["id"]

    r2 = client.get(f"/metadata/{pub_id}")
    assert r2.status_code == 200
    md = r2.json()
    assert md.get("title") is not None
    assert isinstance(md.get("authors"), list)
