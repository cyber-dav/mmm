"""Access with a password to the application on a server."""

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from typer.testing import CliRunner

from mmm.cli import app as command
from mmm.web.online import COOKIE, IDLE, Door, create_online_app
from mmm.web.users import UserStore
from mmm.web.workspace import Workspace

DOMAIN = "mmm.example.com"
ORIGIN = {"origin": f"https://{DOMAIN}"}
OWN = {"x-mmm": "1"}


class Server:
    def __init__(self, root: Path) -> None:
        space = Workspace(root)
        for name in ("Uno", "Dos"):
            space.create(name, "ES", "EUR")
        self.users = UserStore(root)
        self.passwords = {
            "ana@example.com": self.users.add("Ana@example.com", "editor"),
            "luis": self.users.add("luis", "lector"),
            "eva": self.users.add("eva", "lector", ["uno"]),
        }
        self.time = 1000.0
        self.app = create_online_app(root, DOMAIN, Door(self.users, lambda: self.time))

    def visitor(self) -> TestClient:
        return TestClient(self.app, base_url=f"https://{DOMAIN}", follow_redirects=False)

    def enter(self, name: str, password: str | None = None) -> TestClient:
        web = self.visitor()
        fields = {"usuario": name, "clave": password or self.passwords[name]}
        self.answer = web.post("/entrar", data=fields, headers=ORIGIN)
        return web


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_nothing_without_a_password(server: Server) -> None:
    web = server.visitor()
    for path in ("/", "/static/app.js", "/clave", "/connect/return?state=x"):
        answer = web.get(path)
        assert (answer.status_code, answer.headers["location"]) == (303, "/entrar")
    for method, path in [
        ("GET", "/api/clients"), ("POST", "/api/clients"), ("GET", "/api/clients/uno"),
        ("GET", "/api/me"), ("POST", "/api/demo"),
    ]:  # fmt: skip
        assert web.request(method, path, headers=OWN).status_code == 401
    assert web.get("/entrar").status_code == 200
    assert web.get("/api/clients", cookies={COOKIE: "inventada"}).status_code == 401


def test_editors_can_do_everything(server: Server) -> None:
    web = server.enter("ana@example.com")
    assert server.answer.status_code == 303
    cookie = server.answer.headers["set-cookie"].lower()
    assert all(part in cookie for part in ("secure", "httponly", "samesite=lax", "path=/"))
    assert web.get("/").status_code == 200
    assert {item["client"] for item in web.get("/api/clients").json()} == {"uno", "dos"}
    new = {"name": "Tres", "country": "ES", "currency": "EUR"}
    assert web.post("/api/clients", json=new, headers=OWN).status_code == 200
    # The application's own protection is still there.
    assert web.post("/api/clients", json=new).status_code == 403
    assert web.get("/api/me").json()["role"] == "editor"


def test_readers_only_look(server: Server) -> None:
    web = server.enter("luis")
    assert web.get("/api/clients/dos").status_code == 200
    form = web.get("/api/clients/uno").json()["form"]
    for method, path in [
        ("PUT", "/api/clients/uno"), ("POST", "/api/clients"), ("POST", "/api/demo"),
        ("POST", "/api/clients/uno/job"), ("DELETE", "/api/clients/uno/job"),
        ("POST", "/api/clients/uno/files/sales"), ("POST", "/api/clients/uno/runs/x/budget"),
        ("GET", "/api/clients/uno/connections"), ("GET", "/connect/return"),
        ("GET", "/api/algo-nuevo"), ("GET", "/api/clients/uno/algo-nuevo"),
    ]:  # fmt: skip
        assert web.request(method, path, json=form, headers=OWN).status_code == 403, path
    # Refused by the application because there is no such analysis, not by the door.
    assert web.post("/api/clients/uno/runs/x/what-if", json={}, headers=OWN).status_code == 400


def test_readers_of_some_clients_do_not_know_about_the_rest(server: Server) -> None:
    web = server.enter("eva")
    assert [item["client"] for item in web.get("/api/clients").json()] == ["uno"]
    assert web.get("/api/clients/uno").status_code == 200
    for path in ("dos", "Dos", "%64os", "uno/../dos", "uno%2f..%2fdos", "dos/runs/x/report"):
        answer = web.get(f"/api/clients/{path}")
        assert answer.status_code in (403, 404), path
        assert "Dos" not in answer.text


def test_too_many_tries(server: Server) -> None:
    for _ in range(5):
        server.enter("luis", "no es esta")
        assert server.answer.status_code == 401
    server.enter("luis")
    assert server.answer.status_code == 429
    server.enter("eva")  # the rest can still enter
    assert server.answer.status_code == 303
    server.time += 16 * 60
    server.enter("luis")
    assert server.answer.status_code == 303


def test_an_unknown_name_says_the_same_as_a_wrong_password(server: Server) -> None:
    server.enter("nadie", "x")
    unknown = server.answer
    server.enter("luis", "x")
    assert (unknown.status_code, unknown.text) == (server.answer.status_code, server.answer.text)


def test_sessions_end(server: Server) -> None:
    web = server.enter("luis")
    server.time += IDLE - 1
    assert web.get("/api/me").status_code == 200
    server.time += IDLE + 1
    assert web.get("/api/me").status_code == 401
    web = server.enter("luis")
    key = web.cookies[COOKIE]
    assert web.post("/salir", headers=ORIGIN).status_code == 303
    assert server.visitor().get("/api/me", cookies={COOKIE: key}).status_code == 401
    web = server.enter("luis")
    server.users.remove("luis")
    assert web.get("/api/me").status_code == 401


def test_change_of_password(server: Server) -> None:
    web, other = server.enter("luis"), server.enter("luis")
    fields = {"clave": server.passwords["luis"], "nueva": "corta"}
    assert web.post("/clave", data=fields, headers=ORIGIN).status_code == 400
    assert web.post("/clave", data={"nueva": "x" * 12}, headers=ORIGIN).status_code == 401
    fields["nueva"] = "una frase larga y mía"
    assert web.post("/clave", data=fields, headers=ORIGIN).status_code == 200
    assert other.get("/api/me").status_code == 401
    server.enter("luis")
    assert server.answer.status_code == 401
    server.enter("luis", fields["nueva"])
    assert server.answer.status_code == 303


@pytest.mark.parametrize("headers", [{}, {"origin": "https://malo.com"}, {"origin": "null"}])
def test_forms_of_other_sites_are_refused(server: Server, headers: dict[str, Any]) -> None:
    fields = {"usuario": "luis", "clave": server.passwords["luis"]}
    assert server.visitor().post("/entrar", data=fields, headers=headers).status_code == 403


def test_only_its_own_name(server: Server) -> None:
    web = TestClient(server.app, base_url="https://otra.example.com")
    assert web.get("/entrar").status_code == 400


def test_passwords_are_not_kept(server: Server) -> None:
    text = server.users.path.read_text()
    assert not any(password in text for password in server.passwords.values())


def test_it_does_not_open_without_people_or_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="users add"):
        create_online_app(tmp_path, DOMAIN)
    with pytest.raises(ValueError, match="nombre del servidor"):
        create_online_app(tmp_path, "https://mmm.example.com/")


def test_people_from_the_command_line(tmp_path: Path) -> None:
    def run(*words: str) -> Any:
        return CliRunner().invoke(command, ["users", *words, "--root", str(tmp_path)])

    added = run("add", "ana")
    assert added.exit_code == 0
    password = added.output.split(": ")[1].split("\n")[0]
    assert UserStore(tmp_path).check("ana", password)
    assert run("add", "ana").exit_code == 1
    assert run("add", "luis", "--reader", "--client", "no-existe").exit_code == 1
    assert "ana: puede cambiar, todos los clientes" in run("list").output
    assert run("password", "ana").exit_code == 0
    assert not UserStore(tmp_path).check("ana", password)
    assert run("remove", "ana").exit_code == 0
    assert run("list").output == ""
