"""
Fetch article content and write it back to a table (by table name).

Usage (command line):
  python update_content.py --db 0000.db --table "My Board"

Usage (interactive):
  python update_content.py
  # then follow the prompts for the database file and table name.

Optional date filter (YYYYMM):
  python update_content.py --db 0000.db --table "My Board" --start 202511 --end 202512

Notes:
  - The target table must have url and article_id columns.
  - Only the content column is filled here; like_count / comment_count come
    from the list API (already saved by main.py). Missing columns are added
    automatically.
"""

import sqlite3
import sys
import io
import os
import time
import re
import json
import argparse
from datetime import datetime

# Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import WebDriverException
import chromedriver_autoinstaller # type: ignore
import ssl

COOKIE_FILE = "data/naver_cookies.json"
DB_DIR = "data/databases"

def parse_article_date_to_ym(date_str):
    """Extract '202105' from a date string like '2021.05.15.'."""
    try:
        parts = [p for p in date_str.replace('.', ' ').split() if p.isdigit()]
        if len(parts) >= 2:
            return parts[0] + parts[1].zfill(2)
    except:
        pass
    return None

CHROMEDRIVER_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "driver", "chromedriver-win64", "chromedriver.exe"
)


def _resolve_chromedriver():
    """Use the local chromedriver if present, otherwise auto-install it."""
    if os.path.exists(CHROMEDRIVER_PATH):
        return CHROMEDRIVER_PATH
    try:
        chromedriver_autoinstaller.install()
    except Exception as e:
        print(f"chromedriver 自动安装失败: {e}")
    return None


def setup_driver(debug_mode=False):
    ssl._create_default_https_context = ssl._create_unverified_context
    chrome_options = Options()
    if not debug_mode:
        chrome_options.add_argument('--headless=new')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    
    driver_path = _resolve_chromedriver()
    if driver_path:
        driver = webdriver.Chrome(service=Service(driver_path), options=chrome_options)
    else:
        driver = webdriver.Chrome(options=chrome_options)
    
    # anti-bot detection
    driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
        'source': '''
            delete navigator.__proto__.webdriver;
            window.chrome = {runtime: {}};
            Object.defineProperty(navigator, 'languages', {get: () => ['ko-KR', 'ko']});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        '''
    })
    return driver

def load_naver_cookies(driver, cookie_file):
    try:
        with open(cookie_file, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        # Use the lighter cafe home page to set cookies (nid.naver.com is slow)
        driver.get("https://cafe.naver.com")
        time.sleep(2)
        loaded = 0
        for cookie in cookies:
            try:
                if 'domain' in cookie:
                    cookie['domain'] = cookie['domain'].lstrip('.')
                if 'path' not in cookie:
                    cookie['path'] = '/'
                driver.add_cookie(cookie)
                loaded += 1
            except Exception:
                continue
        print(f"✅ 쿠키 로드 성공 ({loaded}개)")
        return True
    except Exception as e:
        print(f"쿠키 로드 오류: {e}")
        return False


def extract_content(driver, url):
    """Fetch the article body (new cafe: content lives in iframe#cafe_main).

    Returns the body text, or None if not found. Raises on session errors so the
    caller can restart the browser.
    """
    driver.get(url)
    time.sleep(2)

    WebDriverWait(driver, 15).until(
        EC.frame_to_be_available_and_switch_to_it((By.CSS_SELECTOR, "iframe#cafe_main")))

    # wait for the content container to render
    try:
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".CafeViewer, .article_viewer")))
    except Exception:
        pass

    content = None
    # retry a few times: paragraphs may render asynchronously
    for _ in range(3):
        try:
            full_text = ""
            # prefer .CafeViewer full text
            try:
                c = driver.find_element(By.CSS_SELECTOR, ".CafeViewer")
                full_text = c.text.strip()
            except Exception:
                full_text = ""
            # fall back to .article_viewer
            if not full_text:
                try:
                    c = driver.find_element(By.CSS_SELECTOR, ".article_viewer")
                    full_text = c.text.strip()
                except Exception:
                    full_text = ""
            # truncate after "님의 게시글 더보기" (author's other posts)
            m = re.search(r'님의 게시글 더보기', full_text)
            if m:
                full_text = full_text[:m.start()]
            full_text = full_text.strip()
            if full_text:
                content = full_text
                break
        except Exception:
            pass
        time.sleep(1)

    try:
        driver.switch_to.default_content()
    except Exception:
        pass

    return content


def ensure_columns(cursor, table_name):
    """Ensure content / like_count / comment_count columns exist on the table.

    The target table may come from CREATE TABLE AS SELECT, which does not
    carry these result columns, so add any missing ones here.
    """
    cursor.execute(f'PRAGMA table_info("{table_name}")')
    existing = {row[1] for row in cursor.fetchall()}
    additions = [
        ("content", "TEXT"),
        ("like_count", "INTEGER DEFAULT 0"),
        ("comment_count", "INTEGER DEFAULT 0"),
    ]
    for col, col_type in additions:
        if col not in existing:
            cursor.execute(f'ALTER TABLE "{table_name}" ADD COLUMN {col} {col_type}')

def create_logged_in_driver(debug_mode):
    """Start the browser and load the login cookies; return None on failure."""
    driver = setup_driver(debug_mode=debug_mode)
    if not load_naver_cookies(driver, COOKIE_FILE):
        try:
            driver.quit()
        except Exception:
            pass
        return None
    return driver


def main():
    parser = argparse.ArgumentParser(description="지정 테이블의 content, like_count, comment_count 업데이트")
    parser.add_argument("--db", help="SQLite 파일 (예: 0000.db)")
    parser.add_argument("--table", help="크롤링할 테이블명")
    parser.add_argument("--start", "-s", help="시작 연월 (YYYYMM, 예: 202101)")
    parser.add_argument("--end", "-e", help="종료 연월 (YYYYMM, 예: 202106)")
    parser.add_argument("--debug", action="store_true", help="브라우저 창 표시 (디버그 모드)")
    args = parser.parse_args()

    db_file = args.db
    table_name = args.table

    # prompt interactively if db/table missing
    if not db_file or not table_name:
        print("\n--- 대화형 설정 ---")
        if not db_file:
            db_file = input("SQLite 파일 (예: 0000.db): ").strip()
        if not table_name:
            table_name = input("크롤링할 테이블명: ").strip()

    if not db_file or not table_name:
        print("❌ db/table 정보가 필요합니다.")
        return

    # reject double quotes in table name
    if '"' in table_name:
        print('❌ 테이블명에 큰따옴표(")를 포함할 수 없습니다.')
        return

    # validate the date range
    if args.start and len(args.start) != 6:
        print("❌ --start 형식 오류: YYYYMM (예: 202101)")
        return
    if args.end and len(args.end) != 6:
        print("❌ --end 형식 오류: YYYYMM (예: 202106)")
        return

    # put bare filenames into DB_DIR
    if not os.path.dirname(db_file):
        os.makedirs(DB_DIR, exist_ok=True)
        db_file = os.path.join(DB_DIR, db_file)
    
    print("=" * 60)
    print(f"🔥 '{table_name}' 테이블 내용 보충")
    print(f"데이터베이스: {db_file}")
    if args.start and args.end:
        print(f"기간: {args.start} ~ {args.end}")
    else:
        print("전체 데이터 대상")
    print("=" * 60)
    
    # connect to the database
    try:
        conn = sqlite3.connect(db_file)
        cursor = conn.cursor()

        # check the table exists
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        if not cursor.fetchone():
            print(f"❌ 테이블 '{table_name}' 이(가) 존재하지 않습니다.")
            conn.close()
            return

        # add missing result columns
        ensure_columns(cursor, table_name)
        conn.commit()
        
        # select rows by article_id
        cursor.execute(f'''
            SELECT article_id, url, date, like_count, comment_count
            FROM "{table_name}"
            WHERE content IS NULL OR content = ''
            ORDER BY date
        ''')
        all_rows = cursor.fetchall()
        
        # filter in Python (date format is not SQL-friendly)
        if args.start and args.end:
            rows_to_process = []
            for row in all_rows:
                ym = parse_article_date_to_ym(row[2])  # row[2] = date
                if ym and args.start <= ym <= args.end:
                    rows_to_process.append(row)
        else:
            rows_to_process = all_rows
        
        if not rows_to_process:
            print("대상 게시글 없음.")
            return
        
        print(f"총 {len(rows_to_process)}개 게시글 처리 예정")
        
        # start browser (restart on session failure)
        driver = create_logged_in_driver(args.debug)
        if driver is None:
            print("로그인 실패로 종료합니다.")
            return

        updated = 0
        tocheck_ids = set()
        for idx, (aid, url, date_str, db_like, db_cmt) in enumerate(rows_to_process, 1):
            if not url or not str(url).strip() or not aid or not str(aid).strip():
                continue

            print(f"[{idx}/{len(rows_to_process)}] 처리 중: {aid} ({date_str})")

            content = None
            for attempt in range(3):
                try:
                    content = extract_content(driver, url)
                    break
                except WebDriverException as e:
                    print(f"  ⚠️ 세션 오류, 브라우저 재시작 ({str(e)[:60]})")
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    driver = create_logged_in_driver(args.debug)
                    if driver is None:
                        print("  ❌ 브라우저 재시작 실패")
                        break
                except Exception as e:
                    print(f"  ⚠️ 추출 오류: {str(e)[:80]}")
                    break

            if content:
                cursor.execute(
                    f'UPDATE "{table_name}" SET content = ? WHERE article_id = ?',
                    (content, aid))
                conn.commit()
                print(f"  ✅ 본문 업데이트 ({len(content)}자)")
                updated += 1
            else:
                print(f"  ❌ 본문 추출 실패 → {url}")
                tocheck_ids.add(aid)

            time.sleep(1)

        if tocheck_ids:
            print(f"\n🔍 다시 봐야 하는 게시글 (aid): {sorted(tocheck_ids)}")
        else:
            print("\n✅ 모든 게시글 본문 추출 성공")
        try:
            driver.quit()
        except Exception:
            pass
        conn.close()
        print(f"\n🎉 총 {updated}개 게시글 본문 업데이트 완료!")
        
    except Exception as e:
        print(f"❌ 실행 중 오류: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()