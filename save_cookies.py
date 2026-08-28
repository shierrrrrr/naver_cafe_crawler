"""
Guide the user through Naver login and save cookies to data/naver_cookies.json.

Usage:
  python save_cookies.py
  # A browser opens; log in to Naver; the script detects login and saves cookies.

Notes:
  - The saved cookies are used by main.py / update_content.py.
  - Login is detected via the NID_AUT and NID_SES cookies.
  - Cookie fields are cleaned so Selenium's add_cookie accepts them.
"""

import sys
import io
import json
import ssl
import time
import os

# Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
import chromedriver_autoinstaller  # type: ignore

COOKIE_FILE = "data/naver_cookies.json"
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


def setup_driver():
    """Start a non-headless Chrome with anti-detection options."""
    ssl._create_default_https_context = ssl._create_unverified_context
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument('--disable-extensions')
    options.add_argument('--no-first-run')
    options.add_argument('--no-service-autorun')
    options.add_argument('--password-store=basic')
    options.add_argument('--ignore-certificate-errors')
    options.add_argument('--ignore-ssl-errors')
    options.add_argument('--allow-insecure-localhost')
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    options.add_experimental_option("excludeSwitches", ["enable-automation", "enable-logging"])
    options.add_experimental_option('useAutomationExtension', False)

    driver_path = _resolve_chromedriver()
    if driver_path:
        driver = webdriver.Chrome(service=Service(driver_path), options=options)
    else:
        driver = webdriver.Chrome(options=options)

    # anti-bot detection: remove the webdriver flag
    driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
        'source': '''
            delete navigator.__proto__.webdriver;
            window.chrome = {runtime: {}};
            Object.defineProperty(navigator, 'languages', {get: () => ['ko-KR', 'ko']});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        '''
    })
    return driver


def clean_cookie(cookie):
    """Keep only the fields Selenium's add_cookie accepts, and clean the domain.

    - Drop fields add_cookie may reject (e.g. sameSite).
    - Drop a None expiry (session cookie) to avoid add_cookie errors.
    - Strip the leading dot from the domain.
    """
    allowed = {'name', 'value', 'domain', 'path', 'secure', 'httpOnly', 'expiry'}
    clean = {k: v for k, v in cookie.items() if k in allowed}
    if clean.get('expiry') is None:
        clean.pop('expiry', None)
    if 'domain' in clean:
        clean['domain'] = clean['domain'].lstrip('.')
    if 'path' not in clean:
        clean['path'] = '/'
    return clean


def has_login(cookies):
    """Return True if both NID_AUT and NID_SES cookies are present and non-empty."""
    kv = {c.get('name'): c.get('value', '') for c in cookies}
    return bool(kv.get('NID_AUT')) and bool(kv.get('NID_SES'))


def main():
    driver = setup_driver()
    try:
        driver.get("https://nid.naver.com/nidlogin.login")
        print("=" * 60)
        print("请在浏览器窗口中登录 Naver")
        print("登录成功后脚本会自动检测并保存 cookies（无需按回车）")
        print("等待超时时间：300 秒")
        print("=" * 60)

        # poll every 2s until NID_AUT / NID_SES are non-empty
        deadline = time.time() + 300
        while time.time() < deadline:
            if has_login(driver.get_cookies()):
                print("✅ 检测到登录态，正在保存 cookies...")
                break
            time.sleep(2)
        else:
            print("⚠️ 等待登录超时，将保存当前 cookies（可能未登录）...")

        cookies = driver.get_cookies()
        cleaned = [clean_cookie(c) for c in cookies]

        os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
        with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cleaned, f, ensure_ascii=False, indent=2)

        if has_login(cookies):
            print(f"✅ 登录成功！cookies 已保存到 {COOKIE_FILE}（共 {len(cleaned)} 个）")
        else:
            print(f"⚠️ 未检测到登录态（缺少 NID_AUT / NID_SES），可能未登录成功。")
            print(f"   已保存当前 cookies 到 {COOKIE_FILE}，若爬取异常请重新运行本脚本登录。")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
