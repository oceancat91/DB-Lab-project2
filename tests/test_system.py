"""每个用例获得独立、可回收的 PostgreSQL schema。"""
import json
import os
from uuid import uuid4

import psycopg
import pytest
from bs4 import BeautifulSoup
from psycopg import sql
from psycopg.conninfo import make_conninfo

import database
from app import create_app

KUNG_FU = 1291543
INFERNAL = 1307914
MOVIE = f"/movies/{KUNG_FU}"
JSON = {"Accept": "application/json"}


@pytest.fixture
def app(monkeypatch):
    dsn = os.environ["DATABASE_URL"]
    schema = "douban_test_" + uuid4().hex
    with psycopg.connect(dsn) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("DATABASE_URL", make_conninfo(dsn, options=f"-csearch_path={schema}"))
    monkeypatch.setenv("SECRET_KEY", "ephemeral-test-session-key")
    try:
        with database.connect() as conn:
            database.init(conn)
            database.import_movies(conn)
        application = create_app()
        application.config["TESTING"] = True
        yield application
    finally:
        with psycopg.connect(dsn) as admin:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def get(c, path):
    res = c.get(path, headers=JSON)
    assert res.status_code == 200, res.data
    return res.get_json()


def post(c, path, expected=200, **fields):
    with c.session_transaction() as s:
        token = s.get("csrf")
    if not token:
        token = get(c, "/account/login")["csrf"]
    res = c.post(path, headers=JSON, data={"csrf": token, **fields})
    assert res.status_code == expected, (path, res.data)
    return res.get_json()


def member(app, name):
    c = app.test_client()
    result = post(c, "/account/register", username=name, nickname=name.upper(), password="example-Password")
    return c, int(result["location"].rsplit("/", 1)[1])


def add_review(c, stars=5, body="值得再看", mid=KUNG_FU):
    post(c, f"/movies/{mid}/review/create", stars=stars, body=body)
    return get(c, f"/movies/{mid}")["mine"]["id"]


def stats(c):
    m = get(c, MOVIE)["movie"]
    return m["average"], m["votes"], [m[f"star{i}"] for i in range(1, 6)]


def test_seed_reimport(app):
    c, uid = member(app, "first")
    add_review(c)
    with database.connect() as conn:
        database.import_movies(conn)
        assert conn.execute("""SELECT (SELECT count(*) FROM movie) AS m, (SELECT count(*) FROM tag) AS t,
            (SELECT count(*) FROM movie_tag) AS mt,(SELECT count(*) FROM source_comment) AS sc""").fetchone() == {
                "m": 3, "t": 8, "mt": 11, "sc": 6}
    m = get(c, MOVIE)
    assert m["mine"]["user_id"] == uid and m["movie"]["source_score"] == "8.9"
    assert len(m["excerpts"]) == 2 and len(m["tags"]) == 4


def test_atomic_import(app, tmp_path):
    path = tmp_path / "invalid.json"
    data = json.loads((database.ROOT / "data/movies.json").read_text(encoding="utf-8"))
    data[0]["title"] = "不应写入"
    data[1]["source_score"] = -1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(psycopg.errors.CheckViolation), database.connect() as conn:
        database.import_movies(conn, path)
    assert get(app.test_client(), MOVIE)["movie"]["title"] == "功夫"


def test_accounts(app):
    c, uid = member(app, "alice")
    assert get(c, f"/members/{uid}")["own"]
    post(c, "/account/register", 409, username="ALICE", nickname="重复", password="test-pass")
    with database.connect() as conn:
        digest = conn.execute("SELECT password_hash FROM member WHERE id=%s", (uid,)).fetchone()["password_hash"]
        assert digest.startswith("scrypt:") and "example-Password" not in digest
    post(c, "/account/logout")
    assert c.get("/feed").status_code == 401
    post(c, "/account/login", 401, username="alice", password="wrong")
    post(c, "/account/login", username="ALICE", password="example-Password")
    assert get(c, f"/members/{uid}")["own"]


def test_search(app):
    c = app.test_client()
    assert [m["title"] for m in get(c, "/?q=无间&tag=犯罪")["movies"]] == ["无间道"]
    assert len(get(c, "/?tag=犯罪")["movies"]) == 2
    assert get(c, "/?q=功&tag=动画")["movies"] == []
    assert get(c, "/?q=%25")["movies"] == []
    assert c.get("/movies/1").status_code == 404


def test_ratings(app):
    a, uid = member(app, "alice")
    b, _ = member(app, "bob")
    assert stats(a) == (None, 0, [0, 0, 0, 0, 0])
    post(a, MOVIE + "/mark", state="想看")
    post(a, MOVIE + "/mark", state="看过")
    add_review(a, 4)
    post(a, MOVIE + "/review/create", 409, stars=1, body="重复")
    add_review(b, 2)
    assert stats(a) == ("3.00", 2, [0, 1, 0, 1, 0])
    post(a, MOVIE + "/review/edit", stars=5, body="二刷")
    assert stats(a) == ("3.50", 2, [0, 1, 0, 0, 1])
    assert get(a, MOVIE)["mine"]["body"] == "二刷"
    post(a, MOVIE + "/review/delete")
    assert stats(a) == ("2.00", 1, [0, 1, 0, 0, 0])
    assert get(a, f"/members/{uid}")["marks"][0]["state"] == "看过"
    post(b, MOVIE + "/review/delete")
    assert stats(a) == (None, 0, [0, 0, 0, 0, 0])


def test_ranking(app):
    a, _ = member(app, "alice")
    b, _ = member(app, "bob")
    assert get(a, "/?sort=rank")["movies"] == []
    add_review(a, 4)
    add_review(a, 5, mid=INFERNAL)
    assert [m["id"] for m in get(a, "/?sort=rank")["movies"]] == [INFERNAL, KUNG_FU]
    add_review(b, 3, mid=INFERNAL)
    assert [m["id"] for m in get(a, "/?sort=rank")["movies"]] == [INFERNAL, KUNG_FU]


def test_like_lifecycle(app):
    a, _ = member(app, "alice")
    b, _ = member(app, "bob")
    rid = add_review(a)
    path = f"/reviews/{rid}"
    post(a, path + "/like", 400)
    post(b, path + "/like")
    post(b, path + "/like", 409)
    assert get(a, MOVIE)["mine"]["likes"] == 1
    post(b, path + "/unlike")
    assert get(a, MOVIE)["mine"]["likes"] == 0
    post(b, path + "/like")
    post(a, MOVIE + "/review/edit", stars=5, body="")
    assert get(a, MOVIE)["mine"]["likes"] == 0
    post(b, path + "/like", 400)
    post(a, MOVIE + "/review/edit", stars=5, body="二刷")
    post(b, path + "/like")
    post(a, MOVIE + "/review/delete")
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM review_like").fetchone()["n"] == 0


def test_collections(app):
    a, uid = member(app, "alice")
    b, _ = member(app, "bob")
    url = post(a, "/lists", name="周末", description="重看计划")["location"]
    post(a, url + "/add", movie_id=KUNG_FU, note="动作设计")
    post(a, url + "/add", movie_id=INFERNAL, note="双线叙事")
    post(a, url + "/add", 409, movie_id=INFERNAL)
    assert get(a, f"/members/{uid}")["lists"][0]["name"] == "周末"
    assert {m["note"] for m in get(b, url)["items"]} == {"动作设计", "双线叙事"}
    for action in ["add", "remove", "delete"]:
        post(b, url + "/" + action, 403, movie_id=KUNG_FU)
    post(a, url + "/remove", movie_id=INFERNAL)
    assert [m["id"] for m in get(b, url)["items"]] == [KUNG_FU]
    post(a, url + "/delete")
    assert b.get(url).status_code == 404
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM collection_item").fetchone()["n"] == 0


def test_follows_feed(app):
    a, alice = member(app, "alice")
    b, bob = member(app, "bob")
    c, _ = member(app, "carol")
    add_review(b, 4)
    add_review(c, 5)
    url = f"/members/{bob}"
    post(a, f"/members/{alice}/follow", 400)
    post(a, url + "/follow")
    post(a, url + "/follow", 409)
    assert [m["id"] for m in get(a, f"/members/{alice}")["following"]] == [bob]
    assert [m["id"] for m in get(b, url)["fans"]] == [alice]
    assert [r["user_id"] for r in get(a, "/feed")["reviews"]] == [bob]
    post(a, url + "/unfollow")
    assert get(a, "/feed")["reviews"] == []


def test_access(app):
    anon = app.test_client()
    post(anon, MOVIE + "/review/create", 401, stars=4)
    a, _ = member(app, "alice")
    b, _ = member(app, "bob")
    add_review(a, 4)
    post(b, MOVIE + "/review/edit", 404, stars=2)
    post(b, MOVIE + "/review/delete", 404)
    assert a.post(MOVIE + "/review/delete").status_code == 403
    post(a, MOVIE + "/review/edit", 400, stars="6")
    post(a, MOVIE + "/mark", 400, state="无效")
    assert stats(a)[1] == 1


def test_sql_constraints(app):
    a, alice = member(app, "alice")
    b, bob = member(app, "bob")
    rid = add_review(a)
    post(b, f"/reviews/{rid}/like")
    post(b, f"/members/{alice}/follow")
    cases = [
        ("INSERT INTO review(user_id,movie_id,stars) VALUES (%s,%s,3)", (alice, KUNG_FU), "23505"),
        ("INSERT INTO review(user_id,movie_id,stars) VALUES (%s,%s,6)", (bob, KUNG_FU), "23514"),
        ("INSERT INTO review_like VALUES (%s,%s)", (bob, rid), "23505"),
        ("INSERT INTO follow VALUES (%s,%s)", (bob, alice), "23505"),
        ("INSERT INTO follow VALUES (%s,%s)", (bob, bob), "23514"),
        ("INSERT INTO mark VALUES (%s,1,'看过')", (bob,), "23503"),
    ]
    for query, args, expected in cases:
        with pytest.raises(psycopg.IntegrityError) as error, database.connect() as conn:
            conn.execute(query, args)
        assert error.value.sqlstate == expected
    assert stats(a) == ("5.00", 1, [0, 0, 0, 0, 1])


def test_html_forms(app):
    c = app.test_client()
    register = BeautifulSoup(c.get("/account/register").data, "html.parser").select_one("form.stack")
    r = c.post("/account/register", data={"csrf": register.select_one("[name=csrf]")["value"],
               "username": "viewer", "nickname": "观影人", "password": "example-Password"}, follow_redirects=True)
    assert r.status_code == 200 and "我的标记" in r.get_data(as_text=True)
    form = BeautifulSoup(c.get(MOVIE).data, "html.parser").select_one("form[action$='/review/create']")
    r = c.post(form["action"], data={"csrf": form.select_one("[name=csrf]")["value"],
               "stars": "5", "body": "页面发表成功"}, follow_redirects=True)
    assert r.status_code == 200 and "页面发表成功" in r.get_data(as_text=True)
    for url in ("/", "/?sort=rank", "/lists", "/members", "/feed"):
        assert c.get(url).status_code == 200
    url = post(c, "/lists", name="我的片单")["location"]
    assert "去电影目录选择作品" in c.get(url).get_data(as_text=True)
