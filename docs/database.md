# PostgreSQL 数据库设计

## 业务边界

电影是浏览和互动的共同对象，以豆瓣条目号标识。导演字段保存来源页的署名顺序，本实验只展示导演。类型参与筛选，一个标签用于多部影片，因此拆为实体与关联表。用户可以只标记、只打分或在打分时附短评。把观看状态独立出来可以删除评分而保留“看过”。点赞针对可编辑的本地短评，其稳定 ID 使编辑正文后点赞仍归属于原评。来源短评缺少本地账号，单独保存节选及原编号。

## 实体关系

```mermaid
erDiagram
    movie ||--o{ movie_tag : classified
    tag ||--o{ movie_tag : labels
    movie ||--o{ source_comment : quotes
    member ||--o{ mark : marks
    movie ||--o{ mark : marked
    member ||--o{ review : writes
    movie ||--o{ review : receives
    member ||--o{ review_like : likes
    review ||--o{ review_like : receives
    member ||--o{ collection : owns
    collection ||--o{ collection_item : contains
    movie ||--o{ collection_item : included
    member ||--o{ follow : follower
    member ||--o{ follow : followed
```

## 字段字典

全部字段必填，复合主键的每一列也隐含 NOT NULL。以下“自增”指 GENERATED ALWAYS AS IDENTITY。所有外键均指向所列实体主键，删除父记录时级联删除依赖行。删除片单只删除该片单的收录关系。

|表|字段、类型和含义|键及其他约束|
|---|---|---|
|movie|id bigint 豆瓣条目号；title text 片名；release_year smallint 年份；directors text 导演署名；synopsis text 简介节选；source_score numeric(3,1) 来源十分制分数；source_url text 原条目链接；fetched_url text 简介与片名详情页地址；metadata_url text 豆瓣摘要接口地址；retrieved_on date 读取日期|id 主键且大于 0；原链接唯一；片名、导演、简介非空白；年份 1880–2200；来源分 0–10|
|tag|id integer 自增；name text 类型名|id 主键；名称唯一、非空白|
|movie_tag|movie_id bigint 影片；tag_id integer 类型|两列分别外键到 movie、tag，联合主键|
|source_comment|source_id bigint 豆瓣短评号；movie_id bigint 影片；excerpt text 节选；fetched_url text 节选来源|source_id 主键；movie_id 外键到 movie；节选非空白|
|member|id bigint 自增；username varchar(40) 登录名；nickname varchar(60) 显示名；password_hash text 加盐密码哈希；created_at timestamptz 注册时间|id 主键；登录名唯一，3–40 位小写字母、数字或下划线；昵称非空白；时间默认 now()|
|mark|user_id bigint 用户；movie_id bigint 影片；state text 观看状态|用户和影片分别外键到 member、movie，联合主键；state 仅取想看、在看、看过|
|review|id bigint 自增；user_id bigint 作者；movie_id bigint 影片；stars smallint 星级；body varchar(500) 短评；created_at timestamptz 首次发表时间|id 主键；作者和影片分别外键到 member、movie，组合唯一；1–5 星；正文默认空串表示仅评分；时间默认 now()|
|review_like|user_id bigint 点赞者；review_id bigint 被赞短评|分别外键到 member、review，联合主键|
|collection|id bigint 自增；owner_id bigint 创建者；name varchar(100) 片单名；description varchar(500) 简介；created_at timestamptz 创建时间|id 主键；创建者外键到 member；名称非空白；简介默认空串；时间默认 now()|
|collection_item|collection_id bigint 片单；movie_id bigint 影片；note varchar(300) 推荐语|分别外键到 collection、movie，联合主键；推荐语默认空串|
|follow|follower_id bigint 发起者；followed_id bigint 被关注者|均外键到 member，联合主键；两端不得相同|

## 查询与一致性

- 片名子串检索使用 ILIKE 和 pg_trgm 的 GIN 索引。极短关键词及小表可能顺序扫描。标签名称的唯一索引先定位标签，movie_tag(tag_id, movie_id) 反向找影片。
- review 的用户与影片唯一键防止重复打分。按影片和发表时间的索引服务详情页，按作者和时间的索引服务关注动态。mark、follow 的联合主键支持个人记录与关注列表。follow 的反向索引服务粉丝列表。
- 片单按创建者查，收录按片单查。来源短评和点赞分别按影片、短评索引。唯一键和主键由 PostgreSQL 创建 B-tree 索引。
- movie_stats 用 LEFT JOIN 保留零票电影，COUNT(review.id) 得人数，AVG(stars) 得本站平均分，五个 FILTER 得各星级人数。无票显示“暂无评分”，各档为零。榜单只取有票影片，按未舍入平均值排序，同分按人数、条目号排序。豆瓣快照分数独立展示。
- 点赞数查询时聚合。删除评分级联清理点赞；清空正文时同时清理对应点赞。导入时按条目更新来源元数据和来源关联，在同一事务提交，保留本地评分、状态与片单。
