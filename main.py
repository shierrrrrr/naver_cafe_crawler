# =====================================================================
# Naver Cafe board scraper (list pages only)
#
# Usage (command line, for technical users):
#   python main.py --url "https://cafe.naver.com/f-e/cafes/0000/menus/3" \
#                  --start 2025-12-01 --end 2025-12-31
#
# Usage (interactive, for non-technical users):
#   python main.py
#   # then follow the prompts to enter the board URL, start date, end date.
#
# Board URL format:
#   https://cafe.naver.com/f-e/cafes/<cafe_id>/menus/<menu_id>
#     <cafe_id> = cafe (forum) number, e.g. 0000
#     <menu_id> = board (menu) number, e.g. 3
#
# Notes:
#   - Login state is read from data/naver_cookies.json (keep it updated via
#     save_cookies.py). Cookies are sent to Naver's JSON list API directly.
#   - Each cafe (forum) gets its own SQLite file named <cafe_id>.db
#     (e.g. 0000.db). Inside it, each board is stored in a table
#     named after the board title (scraped automatically).
#   - Articles are fetched from the cafe board list API, sorted newest
#     first, and filtered client-side by the requested date range.
# =====================================================================

import sys
import io
import os
import json
import re
import time
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone
import sqlite3
import argparse

# Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)


# ===================== Logger =====================
class Logger:
    VERBOSE = 2
    INFO = 1
    QUIET = 0
    level = INFO

    @staticmethod
    def set_level(level):
        Logger.level = level

    @staticmethod
    def debug(msg):
        if Logger.level >= Logger.VERBOSE:
            try:
                print(f"[DEBUG] {msg}")
            except Exception:
                pass

    @staticmethod
    def info(msg):
        if Logger.level >= Logger.INFO:
            try:
                print(msg)
            except Exception:
                pass

    @staticmethod
    def success(msg):
        if Logger.level >= Logger.INFO:
            try:
                print(f"✓ {msg}")
            except Exception:
                pass

    @staticmethod
    def warning(msg):
        try:
            print(f"⚠️ {msg}")
        except Exception:
            pass

    @staticmethod
    def error(msg):
        try:
            print(f"❌ {msg}")
        except Exception:
            pass

    @staticmethod
    def separator(char="=", length=60):
        if Logger.level >= Logger.INFO:
            try:
                print(char * length)
            except Exception:
                pass


# ===================== Config =====================
class Config:
    # JSON list API used by the new cafe UI.
    API_URL_TEMPLATE = (
        "https://apis.naver.com/cafe-web/cafe-boardlist-api/v1/cafes/{cafe_id}"
        "/menus/{menu_id}/articles?page={page}&pageSize={page_size}"
        "&sortBy=TIME&viewType=L"
    )
    # Board page (server-rendered) used to read the board title.
    BOARD_URL_TEMPLATE = "https://cafe.naver.com/f-e/cafes/{cafe_id}/menus/{menu_id}"
    # Canonical article URL.
    ARTICLE_URL_TEMPLATE = (
        "https://cafe.naver.com/f-e/cafes/{cafe_id}/articles/{article_id}"
        "?menuid={menu_id}"
    )

    COOKIE_FILE = "data/naver_cookies.json"
    DB_DIR = "data/databases"
    DB_FILE_TEMPLATE = "{cafe_id}.db"

    PAGE_SIZE = 50
    MAX_PAGES = 2000
    REQUEST_DELAY = 0.5  # seconds between API calls
    HTTP_TIMEOUT = 20
    HTTP_RETRIES = 4  # retry count for transient network errors

    LOG_LEVEL = Logger.INFO


# ===================== Date utilities =====================
# KST (UTC+9)
KST = timezone(timedelta(hours=9))


def parse_cafe_url(url):
    """Extract cafe_id and menu_id from a Naver Cafe board URL.

    Example:
        https://cafe.naver.com/f-e/cafes/0000/menus/3
        -> ("0000", "3")
    """
    m = re.search(r'/cafes/(\d+)/menus/(\d+)', url)
    if m:
        return m.group(1), m.group(2)
    return None, None


def validate_date_str(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def ymd_of(date_str):
    """'2025-12-01' or '2025.12.01' -> '20251201'"""
    return date_str.replace('-', '').replace('.', '')


def ts_to_date_str(ts_ms):
    """Millisecond timestamp -> 'YYYY.MM.DD' (KST)."""
    dt = datetime.fromtimestamp(ts_ms / 1000, KST)
    return dt.strftime('%Y.%m.%d')


# ===================== Database =====================
def init_database(cafe_id):
    os.makedirs(Config.DB_DIR, exist_ok=True)
    db_file = os.path.join(Config.DB_DIR, Config.DB_FILE_TEMPLATE.format(cafe_id=cafe_id))
    conn = sqlite3.connect(db_file)
    return conn


def sanitize_table_name(name):
    name = (name or '').strip()
    if not name:
        return ''
    name = re.sub(r'\s+', '_', name)
    name = re.sub(r'[^\w]', '_', name)
    name = re.sub(r'_+', '_', name)
    return name.strip('_')


def create_board_table(conn, table_name):
    cursor = conn.cursor()
    cursor.execute(f'''CREATE TABLE IF NOT EXISTS "{table_name}" (
        article_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        date TEXT,
        read_count INTEGER DEFAULT 0,
        like_count INTEGER DEFAULT 0,
        comment_count INTEGER DEFAULT 0,
        url TEXT,
        first_scraped TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        update_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.commit()


def save_or_update_article(conn, table_name, article):
    cursor = conn.cursor()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    cursor.execute(f'''
        SELECT title, read_count, date, url, like_count, comment_count
        FROM "{table_name}"
        WHERE article_id = ?
    ''', (article['article_id'],))
    row = cursor.fetchone()

    if row:
        db_title, db_read_count, db_date, db_url, db_like, db_cmt = row
        has_changed = (
            article['title'] != db_title or
            article['read_count'] != (db_read_count or 0) or
            article['date'] != (db_date or '') or
            article['url'] != (db_url or '') or
            article.get('like_count', 0) != (db_like or 0) or
            article.get('comment_count', 0) != (db_cmt or 0)
        )
        if has_changed:
            cursor.execute(f'''UPDATE "{table_name}" SET
                title = ?, date = ?, read_count = ?, url = ?,
                like_count = ?, comment_count = ?, update_time = ?
                WHERE article_id = ?''',
                (article['title'], article['date'],
                 article['read_count'], article['url'],
                 article.get('like_count', 0), article.get('comment_count', 0),
                 now, article['article_id']))
            conn.commit()
            return 'updated'
        return 'unchanged'
    else:
        cursor.execute(f'''INSERT INTO "{table_name}"
            (article_id, title, date, read_count, like_count, comment_count,
             url, first_scraped, update_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (article['article_id'], article['title'],
             article['date'], article['read_count'],
             article.get('like_count', 0), article.get('comment_count', 0),
             article['url'], now, now))
        conn.commit()
        return 'inserted'


# ===================== HTTP helpers =====================
def load_cookie_header():
    if not os.path.exists(Config.COOKIE_FILE):
        return None
    with open(Config.COOKIE_FILE, 'r', encoding='utf-8') as f:
        cookies = json.load(f)
    if not cookies:
        return None
    return '; '.join(f"{c.get('name')}={c.get('value', '')}" for c in cookies)


def http_get_json(url, cookie_header):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36',
        'Referer': 'https://cafe.naver.com/f-e',
        'Accept': 'application/json',
    }
    if cookie_header:
        headers['Cookie'] = cookie_header
    raw = _http_get_raw(url, headers)
    return json.loads(raw)


def _http_get_raw(url, headers, retries=None):
    """GET with retry/backoff for transient network errors."""
    retries = Config.HTTP_RETRIES if retries is None else retries
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=Config.HTTP_TIMEOUT) as resp:
                return resp.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            # Non-retryable: 4xx (except 429) should not be retried.
            if e.code != 429 and 400 <= e.code < 500:
                raise
            last_err = e
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(1.5 * attempt)
    raise last_err


def fetch_board_name(cafe_id, menu_id, cookie_header):
    """Read the board title from the server-rendered board page."""
    url = Config.BOARD_URL_TEMPLATE.format(cafe_id=cafe_id, menu_id=menu_id)
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36',
        'Referer': 'https://cafe.naver.com/f-e',
    }
    if cookie_header:
        headers['Cookie'] = cookie_header
    html = _http_get_raw(url, headers)
    m = re.search(r'<h3[^>]*>([^<]+)</h3>', html)
    return m.group(1).strip() if m else ''


def fetch_articles_page(cafe_id, menu_id, page, cookie_header):
    """Fetch one page of articles from the board list API.

    Returns a list of article dicts with keys:
        article_id, title, date ('YYYY.MM.DD'), read_count, url
    """
    url = Config.API_URL_TEMPLATE.format(
        cafe_id=cafe_id, menu_id=menu_id, page=page, page_size=Config.PAGE_SIZE)
    data = http_get_json(url, cookie_header)
    raw_list = data.get('result', {}).get('articleList', []) or []

    articles = []
    for a in raw_list:
        item = a.get('item') or {}
        aid = item.get('articleId')
        if not aid:
            continue
        ts = item.get('writeDateTimestamp')
        date_str = ts_to_date_str(ts) if ts else ''
        articles.append({
            'article_id': str(aid),
            'title': (item.get('subject') or '').strip(),
            'date': date_str,
            'read_count': item.get('readCount') or 0,
            'like_count': item.get('likeCount') or 0,
            'comment_count': item.get('commentCount') or 0,
            'url': Config.ARTICLE_URL_TEMPLATE.format(
                cafe_id=cafe_id, menu_id=menu_id, article_id=aid),
        })
    return articles


# ===================== Main crawl =====================
def scrape_range(cafe_id, menu_id, table_name, start, end, cookie_header, db_conn):
    start_ymd = ymd_of(start)
    end_ymd = ymd_of(end)

    Logger.separator()
    Logger.info(f"📅 {start} ~ {end} 크롤링 시작 (cafe={cafe_id}, menu={menu_id})")
    Logger.separator()

    total_inserted = 0
    total_updated = 0

    for page in range(1, Config.MAX_PAGES + 1):
        try:
            articles = fetch_articles_page(cafe_id, menu_id, page, cookie_header)
        except urllib.error.HTTPError as e:
            Logger.error(f"페이지 {page} API 오류 (HTTP {e.code})")
            break
        except Exception as e:
            Logger.error(f"페이지 {page} 요청 오류: {e}")
            break

        if not articles:
            Logger.info("게시글 없음. 종료합니다.")
            break

        # Articles are sorted newest-first, so the last one is the oldest.
        oldest_ymd = ymd_of(articles[-1]['date'])

        in_range = [a for a in articles
                    if a['date'] and start_ymd <= ymd_of(a['date']) <= end_ymd]

        inserted = updated = 0
        for art in in_range:
            res = save_or_update_article(db_conn, table_name, art)
            if res == 'inserted':
                inserted += 1
            elif res == 'updated':
                updated += 1

        total_inserted += inserted
        total_updated += updated

        Logger.info(
            f"페이지 {page} 완료 - 범위내: {len(in_range)} (삽입: {inserted}, 업데이트: {updated})"
            f" | 최고글 날짜: {articles[0]['date']} / 최저글 날짜: {articles[-1]['date']}"
        )

        # Stop once we've gone past the requested start date.
        if oldest_ymd < start_ymd:
            Logger.info("요청 기간 이전 글로 진입, 종료합니다.")
            break

        time.sleep(Config.REQUEST_DELAY)

    Logger.separator()
    Logger.success(f"✅ {start} ~ {end} 크롤링 완료")
    Logger.info(f"삽입: {total_inserted}개, 업데이트: {total_updated}개")


# ===================== CLI =====================
def parse_args():
    parser = argparse.ArgumentParser(
        description="Naver Cafe board scraper.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  python main.py --url "https://cafe.naver.com/f-e/cafes/0000/menus/3" '
            "--start 2025-12-01 --end 2025-12-31\n"
            "  python main.py\n"
        ),
    )
    parser.add_argument("--url", help="Board URL")
    parser.add_argument("--start", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", help="End date (YYYY-MM-DD)")
    return parser.parse_args()


def prompt_config(url, start, end):
    print("\n--- Interactive configuration ---")
    if not url:
        url = input("Board URL (e.g. https://cafe.naver.com/f-e/cafes/0000/menus/3): ").strip()
    if not start:
        start = input("Start date (YYYY-MM-DD): ").strip()
    if not end:
        end = input("End date (YYYY-MM-DD): ").strip()
    return url, start, end


def main():
    Logger.set_level(Config.LOG_LEVEL)
    Logger.separator()
    Logger.info("네이버 카페 크롤러 시작 (JSON API)")
    Logger.separator()

    args = parse_args()
    url, start, end = args.url, args.start, args.end

    if not (url and start and end):
        Logger.info("일부 인자가 누락되어 대화형 입력으로 전환합니다.")
        url, start, end = prompt_config(url, start, end)

    cafe_id, menu_id = parse_cafe_url(url)
    if not cafe_id or not menu_id:
        Logger.error(f"URL에서 cafe_id/menu_id를 파싱할 수 없습니다: {url}")
        Logger.error("형식: https://cafe.naver.com/f-e/cafes/<cafe_id>/menus/<menu_id>")
        return

    if not (validate_date_str(start) and validate_date_str(end)):
        Logger.error("날짜 형식이 잘못되었습니다. YYYY-MM-DD 형식을 사용하세요 (예: 2025-12-01).")
        return

    if start > end:
        Logger.error("시작일이 종료일보다 늦을 수 없습니다.")
        return

    cookie_header = load_cookie_header()
    if not cookie_header:
        Logger.warning(f"쿠키 파일({Config.COOKIE_FILE})이 비어있거나 없습니다. 비로그인으로 진행합니다.")

    Logger.info(f"게시판: cafe={cafe_id}, menu={menu_id}")
    Logger.info(f"기간: {start} ~ {end}")

    # Board title -> table name
    board_name = ''
    try:
        board_name = fetch_board_name(cafe_id, menu_id, cookie_header)
    except Exception as e:
        Logger.debug(f"게시판 이름 조회 실패: {e}")

    table_name = sanitize_table_name(board_name)
    if not table_name:
        table_name = f"menu_{menu_id}"
        Logger.warning(f"게시판 이름을 얻지 못해 'menu_{menu_id}' 테이블명을 사용합니다.")
    else:
        Logger.info(f"게시판 이름: {board_name}")

    db_conn = init_database(cafe_id)
    create_board_table(db_conn, table_name)
    Logger.info(f"데이터베이스: {cafe_id}.db / 테이블: {table_name}")
    Logger.separator()

    try:
        scrape_range(cafe_id, menu_id, table_name, start, end, cookie_header, db_conn)
    finally:
        db_conn.close()

    Logger.separator()
    Logger.success("모든 작업 완료!")


if __name__ == "__main__":
    main()
