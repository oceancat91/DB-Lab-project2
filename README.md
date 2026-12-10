# 新豆瓣 · 电影评分与兴趣社区

数据库大作业二。打开电影目录即可浏览《功夫》《无间道》《大闹天宫》。注册后可以标记观影状态、打分和写短评、创建片单、点赞、关注影友与浏览动态。所有业务数据保存在 PostgreSQL。后端采用 Python、Flask 和 psycopg，网页由 Jinja 渲染。

## 本地运行

以下命令在仓库根目录的 PowerShell 中执行。实测 Python 3.13、PostgreSQL 14.24。PostgreSQL 服务应已启动，`bin` 目录中的 `createuser` 和 `createdb` 应在 PATH 中。安装 PostgreSQL 时需包含 `pg_trgm` 扩展文件。重新在线采集还需 curl，使用仓库样本可离线建库和导入。

**1. 安装 Python 依赖**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

**2. 创建专用角色与空数据库**

```powershell
createuser -h 127.0.0.1 -p 5432 -U postgres -P douban_app
createdb -h 127.0.0.1 -p 5432 -U postgres -O douban_app -E UTF8 -T template0 douban_lab
```

按提示设置应用角色的密码。若本机已有专用角色，可直接创建其拥有的空库。示例端口为 5432；自定义端口需同时填入下方连接串。

**3. 配置连接与会话密钥**

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
```

打开本地 `.env`，将生成值填入 `SECRET_KEY`，将 `DATABASE_URL` 中的 `YOUR_DATABASE_PASSWORD` 替换为新角色的密码。URI 密码中的保留字符须按 URL 编码。已有配置的工作副本直接使用原 `.env`。

**4. 建表、导入和启动**

```powershell
.\.venv\Scripts\python database.py init
.\.venv\Scripts\python database.py import
.\.venv\Scripts\python -m flask --app app run --host 127.0.0.1 --port 5052
```

`init` 在空库执行一次，创建 11 张表、索引和统计视图。`import` 可重复执行，更新来源数据并保留用户操作。导入成功显示 `Movies imported: 3`。打开[本地电影目录](http://127.0.0.1:5052/)。在 macOS/Linux 上可用 `python3 -m venv .venv` 和 `.venv/bin/python` 执行相同步骤。

## 演示与验证

1. 游客搜索“无间”，选择“犯罪”，打开《无间道》查看导演、标签、简介、豆瓣分数和短评来源。
2. 注册账号 A，创建片单，再到影片详情标记“看过”、打 4 星并写短评，填推荐语加入片单。“我的记录”可查到三项操作。
3. 在另一浏览器会话注册账号 B，为同一部电影打 2 星，给 A 的短评点赞，再从“影友”进入 A 的页面并关注。B 的“关注动态”会出现 A 的评分。
4. A 把评分改为 5 星，详情页的本站均分从 3.00 变为 3.50，人数仍为 2。删除 A 的评分后变为 2.00、1 人。高分榜按本站评分排序，新库尚无投票时榜单为空。

```powershell
.\.venv\Scripts\python -m pytest -q
```

测试在随机临时 schema 中执行，不需要预先注册账号。已在 PostgreSQL 14.24 上通过全部 12 个集成用例。[测试步骤、输入与实际输出](docs/tests.md)

## 数据来源与复采

`data/movies.json` 包含 3 部电影、8 个不同类型和 6 条短评节选。年份、导演、类型、豆瓣分数取自原站公开摘要，每片一条短评可在该接口核对。中文片名、简介及补充短评取自固定版本的豆瓣 HTML 存档。每条电影保留原条目 URL、摘要 URL、详情来源与读取日期；每条短评保留原编号和来源地址。豆瓣十分制分数与本站五星投票分别展示。[样本与逐条来源](data/movies.json)

```powershell
.\.venv\Scripts\python scripts/collect.py --output .runtime/recollected.json
```

此命令生成新的对照样本。省略 `--output` 可刷新默认 JSON，随后运行 `database.py import` 更新数据库。加 `--live` 会尝试直接读取原站详情；实测详情页遇到访问限制，默认组合使用公开摘要与存档。网络异常或页面校验失败时采集停止。

## 实验文件

- [实验流程](WORKFLOW.md)、[项目行为规范](AGENTS.md)、[逐阶段执行记录](docs/experiment.md)
- [数据库设计、ER 图与字段字典](docs/database.md)、[建表 SQL](schema.sql)、[事务导入入口](database.py)
- [页面与 API 实现](app.py)、[集成测试](tests/test_system.py)
- [AI 提示与修订日志](docs/ai-log.md)、[项目完成报告及核心 API](docs/report.md)
