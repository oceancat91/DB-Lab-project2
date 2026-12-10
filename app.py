"""新豆瓣：服务端渲染页面与同源表单 API。"""
import hmac
import os
import re
import secrets

import psycopg
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.exceptions import BadRequest, Conflict, HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

import database


def create_app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.environ["SECRET_KEY"], SESSION_COOKIE_SAMESITE="Lax",
                      MAX_CONTENT_LENGTH=32_768)

    def db():
        if "db" not in g:
            g.db = database.connect()
        return g.db

    def rows(sql, *params):
        return db().execute(sql, params).fetchall()

    def one(sql, *params):
        return db().execute(sql, params).fetchone()

    def needed(row):
        if row is None:
            abort(404, "记录不存在")
        return row

    def current():
        uid = session.get("uid")
        if uid is None:
            abort(401, "请先登录")
        return uid

    def field(name, limit, required=True):
        value = request.form.get(name, "").strip()
        if len(value) > limit or (required and not value):
            abort(400, "字段缺失或超长：" + name)
        return value

    def token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = token

    @app.before_request
    def check_form():
        if request.method == "POST":
            supplied = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
            if not hmac.compare_digest(token().encode(), supplied.encode()):
                abort(403, "表单已过期，请刷新页面")

    @app.after_request
    def finish(response):
        if "db" in g:
            if response.status_code < 400:
                g.db.commit()
            else:
                g.db.rollback()
        return response

    @app.teardown_request
    def close(_error):
        if "db" in g:
            g.db.close()

    def wants_json():
        return request.accept_mimetypes.best_match(["text/html", "application/json"]) == "application/json"

    def page(template, **data):
        if wants_json():
            return jsonify(csrf=token(), **data)
        return render_template(template, **data)

    def done(endpoint, message, **params):
        location = url_for(endpoint, **params)
        if wants_json():
            return jsonify(message=message, location=location, csrf=token())
        flash(message)
        return redirect(location, code=303)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if wants_json():
            return jsonify(error=error.description), error.code
        return render_template("error.html", message=error.description), error.code

    @app.errorhandler(psycopg.IntegrityError)
    def constraint_error(error):
        if isinstance(error, psycopg.errors.UniqueViolation):
            return http_error(Conflict("该记录已经存在"))
        return http_error(BadRequest("数据违反约束或关联记录不存在"))

    @app.get("/")
    def catalog():
        q = request.args.get("q", "").strip()
        tag = request.args.get("tag", "").strip()
        ranked = request.args.get("sort") == "rank"
        pattern = "%" + re.sub(r"([!%_])", r"!\1", q) + "%"
        order = "s.rank_average DESC, s.votes DESC, m.id" if ranked else "m.release_year DESC, m.id"
        movies = rows("""
            SELECT m.*, s.average, s.votes, ARRAY(SELECT t.name FROM tag t JOIN movie_tag mt
                ON t.id=mt.tag_id WHERE mt.movie_id=m.id ORDER BY t.name) AS tags
            FROM movie m JOIN movie_stats s ON m.id=s.movie_id
            WHERE m.title ILIKE %s ESCAPE '!' AND (%s='' OR EXISTS (
                SELECT FROM movie_tag mt JOIN tag t ON mt.tag_id=t.id
                WHERE mt.movie_id=m.id AND t.name=%s))
            AND (NOT %s OR s.votes>0) ORDER BY """ + order, pattern, tag, tag, ranked)
        return page("catalog.html", movies=movies, tags=rows("SELECT name FROM tag ORDER BY name"),
                    q=q, tag=tag, ranked=ranked)

    @app.route("/account/<action>", methods=["GET", "POST"])
    def account(action):
        if action not in ("register", "login", "logout"):
            abort(404)
        if request.method == "GET":
            if action == "logout":
                abort(405)
            return page("account.html", action=action)
        if action == "logout":
            session.clear()
            return done("catalog", "已退出登录")
        username = field("username", 40).lower()
        password = request.form.get("password", "")
        if not 1 <= len(password) <= 128:
            abort(400, "请输入有效密码")
        if action == "register":
            if not re.fullmatch("[a-z0-9_]{3,40}", username) or len(password) < 8:
                abort(400, "用户名限 3–40 位字母、数字或下划线，密码至少 8 位")
            user = one("""INSERT INTO member(username,nickname,password_hash) VALUES (%s,%s,%s)
                          RETURNING id""", username, field("nickname", 60), generate_password_hash(password))
        else:
            user = one("SELECT id,password_hash FROM member WHERE username=%s", username)
            if not user or not check_password_hash(user["password_hash"], password):
                abort(401, "用户名或密码错误")
        session.clear()
        session["uid"] = user["id"]
        return done("profile", "已登录", uid=user["id"])

    @app.get("/movies/<int:mid>")
    def movie(mid):
        uid = session.get("uid")
        item = needed(one("""SELECT m.*,s.* FROM movie m JOIN movie_stats s ON m.id=s.movie_id
                             WHERE m.id=%s""", mid))
        reviews = rows("""SELECT r.*,u.nickname,
            (SELECT count(*) FROM review_like l WHERE l.review_id=r.id) AS likes,
            EXISTS(SELECT FROM review_like l WHERE l.review_id=r.id AND l.user_id=%s) AS liked
            FROM review r JOIN member u ON r.user_id=u.id WHERE movie_id=%s
            ORDER BY created_at DESC,r.id DESC""", uid, mid)
        return page("movie.html", movie=item, reviews=reviews,
                    mine=next((r for r in reviews if r["user_id"] == uid), None),
                    tags=rows("SELECT name FROM tag JOIN movie_tag ON id=tag_id WHERE movie_id=%s ORDER BY name", mid),
                    excerpts=rows("SELECT * FROM source_comment WHERE movie_id=%s ORDER BY source_id", mid),
                    mark=one("SELECT state FROM mark WHERE user_id=%s AND movie_id=%s", uid, mid),
                    lists=rows("SELECT id,name FROM collection WHERE owner_id=%s ORDER BY id", uid))

    @app.post("/movies/<int:mid>/mark")
    def set_mark(mid):
        uid = current()
        state = field("state", 4, required=False)
        if state:
            db().execute("""INSERT INTO mark VALUES (%s,%s,%s) ON CONFLICT (user_id,movie_id)
                            DO UPDATE SET state=excluded.state""", (uid, mid, state))
        else:
            db().execute("DELETE FROM mark WHERE user_id=%s AND movie_id=%s", (uid, mid))
        return done("movie", "标记已更新", mid=mid)

    @app.post("/movies/<int:mid>/review/<action>")
    def review(mid, action):
        uid = current()
        if action == "delete":
            needed(one("DELETE FROM review WHERE user_id=%s AND movie_id=%s RETURNING id", uid, mid))
        elif action in ("create", "edit"):
            stars = field("stars", 1)
            if stars not in ("1", "2", "3", "4", "5"):
                abort(400, "请选择 1–5 星")
            body = field("body", 500, required=False)
            if action == "create":
                db().execute("INSERT INTO review(user_id,movie_id,stars,body) VALUES (%s,%s,%s,%s)",
                             (uid, mid, int(stars), body))
            else:
                edited = needed(one("""UPDATE review SET stars=%s,body=%s WHERE user_id=%s AND movie_id=%s
                                       RETURNING id""", int(stars), body, uid, mid))
                if not body:
                    db().execute("DELETE FROM review_like WHERE review_id=%s", (edited["id"],))
        else:
            abort(404)
        return done("movie", "评分记录已更新", mid=mid)

    @app.post("/reviews/<int:rid>/<action>")
    def like(rid, action):
        uid = current()
        r = needed(one("SELECT user_id,movie_id,body FROM review WHERE id=%s FOR UPDATE", rid))
        if action == "like":
            if r["user_id"] == uid or not r["body"]:
                abort(400, "只能给其他用户的短评点赞")
            db().execute("INSERT INTO review_like VALUES (%s,%s)", (uid, rid))
        elif action == "unlike":
            db().execute("DELETE FROM review_like WHERE user_id=%s AND review_id=%s", (uid, rid))
        else:
            abort(404)
        return done("movie", "点赞记录已更新", mid=r["movie_id"])

    @app.route("/lists", methods=["GET", "POST"])
    def collections():
        if request.method == "POST":
            cid = one("""INSERT INTO collection(owner_id,name,description) VALUES (%s,%s,%s)
                         RETURNING id""", current(), field("name", 100), field("description", 500, False))
            return done("collection", "已创建片单", cid=cid["id"])
        return page("lists.html", lists=rows("""SELECT c.*,u.nickname FROM collection c
                         JOIN member u ON u.id=c.owner_id ORDER BY c.created_at DESC,c.id DESC"""))

    @app.get("/lists/<int:cid>")
    def collection(cid):
        info = needed(one("""SELECT c.*,u.nickname FROM collection c JOIN member u ON u.id=c.owner_id
                             WHERE c.id=%s""", cid))
        items = rows("""SELECT m.id,m.title,i.note FROM collection_item i JOIN movie m ON m.id=i.movie_id
                        WHERE i.collection_id=%s ORDER BY m.title""", cid)
        return page("collection.html", collection=info, items=items)

    @app.post("/lists/<int:cid>/<action>")
    def change_list(cid, action):
        uid = current()
        owner = needed(one("SELECT owner_id FROM collection WHERE id=%s FOR UPDATE", cid))
        if owner["owner_id"] != uid:
            abort(403, "仅创建者可修改片单")
        if action == "delete":
            db().execute("DELETE FROM collection WHERE id=%s", (cid,))
            return done("collections", "已删除片单")
        mid = field("movie_id", 18)
        if not mid.isascii() or not mid.isdigit():
            abort(400, "影片编号无效")
        if action == "add":
            db().execute("INSERT INTO collection_item VALUES (%s,%s,%s)",
                         (cid, int(mid), field("note", 300, False)))
        elif action == "remove":
            db().execute("DELETE FROM collection_item WHERE collection_id=%s AND movie_id=%s", (cid, int(mid)))
        else:
            abort(404)
        return done("collection", "收录作品已更新", cid=cid)

    @app.get("/members")
    def members():
        return page("members.html", people=rows("SELECT id,nickname,username FROM member ORDER BY username"))

    @app.get("/members/<int:uid>")
    def profile(uid):
        person = needed(one("SELECT id,nickname,username,created_at FROM member WHERE id=%s", uid))
        own = uid == session.get("uid")
        return page("profile.html", person=person, own=own,
                    following=rows("""SELECT m.id,nickname FROM follow JOIN member m ON m.id=followed_id
                                      WHERE follower_id=%s ORDER BY m.id""", uid),
                    fans=rows("""SELECT m.id,nickname FROM follow JOIN member m ON m.id=follower_id
                                 WHERE followed_id=%s ORDER BY m.id""", uid),
                    lists=rows("SELECT id,name FROM collection WHERE owner_id=%s ORDER BY id", uid),
                    marks=rows("""SELECT id,title,state FROM mark JOIN movie ON id=movie_id
                                  WHERE user_id=%s ORDER BY id""", uid) if own else [],
                    reviews=rows("""SELECT r.*,m.title FROM review r JOIN movie m ON m.id=r.movie_id
                                    WHERE user_id=%s ORDER BY created_at DESC,r.id DESC""", uid))

    @app.post("/members/<int:uid>/<action>")
    def follow(uid, action):
        viewer = current()
        if action == "follow":
            db().execute("INSERT INTO follow VALUES (%s,%s)", (viewer, uid))
        elif action == "unfollow":
            db().execute("DELETE FROM follow WHERE follower_id=%s AND followed_id=%s", (viewer, uid))
        else:
            abort(404)
        return done("profile", "关注关系已更新", uid=uid)

    @app.get("/feed")
    def feed():
        return page("feed.html", reviews=rows("""
            SELECT r.*,m.title,u.nickname FROM follow f JOIN review r ON r.user_id=f.followed_id
            JOIN movie m ON m.id=r.movie_id JOIN member u ON u.id=r.user_id
            WHERE f.follower_id=%s ORDER BY r.created_at DESC,r.id DESC LIMIT 50""", current()))

    return app
