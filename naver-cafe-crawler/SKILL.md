---
name: naver-cafe-crawler
description: Crawl Naver Cafe (네이버 카페) board posts — fetch an article list by date range, filter posts by criteria, and fetch article body text. Use when the user wants to scrape a Naver Cafe board's post list or content, or needs guided Naver login to save session cookies.
---

# Naver Cafe Crawler

## Overview

引导用户完成 Naver Cafe 帖子的两阶段爬取：先用 `main.py` 爬列表页信息存入 SQLite，再按需用 `update_content.py` 抓取特定帖子的正文、点赞数、评论数。登录态通过 `save_cookies.py` 引导用户手动登录获取。

三个脚本位于**项目根目录**（与 skill 同项目）：`main.py`、`update_content.py`、`save_cookies.py`。运行命令时工作目录为项目根目录。

## 前置条件

- Python 依赖：`selenium`、`chromedriver_autoinstaller`（仅 `save_cookies.py` / `update_content.py` 需要 Selenium；`main.py` 已改用 JSON API，只需标准库）
- ChromeDriver：`save_cookies.py` / `update_content.py` 需要 ChromeDriver。项目已内置 `driver/chromedriver-win64/chromedriver.exe`（匹配 Chrome 151），脚本会优先用它，避免 `chromedriver_autoinstaller` 联网下载卡住；Chrome 升级后需重新下载对应驱动
- 登录态：`data/naver_cookies.json`。缺失或失效时，先运行 `save_cookies.py` 引导登录
- 环境：Windows，脚本已处理控制台 UTF-8 编码

## 工作流

### 阶段 0：前置检查与登录

1. 检查 `data/naver_cookies.json` 是否存在。缺失时提示用户先登录，运行 `python save_cookies.py`
2. `save_cookies.py` 打开 Chrome 窗口 → 用户在窗口里手动登录 Naver → 脚本自动轮询检测 `NID_AUT`/`NID_SES`（最多等 300 秒）并保存 cookies，无需按回车

### 阶段 1：爬列表页

1. 向用户索要：板块链接 + 时间窗口（起止日期）
   - 板块链接格式：`https://cafe.naver.com/f-e/cafes/<cafe_id>/menus/<menu_id>`，`cafe_id` 为论坛编号、`menu_id` 为板块编号
2. 运行：`python main.py --url "<链接>" --start YYYY-MM-DD --end YYYY-MM-DD`
3. 结果：`data/databases/<cafe_id>.db` 内生成一张表，表名 = 板块韩文名（如 `자유게시판`），字段含 `article_id`、`title`、`date`、`read_count`、`like_count`、`comment_count`、`url`

> `main.py` 直接用 cookies 调 Naver 的 JSON 列表 API（`cafe-boardlist-api/.../articles`），按时间倒序分页抓取、客户端按日期过滤，无需 Selenium，速度快、结构稳。点赞数/评论数（`likeCount`/`commentCount`）也来自该 API，随列表一起入库。

### 阶段 2：询问是否抓全文

- 询问用户：是否需要抓这些帖子的正文、点赞数、评论数？
- 不需要 → 结束
- 需要 → 进入阶段 3

### 阶段 3：筛选并复制到新表

1. 询问筛选标准，支持「日期区间 + 标题关键词 + 阅读量」任意组合，例如：
   - 「2025年5月所有浏览量大于200的帖子」
   - 「所有标题中有 XX 的帖子」
2. 先读库确认表名和 `date` 列格式（`date` 已统一为 `YYYY.MM.DD`）
3. 用 `CREATE TABLE AS SELECT` 复制到新表（新表名由 agent 自动起，如 `筛选_2025年5月_阅读200+`）：

```sql
CREATE TABLE "新表名" AS
SELECT article_id, title, date, read_count, url
FROM "<板块表名>"
WHERE read_count > 200
  AND title LIKE '%关键词%'
  AND date LIKE '2025.05%';
```

4. 复制表只需包含 `article_id` 和 `url`，`content`/`like_count`/`comment_count` 由 `update_content.py` 自动补齐

### 阶段 4：爬全文回写

运行：`python update_content.py --db <cafe_id>.db --table "<新表名>"`
- 只补抓正文 `content`（点赞/评论已在阶段 1 由列表 API 入库，勿用 Selenium 抓，会拿到错误的全 0）
- 按 `article_id` 定位回写
- 可选 `--start`/`--end`（YYYYMM）再过滤
- 自动跳过已抓正文的帖子；会话失效会自动重启浏览器

## 关键注意事项

- **date 列**：列表 API 返回 `writeDateTimestamp`（毫秒时间戳），`main.py` 统一存为 `YYYY.MM.DD`（韩国时区 KST，UTC+9）。筛选时 `date` 列是标准 `YYYY.MM.DD` 格式
- **点赞/评论来自列表 API**：article item 自带 `likeCount`/`commentCount`，`main.py` 已入库；Selenium 在新版页面抓这两个字段几乎全返回 0，不要用
- **正文在 iframe#cafe_main 内**：新版文章页正文容器是 `div.content.CafeViewer`（段落 `se-text-paragraph`），抓取时切 iframe 后取 `.CafeViewer` 全文、截断到「님의 게시글 더보기」。纯图片帖无文本正文，抓不到属正常
- **存储结构**：每论坛一个数据库文件 `data/databases/<cafe_id>.db`；同一论坛的多个板块各占一张表，表名 = 板块韩文名
- **板块表名是韩文**：SQL 引用时用双引号包裹，如 `FROM "자유게시판"`
- **登录态失效**：爬取时若大量帖子缺失，优先怀疑 cookies 过期，引导重新运行 `save_cookies.py`
- **列表页 URL 的 from/to/q/ta 参数已失效**：新版 cafe 前端（`f-e`）忽略这些查询参数，日期过滤靠 API 分页 + 客户端按时间戳过滤实现，勿再依赖旧版 `from=`/`to=` 参数
- **ChromeDriver**：`save_cookies.py`/`update_content.py` 优先用本地 `driver/chromedriver-win64/chromedriver.exe`，联网下载卡住时直接复用本地驱动

## 对话引导

- 能一步到位就一步到位：用户一句话说清「板块 + 时间窗口 + 是否要全文 + 筛选标准」时，直接顺序执行
- 缺信息就分步追问，追问时给出引导和模板，例如：
  - 「请粘贴板块链接（形如 https://cafe.naver.com/f-e/cafes/0000/menus/0）」
  - 「时间窗口的起止日期？（形如 2025-05-01 ~ 2025-05-31）」
  - 「筛选标准？（可组合：日期区间 / 标题关键词 / 阅读量阈值，例如『2025年5月浏览量>200』或『标题含 XX』）」
