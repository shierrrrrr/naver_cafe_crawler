# Naver Cafe Crawler

爬取 Naver Cafe（네이버 카페）论坛板块的帖子——文章列表与正文。

Crawl Naver Cafe (네이버 카페) board posts — article lists and article body text.

- 中文：[见下文](#中文) ｜ English: [see below](#english)

---

## 中文

> **免责声明**：本工具依赖 Naver 未公开、无文档的接口，仅供个人/学习用途。它可能随时失效，也可能违反 Naver 服务条款。请负责任地使用、保持低频，风险自负。切勿分享你的 cookies 文件。

### 简介

| 脚本 | 用途 |
|---|---|
| `main.py` | 抓取板块文章列表（标题、日期、浏览/点赞/评论数、URL）存入 SQLite，按日期区间过滤。直接调用 JSON 列表 API，无需 Selenium。 |
| `update_content.py` | 抓取一组帖子的正文（Selenium）。 |
| `save_cookies.py` | 打开浏览器登录 Naver 并保存会话 cookies（爬取前必须先做）。 |

### 给开发者

#### 1. 环境要求

- Python 3.9+
- Google Chrome
- `pip install -r requirements.txt`

#### 2. ChromeDriver

`save_cookies.py` 和 `update_content.py` 使用 Selenium，需要一个与你安装的 Chrome 版本匹配的 ChromeDriver。

- 脚本会优先使用本地 `driver/chromedriver-win64/chromedriver.exe`（若存在）；否则通过 `chromedriver_autoinstaller` 自动下载。
- 若自动下载卡住（可能因网络/TLS 问题），请从 <https://googlechromelabs.github.io/chrome-for-testing/> 下载匹配的 ChromeDriver，放到 `driver/chromedriver-win64/chromedriver.exe`。

#### 3. 用法

```bash
# 1) 登录并保存 cookies（会打开 Chrome 窗口，自动检测登录）
python save_cookies.py

# 2) 抓取某个板块在指定日期区间的文章列表
python main.py --url "https://cafe.naver.com/f-e/cafes/<cafe_id>/menus/<menu_id>" \
               --start 2025-12-01 --end 2025-12-31

# 3) （可选）抓取某张表的正文
python update_content.py --db <cafe_id>.db --table "<表名>"
```

三个脚本在不带参数运行时也支持交互式输入。

#### 4. 数据存放

- `data/naver_cookies.json` — 会话 cookies（由 `save_cookies.py` 生成，已 git-ignore）。
- `data/databases/<cafe_id>.db` — 每个论坛一个 SQLite 文件；每个板块是一张以韩文标题命名的表。

#### 5. 常见问题

- **帖子缺失/为空** — cookies 可能已过期，重新运行 `save_cookies.py`。
- **ChromeDriver 版本不匹配** — 更新 `driver/chromedriver-win64/chromedriver.exe` 以匹配你的 Chrome 版本。
- **列表 API 变更** — 参见 `docs/API.md`；端点和字段可能需要更新。

### 给非开发者

把仓库里的 `naver-cafe-crawler/` 目录（内含 `SKILL.md`）交给支持 skill 的 agent。两种用法：

- **在项目里直接用**：clone 本仓库后，在项目目录里让 agent 读 `naver-cafe-crawler/SKILL.md`，agent 会按工作流引导你登录、爬取、抓正文（脚本就在同目录，直接可跑）。
- **装到 agent 的 skill 目录**（跨项目可用，但脚本仍需在项目目录里运行）：

  | Agent | 项目级目录 | 用户级目录 |
  |---|---|---|
  | Codex | `.agents/skills/naver-cafe-crawler/` | `~/.agents/skills/naver-cafe-crawler/` |
  | Claude Code | `.claude/skills/naver-cafe-crawler/` | `~/.claude/skills/naver-cafe-crawler/` |
  | Cursor | `.cursor/skills/naver-cafe-crawler/` | `~/.cursor/skills/naver-cafe-crawler/` |
  | WorkBuddy / CodeBuddy | `.workbuddy/skills/naver-cafe-crawler/` | — |

### 目录结构

```
main.py              # 列表爬取（JSON API，无需 Selenium）
update_content.py    # 正文爬取（Selenium）
save_cookies.py      # 登录辅助（Selenium）
naver-cafe-crawler/  # agent skill（标准 Agent Skills 结构）
requirements.txt
docs/API.md          # 逆向整理的 API 参考
data/                # 运行时：cookies + SQLite（git-ignored）
driver/              # ChromeDriver（git-ignored）
```

### 免责声明

本工具仅供个人/学习用途。它依赖 Naver 未公开、无文档的接口，可能随时变更或失效。高频爬取可能触发 Naver 的反爬措施（封 cookies 或账号）。请遵守 Naver 服务条款与适用法律，尊重他人帖子的隐私。

---

## English

> **Disclaimer**: This project relies on an unofficial, undocumented Naver API
> for personal/educational use only. It may break at any time and may violate
> Naver's terms of service. Use it responsibly, at low frequency, and at your
> own risk. Never share your cookies file.

### What it does

| Script | Purpose |
|---|---|
| `main.py` | Fetch a board's article list (title, date, read/like/comment counts, URL) into SQLite, filtered by a date range. Uses the JSON list API directly — no Selenium. |
| `update_content.py` | Fetch article body text for a set of posts (Selenium). |
| `save_cookies.py` | Open a browser to log in to Naver and save session cookies (required before crawling). |

### For developers

#### 1. Requirements

- Python 3.9+
- Google Chrome
- `pip install -r requirements.txt`

#### 2. ChromeDriver

`save_cookies.py` and `update_content.py` use Selenium and need a ChromeDriver that matches your installed Chrome version.

- The scripts use a local `driver/chromedriver-win64/chromedriver.exe` if it
  exists; otherwise they auto-download one via `chromedriver_autoinstaller`.
- If the auto-download hangs (it can, due to network/TLS issues), download the
  matching ChromeDriver from <https://googlechromelabs.github.io/chrome-for-testing/>
  and place it at `driver/chromedriver-win64/chromedriver.exe`.

#### 3. Usage

```bash
# 1) Log in and save cookies (opens a Chrome window; auto-detects login)
python save_cookies.py

# 2) Crawl a board's article list for a date range
python main.py --url "https://cafe.naver.com/f-e/cafes/<cafe_id>/menus/<menu_id>" \
               --start 2025-12-01 --end 2025-12-31

# 3) (Optional) Fetch article body text for a table
python update_content.py --db <cafe_id>.db --table "<table name>"
```

All three scripts also support interactive prompts when run without arguments.

#### 4. Data layout

- `data/naver_cookies.json` — session cookies (created by `save_cookies.py`,
  git-ignored).
- `data/databases/<cafe_id>.db` — one SQLite file per cafe; each board is a
  table named after its Korean title.

#### 5. Troubleshooting

- **Empty / missing posts** — the cookies likely expired; re-run `save_cookies.py`.
- **ChromeDriver mismatch** — update `driver/chromedriver-win64/chromedriver.exe`
  to match your Chrome version.
- **List API changed** — see `docs/API.md`; the endpoint or fields may need updating.

### For non-developers

Hand the `naver-cafe-crawler/` directory (containing `SKILL.md`) to an agent that
supports skills. Two ways to use it:/n
- **Use it inside the repo**: after cloning, point the agent at
  `naver-cafe-crawler/SKILL.md`; the agent follows the workflow to guide login,
  crawling, and content fetching (the scripts live in the same repo).
- **Install into the agent's skills directory** (available across projects, but
  the scripts must still be run from the repo):

  | Agent | Project-level | User-level |
  |---|---|---|
  | Codex | `.agents/skills/naver-cafe-crawler/` | `~/.agents/skills/naver-cafe-crawler/` |
  | Claude Code | `.claude/skills/naver-cafe-crawler/` | `~/.claude/skills/naver-cafe-crawler/` |
  | Cursor | `.cursor/skills/naver-cafe-crawler/` | `~/.cursor/skills/naver-cafe-crawler/` |
  | WorkBuddy / CodeBuddy | `.workbuddy/skills/naver-cafe-crawler/` | — |

### Project layout

```
main.py              # list crawler (JSON API, no Selenium)
update_content.py    # article body crawler (Selenium)
save_cookies.py      # login helper (Selenium)
naver-cafe-crawler/  # agent skill (standard Agent Skills layout)
requirements.txt
docs/API.md          # reverse-engineered API reference
data/                # runtime: cookies + SQLite (git-ignored)
driver/              # ChromeDriver (git-ignored)
```

### Disclaimer

This tool is for personal/educational use only. It relies on an undocumented
Naver API that may change or break without notice. High-frequency crawling may
trigger Naver's anti-bot measures (cookie or account bans). Comply with Naver's
terms of service and applicable laws, and respect the privacy of other users'
posts.
