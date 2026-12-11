# AI 使用日志

## 工具与实际请求

使用 Codex 桌面编程代理，通过 PowerShell、Python、Git、PostgreSQL 和 Flask 测试客户端执行工作。用户提供作业 Markdown、另一项目的 AGENTS.md 和目标仓库地址。

> 阅读大作业二的md文件，设计workflow；参考这份agents文件，为项目设计实验行为规范；结束后用README阐述该项目。实验过程应该严格按照workflow和agent文件执行。[http://github.com/oceancat91/DB-Lab-project2](http://github.com/oceancat91/DB-Lab-project2) 实验完成后将相关文件整理并push到该仓库中

首次交付使用上述任务提示。下面按该提示实际产生的工作记录结果和修改。

|阶段|Codex 生成或执行的内容|实际修订与依据|
|---|---|---|
|流程与规范|WORKFLOW.md 划分五个阶段；AGENTS.md 约定证据、数据库、权限检查及交付范围|把参考规范中的“保留来源”“区分事实与推断”落实为来源地址、真实测试结果与学生贡献边界|
|采集|scripts/collect.py 解析影片和短评，生成 data/movies.json|最初尝试详情页受限，采用固定提交的 HTML。随后实测公开摘要可访问，把元数据与每片一条短评核对到原站；补写两类来源列，重新采集并重跑导入|
|数据库|生成 11 张表、字段字典、Mermaid ER 图、实时统计视图与入库事务|给视图增加未舍入的 rank_average，用于区分展示分相同、精确均值不同的影片；重新核对来源字段与 DDL|
|应用|生成 Flask 路由、Jinja 表单、检索与榜单、个人记录和社区功能|按实际操作检查登录状态、片单所有权与写入令牌；为清空短评正文同步清理点赞|
|核验与交付|生成自动化用例、运行真实数据库测试，检查 HTTP 页面，编写 README、测试记录及完成报告|以断言和实际返回码填写结果；失败的采集尝试与来源调整保留在实验记录中|

## 作者归属与本人复核

我负责数据库约束和本站评分的统计口径。每位用户对每部电影只计一票，改评后按新星级重新计算均分和各档票数。删去最后一票时，评分人数为 0，均分为空。系统完成后，我按这些规则复核了结果。《功夫》的两条评分从 4 星、2 星变为 5 星、2 星时，均分从 3.00 变为 3.50，人数始终为 2。[评分用例与实测结果](tests.md)

我提出参考哔哩哔哩首页重新组织电影发现页，随后又提出调整顶部导航和全站字体。Codex 编写了相应的模板和样式，也承担了采集、SQL、后端与自动测试的编码。具体提示和页面实现见下文。

## 前端改版

用户追加提示：“前端页面 http://127.0.0.1:5052/ 优化，现在太单调且丑了（可以学习bilibili的主页UI设计）”。

Codex 调整了发现页、公共导航与电影详情页。内置 ImageGen 按以下提示生成三幅主题插画，导出为本地 WebP。页面展示的信息仍取自 PostgreSQL。插画是本项目的视觉创作。

- [kung-fu.webp](../static/art/kung-fu.webp) — Use case: illustration-story. A high-end original screenprinted Hong Kong martial arts cinema illustration for a wide web hero, landscape 2:1. Dynamic wide-angle view up into a densely layered 1940s Shanghai tenement courtyard. One airborne martial artist, flowing pale ivory shirt and black trousers, dramatically foreshortened flying kick on the RIGHT half, big swing of coat as he leaps. Rich golden-orange sunlit facades and red shop awnings, laundry between buildings, slashes of indigo ink and warm vermilion motion streaks. Bold graphic graphic-novel linework, meticulously drawn architecture, slightly distressed halftone lithography and tactile paper grain, striking film-festival key art. Cinematic cropping, warm detailed luminous action on the right, left lower area in deep ink shade for later typography. Bleed to edges. No letters, lettering, text, credits, logos, watermark or borders. Not an official poster.
- [infernal-affairs.webp](../static/art/infernal-affairs.webp) — Use case: illustration-story. Wide landscape 2:1 original editorial noir screenprint illustration, Hong Kong police thriller. Two anonymous men in dark suits on opposite sides of a Hong Kong high-rise rooftop in profile, distant dense teal and cyan city skyscrapers, slanted rain and cool haze, one edge catching gold light, crisp moody cyan, cobalt and ink-black color separation. Men positioned toward right, powerful angular composition, tactile grain and hand-inked lithograph shading. Full bleed, evocative stillness, cinematic not cartoon. No text, words, letters, numbers, border, official film still, logo or watermark.
- [monkey-king.webp](../static/art/monkey-king.webp) — Use case: illustration-story. An original wide landscape 2:1 1960s Chinese cel-animation-inspired gouache illustration for a cinema editorial. The Monkey King leaps dynamically with his long golden staff and two sweeping red scarf tails over striking scalloped turquoise heavenly-palace clouds, against a rich coral vermilion and rose sky with stylized gold temple roofs in the lower corners. Hero on right, traditional Chinese opera face paint and yellow tunic, exquisitely crisp irregular brushwork, flat luminous mineral pigments, screenprint paper grain, swirling handpainted shapes. A bold joyous composition, full bleed, no writing, words, Chinese characters, logos, border or watermark.

## 顶栏与字体

用户提出“顶部UI和整体字体可以优化”，随后要求继续。Codex 更新 static/style.css，使用本机开放许可的 Noto Serif SC 和 Noto Sans SC 生成 WOFF2 子集并附许可。手机顶栏将站名与账号、搜索、栏目分行排列，调整电影标题的字重、中文间距和卡片信息字号。在五种视口宽度执行浏览器验证并重跑集成测试。
