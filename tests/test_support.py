from fastapi.testclient import TestClient

from adhd_hub.app import create_app
from adhd_hub.config import Settings
from adhd_hub.overlap import concepts, tokenize
from adhd_hub.return_cue import assess_return_cue


def test_language():
    assert tokenize("café") == tokenize("cafe\u0301") == {"café"}
    assert tokenize("für Überprüfung und Straße") == {"überprüfung", "strasse"}
    assert concepts(tokenize("Sicherung wiederherstellen")) == {"backup", "restore"}
    assert assess_return_cue("Morgen weitermachen")["quality"] == "vague"
    assert assess_return_cue("Nginx prüfen")["quality"] == "concrete"


def test_support(tmp_path):
    settings = Settings(data_dir=tmp_path, auth_token="secret")
    with TestClient(create_app(settings)) as c:
        base = "/api/support"
        assert c.get(base + "/choices").status_code == 401
        c.headers.update({"Authorization": "Bearer secret"})
        assert c.post(base + "/capture", json={"text": "   "}).status_code == 422
        title = "Backup erstellen und Restore testen"
        item = c.post(base + "/capture", json={"text": title}).json()
        assert item["project"] == "unclassified"
        path = base + "/" + item["id"]
        assert c.get(base + "/choices?minutes=5").json() == []
        assert (
            c.put(path, json={"energy": "low", "minutes": 5, "branch": "stage"}).json()["branch"]
            == "stage"
        )
        assert c.get(base + "/choices?minutes=5&energy=low").json()[0]["id"] == item["id"]
        assert c.get(base + "/choices?minutes=4").json() == []
        assert c.post(path + "/steps").json()["steps"] == ["Backup erstellen", "Restore testen"]
        assert c.post(path + "/drift", json={"text": "Dashboard colors"}).json()["possible_drift"]
        assert not c.post(path + "/drift", json={"text": "Sicherung prüfen"}).json()[
            "possible_drift"
        ]
        win = c.post(base + "/capture", json={"text": title, "done": True}).json()
        assert win["id"] != item["id"]
        assert c.get(base + "/today").json()[0]["id"] == win["id"]
        assert c.get(path).json()["status"] == "open"
        assert c.get(base + "/today?timezone=BadZone").status_code == 422
        c.post(
            "/api/threads", json={"summary": "Reverse proxy Nginx routing", "project_slug": "infra"}
        )
        assert (
            c.post(
                base + "/capture", json={"text": "Reverse proxy Nginx routing", "auto_assign": True}
            ).json()["project"]
            == "infra"
        )


def test_optional_local_vectors(tmp_path):
    from adhd_hub.models import ThreadUpsert
    from adhd_hub.service import HubService

    path = tmp_path / "demo.vec"
    path.write_text("4 2\nkatze 1 0\nhund 0 1\ncat 1 0\ndog 0 1\n")
    service = HubService(Settings(data_dir=tmp_path, auth_token="secret", overlap_vectors=path))
    service.upsert_thread(ThreadUpsert(summary="Katze Hund", project_slug="pets"))
    (hit,) = service.check_overlap("cat dog").hits
    assert "vector_similarity=1.00" in hit.reason
    assert hit.outcome != "same_outcome"
