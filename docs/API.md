# Naver Cafe List API (reverse-engineered)

The new Naver Cafe frontend (`cafe.naver.com/f-e/...`) is a Next.js SPA. The
article list is rendered in the browser from a JSON API call — it is not
server-rendered into the HTML. `main.py` reuses that same API.

## Endpoint

```
GET https://apis.naver.com/cafe-web/cafe-boardlist-api/v1/cafes/{cafe_id}/menus/{menu_id}/articles
```

Query parameters:

| Param | Meaning |
|---|---|
| `page` | 1-based page number |
| `pageSize` | Articles per page (the UI uses 15; up to 50 works) |
| `sortBy` | `TIME` (newest first) |
| `viewType` | `L` (list view) |

## Required headers

- `Cookie` — your Naver session cookies (`NID_AUT`, `NID_SES`, ...).
- `Referer` — `https://cafe.naver.com/f-e`
- `User-Agent` — a normal browser UA.

## Response shape

```jsonc
{
  "result": {
    "articleList": [
      {
        "type": "ARTICLE",
        "item": {
          "articleId": 696723,
          "cafeId": 10020104,
          "subject": "post title",
          "writeDateTimestamp": 1787811699777,   // ms since epoch
          "readCount": 22,
          "likeCount": 0,
          "commentCount": 0,
          "summary": "text preview",
          "hasImage": true,
          "hasFile": false,
          "hasLink": false,
          "hasMovie": false,
          "hasMap": false,
          "hasPoll": false,
          "hasMusic": false
        }
      }
    ],
    "pageInfo": {}
  }
}
```

## Gotchas

- The **old** URL query params `from`, `to`, `ta`, `q` are **ignored** by the new
  frontend — it always returns the latest posts. Date filtering must be done
  client-side: paginate newest-first and compare `writeDateTimestamp`.
- `likeCount` / `commentCount` come from this API and are stored by `main.py`.
  Do not try to scrape them from the article page via Selenium (returns wrong 0s).
- The board title can be read from the server-rendered page
  `https://cafe.naver.com/f-e/cafes/{cafe_id}/menus/{menu_id}` — it sits inside
  an `<h3>` tag.

## Article URL

```
https://cafe.naver.com/f-e/cafes/{cafe_id}/articles/{article_id}?menuid={menu_id}
```

## Article content (not in this API)

Article body text is **not** available from the list API. It lives on the
article page inside an `iframe#cafe_main`, in the container
`div.content.CafeViewer` (paragraphs use class `se-text-paragraph`).
`update_content.py` switches into that iframe and reads the `.CafeViewer` text,
truncating at the Korean marker `님의 게시글 더보기` (author's other posts).
