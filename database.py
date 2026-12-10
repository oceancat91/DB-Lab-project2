"""PostgreSQL 连接、建表和样本导入。"""
import argparse
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def init(conn):
    conn.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))


def import_movies(conn, path=ROOT / "data/movies.json"):
    rows = json.loads(path.read_text(encoding="utf-8"))
    for m in sorted(rows, key=lambda row: row["id"]):
        conn.execute("""
            INSERT INTO movie(id,title,release_year,directors,synopsis,source_score,source_url,fetched_url,metadata_url,retrieved_on)
            VALUES (%(id)s,%(title)s,%(year)s,%(directors)s,%(synopsis)s,%(source_score)s,%(source_url)s,%(fetched_url)s,%(metadata_url)s,%(retrieved_on)s)
            ON CONFLICT (id) DO UPDATE SET title=excluded.title, release_year=excluded.release_year,
              directors=excluded.directors, synopsis=excluded.synopsis, source_score=excluded.source_score,
              source_url=excluded.source_url, fetched_url=excluded.fetched_url,
              metadata_url=excluded.metadata_url, retrieved_on=excluded.retrieved_on
        """, m)
        conn.execute("DELETE FROM movie_tag WHERE movie_id=%s", (m["id"],))
        for name in sorted(set(m["tags"])):
            tag = conn.execute("""
                INSERT INTO tag(name) VALUES (%s) ON CONFLICT(name)
                DO UPDATE SET name=excluded.name RETURNING id
            """, (name,)).fetchone()
            conn.execute("INSERT INTO movie_tag VALUES (%s,%s)", (m["id"], tag["id"]))
        conn.execute("DELETE FROM source_comment WHERE movie_id=%s", (m["id"],))
        for comment in m["comments"]:
            conn.execute("INSERT INTO source_comment(source_id,movie_id,excerpt,fetched_url) VALUES (%s,%s,%s,%s)",
                         (comment["source_id"], m["id"], comment["excerpt"], comment["fetched_url"]))
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "import"])
    args = parser.parse_args()
    with connect() as db:
        if args.command == "init":
            init(db)
            print("Schema created.")
        else:
            print("Movies imported:", import_movies(db))
