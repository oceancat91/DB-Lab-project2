-- 在空数据库中运行。事务由执行入口负责。
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;

CREATE TABLE movie (
    id bigint PRIMARY KEY CHECK (id > 0),
    title text NOT NULL CHECK (btrim(title) <> ''),
    release_year smallint NOT NULL CHECK (release_year BETWEEN 1880 AND 2200),
    directors text NOT NULL CHECK (btrim(directors) <> ''),
    synopsis text NOT NULL CHECK (btrim(synopsis) <> ''),
    source_score numeric(3,1) NOT NULL CHECK (source_score BETWEEN 0 AND 10),
    source_url text NOT NULL UNIQUE,
    fetched_url text NOT NULL,
    metadata_url text NOT NULL,
    retrieved_on date NOT NULL
);
CREATE INDEX movie_title_search ON movie USING gin (title public.gin_trgm_ops);

CREATE TABLE tag (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> '')
);
CREATE TABLE movie_tag (
    movie_id bigint REFERENCES movie ON DELETE CASCADE,
    tag_id integer REFERENCES tag ON DELETE CASCADE,
    PRIMARY KEY (movie_id, tag_id)
);
CREATE INDEX movie_tag_by_tag ON movie_tag(tag_id, movie_id);
CREATE TABLE source_comment (
    source_id bigint PRIMARY KEY,
    movie_id bigint NOT NULL REFERENCES movie ON DELETE CASCADE,
    excerpt text NOT NULL CHECK (btrim(excerpt) <> ''),
    fetched_url text NOT NULL
);
CREATE INDEX source_comment_by_movie ON source_comment(movie_id);

CREATE TABLE member (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username varchar(40) NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_]{3,40}$'),
    nickname varchar(60) NOT NULL CHECK (btrim(nickname) <> ''),
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE mark (
    user_id bigint REFERENCES member ON DELETE CASCADE,
    movie_id bigint REFERENCES movie ON DELETE CASCADE,
    state text NOT NULL CHECK (state IN ('想看','在看','看过')),
    PRIMARY KEY (user_id, movie_id)
);
CREATE TABLE review (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES member ON DELETE CASCADE,
    movie_id bigint NOT NULL REFERENCES movie ON DELETE CASCADE,
    stars smallint NOT NULL CHECK (stars BETWEEN 1 AND 5),
    body varchar(500) NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, movie_id)
);
CREATE INDEX review_by_movie ON review(movie_id, created_at DESC);
CREATE INDEX review_by_author_time ON review(user_id, created_at DESC);
CREATE TABLE review_like (
    user_id bigint REFERENCES member ON DELETE CASCADE,
    review_id bigint REFERENCES review ON DELETE CASCADE,
    PRIMARY KEY (user_id, review_id)
);
CREATE INDEX review_like_by_review ON review_like(review_id);

CREATE TABLE collection (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES member ON DELETE CASCADE,
    name varchar(100) NOT NULL CHECK (btrim(name) <> ''),
    description varchar(500) NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX collection_by_owner ON collection(owner_id);
CREATE TABLE collection_item (
    collection_id bigint REFERENCES collection ON DELETE CASCADE,
    movie_id bigint REFERENCES movie ON DELETE CASCADE,
    note varchar(300) NOT NULL DEFAULT '',
    PRIMARY KEY (collection_id, movie_id)
);
CREATE TABLE follow (
    follower_id bigint REFERENCES member ON DELETE CASCADE,
    followed_id bigint REFERENCES member ON DELETE CASCADE,
    PRIMARY KEY (follower_id, followed_id),
    CHECK (follower_id <> followed_id)
);
CREATE INDEX follow_by_target ON follow(followed_id, follower_id);

CREATE VIEW movie_stats AS
SELECT m.id AS movie_id, avg(r.stars) AS rank_average,
       round(avg(r.stars), 2) AS average, count(r.id) AS votes,
       count(*) FILTER (WHERE r.stars=1) AS star1, count(*) FILTER (WHERE r.stars=2) AS star2,
       count(*) FILTER (WHERE r.stars=3) AS star3, count(*) FILTER (WHERE r.stars=4) AS star4,
       count(*) FILTER (WHERE r.stars=5) AS star5
FROM movie m LEFT JOIN review r ON r.movie_id=m.id GROUP BY m.id;
