"""凡客TV fktv.me TVBox/影视仓 Spider（带二级分类）。

结构经浏览器实测（2026-12-13）：
- 一级分类：电影6/movie、电视剧5/tv、动漫7/comic、综艺4/zy、
  短剧9/short_tv、纪录片8/jlp、电影解说11/js（直播 /live 未纳入）
- 列表：/category/{cat}/{cat}/position/{slug}，每页 32 条，
  总数文案「共有 N 个筛选结果」，分页
  /category/{cat}/{cat}/position/{slug}/page/{n}/position/{slug}
- 二级：/category/{cat}/{cat}/tag/{tag}/{tag}/position/{slug}
  （tag id 取自各频道「更多」链接，硬编码见 SUBCATEGORIES）
- 筛选：年份 /year/{yyyy}/、语言 /language/{id}/（国语1..其他语8）、
  排序 /order/hot 人气、/order/ranking 收藏
- 详情：/movie/{16位hex}/{拼音slug}，详情即播放页，集数/线路为
  button，播放地址 JS 异步获取；playerContent 先现抓详情页提取
  m3u8/mp4，提取不到交壳嗅探详情页（parse:1）。
- 搜索：/channel?keywords={kw}（由演员链接形态推断，未提交验证）
注意：页面有 SPA 式加载，初始 HTML 是否含完整列表未验证；
解析同时兼容普通 HTML 卡片与内嵌 JSON 中的 /movie/ 链接。
"""
import html as _html
import json
import math
import re
from urllib.parse import quote, urljoin

try:
    import requests as _requests
except Exception:
    _requests = None


class Spider:
    NAME = "凡客TV"
    HOST = "https://fktv.me"

    # type_id 用 slug，cat 为站点内部 category id
    CATEGORIES = [
        {"type_id": "movie", "type_name": "电影", "cat": 6},
        {"type_id": "tv", "type_name": "电视剧", "cat": 5},
        {"type_id": "comic", "type_name": "动漫", "cat": 7},
        {"type_id": "zy", "type_name": "综艺", "cat": 4},
        {"type_id": "short_tv", "type_name": "短剧", "cat": 9},
        {"type_id": "jlp", "type_name": "纪录片", "cat": 8},
        {"type_id": "js", "type_name": "电影解说", "cat": 11},
    ]

    # 二级分类 [(显示名, tag id)]，tag=0 表示最新更新（无 tag 段）
    SUBCATEGORIES = {
        "movie": [("最新更新", 0), ("喜剧片", 299), ("爱情片", 302),
                  ("动作片", 308), ("战争片", 337), ("犯罪片", 318),
                  ("奇幻片", 330), ("科幻片", 327)],
        "tv": [("最新更新", 0), ("国产剧", 296), ("港剧", 324),
               ("台剧", 314), ("韩剧", 325), ("欧美剧", 295),
               ("泰剧", 311)],
        "comic": [("最新更新", 0), ("国产动漫", 326), ("日本动漫", 307),
                  ("欧美动漫", 323)],
        "zy": [("最新更新", 0), ("国产综艺", 316), ("港台综艺", 336),
               ("韩国综艺", 328), ("日本综艺", 356), ("其他综艺", 365)],
        "short_tv": [("最新", 0), ("穿越", 321), ("甜宠", 301),
                     ("逆袭", 300), ("重生", 309)],
        "jlp": [("最新更新", 0)],
        "js": [("最新更新", 0)],
    }

    YEARS = [str(y) for y in range(2026, 2016, -1)]
    LANGUAGES = [("国语", "1"), ("粤语", "2"), ("英语", "3"),
                 ("韩语", "4"), ("日语", "5"), ("法语", "6"),
                 ("泰语", "7"), ("其他语", "8")]
    ORDERS = [("添加时间", ""), ("人气高低", "hot"), ("收藏最多", "ranking")]
    PAGE_SIZE = 32

    def __init__(self):
        self.site = self.HOST.rstrip("/")
        self.name = self.NAME
        self.header = {
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Mobile Safari/537.36"
            ),
            "Referer": self.site + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        self.s = self.session = self.sess = (
            _requests.Session() if _requests else None
        )
        self._extend = {}

    # ---------- 壳契约 ----------
    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts")) or "m3u8" in u

    def destroy(self):
        pass

    def action(self, action):
        return {}

    def init(self, extend=""):
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                data = json.loads(extend)
                if isinstance(data, dict):
                    self._extend = data
            except Exception:
                pass

    # ---------- 基础工具 ----------
    def _get(self, url, referer=None):
        url = quote(str(url), safe=":/?&=#%@!$'()*+,;[]~._-")
        headers = dict(self.header)
        if referer:
            headers["Referer"] = referer
        if self.s is not None:
            try:
                resp = self.s.get(url, headers=headers, timeout=12,
                                  allow_redirects=True)
                if resp.status_code < 400:
                    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                        resp.encoding = resp.apparent_encoding or "utf-8"
                    return resp.text
            except Exception:
                pass
        try:
            import urllib.request

            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, "ignore")
        except Exception:
            return ""

    def _u(self, url, base=None):
        if not url:
            return ""
        return urljoin(base or (self.site + "/"),
                       _html.unescape(str(url).strip()))

    @staticmethod
    def _clean(text):
        return re.sub(r"\s+", " ",
                      _html.unescape(re.sub(r"<[^>]+>", "", text or ""))).strip()

    def _cat_of(self, tid):
        for c in self.CATEGORIES:
            if c["type_id"] == tid:
                return c["cat"]
        return 6

    def _list_url(self, tid, pg, extend):
        cat = self._cat_of(tid)
        extend = extend or {}
        url = "%s/category/%s/%s" % (self.site, cat, cat)
        tag = str(extend.get("sub") or "0")
        if tag and tag != "0":
            url += "/tag/%s/%s" % (tag, tag)
        year = str(extend.get("year") or "")
        if year:
            url += "/year/%s" % year
        language = str(extend.get("language") or "")
        if language:
            url += "/language/%s" % language
        url += "/position/%s" % tid
        order = str(extend.get("order") or "")
        if order:
            url += "/order/%s" % order
        if pg and int(pg) > 1:
            url += "/page/%s/position/%s" % (pg, tid)
        return url

    # ---------- 分类与二级分类 ----------
    def _filters(self):
        filters = {}
        for c in self.CATEGORIES:
            tid = c["type_id"]
            rows = []
            subs = self.SUBCATEGORIES.get(tid) or []
            if len(subs) > 1:
                rows.append({
                    "key": "sub", "name": "分类",
                    "value": [{"n": name, "v": str(tag)} for name, tag in subs],
                })
            rows.append({
                "key": "year", "name": "年份",
                "value": [{"n": "全部年份", "v": ""}]
                + [{"n": y, "v": y} for y in self.YEARS],
            })
            rows.append({
                "key": "language", "name": "语言",
                "value": [{"n": "全部语言", "v": ""}]
                + [{"n": name, "v": vid} for name, vid in self.LANGUAGES],
            })
            rows.append({
                "key": "order", "name": "排序",
                "value": [{"n": name, "v": vid} for name, vid in self.ORDERS],
            })
            filters[tid] = rows
        return filters

    def homeContent(self, filter=False):
        classes = [{"type_id": c["type_id"], "type_name": c["type_name"]}
                   for c in self.CATEGORIES]
        result = {"class": classes, "filters": self._filters(), "list": []}
        html_text = self._get(self.site + "/")
        result["list"] = self._items(html_text, self.site + "/")[:32]
        return result

    def homeVideoContent(self):
        html_text = self._get(self.site + "/")
        return {"list": self._items(html_text, self.site + "/")}

    # ---------- 列表解析 ----------
    def _items(self, html_text, base_url):
        if not html_text:
            return []
        # Next.js RSC 注水数据：{"item":{...}}，字段 name/img_y/canonical_path
        rsc = html_text.replace('\\"', '"').replace("\\/", "/")
        rsc_items, rsc_seen = [], set()
        for chunk in re.split(r'\{"item":\{', rsc)[1:]:
            seg = chunk[:3000]
            def _field(key, seg=seg):
                m = re.search(r'"%s":"([^"]*)"' % key, seg)
                return m.group(1) if m else ""
            path = _field("canonical_path")
            name = _field("name")
            if not path or not name or path in rsc_seen:
                continue
            rsc_seen.add(path)
            pic = _field("img_y_source") or _field("img_y") or _field("img_x_source")
            remark = " ".join(x for x in (_field("area"), _field("language"),
                                          _field("release_at")) if x)
            rsc_items.append({
                "vod_id": self._u(path, base_url),
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remark,
            })
        if rsc_items:
            return rsc_items
        text = html_text.replace("\\/", "/")
        items, seen = [], set()
        # 卡片三锚点同 href，按详情 href 去重；封面取 data-src 优先
        pattern = re.compile(
            r'<a[^>]+href=["\']([^"\']*/movie/[0-9a-f]{16}/[^"\']*)["\'][^>]*>'
            r"([\s\S]{0,2000}?)</a>",
            re.I,
        )
        for href, inner in pattern.findall(text):
            url = self._u(href, base_url)
            if url in seen:
                continue
            pic = ""
            bg = re.search(r"background-image\s*:\s*url\(['\"]?([^'\")]+)", inner, re.I)
            if bg and not bg.group(1).startswith("data:"):
                pic = self._u(bg.group(1), base_url)
            img = re.search(r"<img[^>]+>", inner, re.I)
            if img:
                for attr in ("data-src", "data-original", "data-lazy-src", "src"):
                    m = re.search(attr + r'=["\']([^"\']+)["\']', img.group(0), re.I)
                    if m and not m.group(1).startswith("data:"):
                        pic = pic or self._u(m.group(1), base_url)
                        break
                alt = re.search(r'alt=["\']([^"\']+)["\']', img.group(0), re.I)
            else:
                alt = None
            title = self._clean(inner)
            if alt:
                title = re.sub(r"-(电影|连续剧|电视剧|动漫|综艺|短剧|纪录片|电影解说)封面$",
                               "", self._clean(alt.group(1))) or title
            if not title:
                continue
            seen.add(url)
            remark_m = re.search(r"(今日更新\s*\d+\s*集|更新至\d+集|\d{4})", inner)
            items.append({
                "vod_id": url,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": remark_m.group(1) if remark_m else "",
            })
        if items:
            return items
        # 兜底：内嵌 JSON 里的详情链接（SPA 数据）
        for href in re.findall(r'(/movie/[0-9a-f]{16}/[A-Za-z0-9_-]+)', text):
            url = self._u(href, base_url)
            if url in seen:
                continue
            seen.add(url)
            items.append({"vod_id": url, "vod_name": href.rsplit("/", 1)[-1],
                          "vod_pic": "", "vod_remarks": ""})
        return items

    def _pagecount(self, html_text, pg, count):
        m = re.search(r"共有\s*(\d+)\s*个筛选结果", html_text or "")
        if m:
            return max(1, math.ceil(int(m.group(1)) / self.PAGE_SIZE)), int(m.group(1))
        return (pg + 1 if count >= self.PAGE_SIZE else pg), count

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        url = self._list_url(str(tid), pg, extend or {})
        html_text = self._get(url)
        vod_list = self._items(html_text, url)
        pagecount, total = self._pagecount(html_text, pg, len(vod_list))
        return {
            "list": vod_list,
            "page": pg,
            "pagecount": pagecount,
            "limit": max(self.PAGE_SIZE, len(vod_list)),
            "total": total,
        }

    # ---------- 详情 ----------
    def detailContent(self, ids):
        url = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        url = self._u(str(url or "").strip())
        html_text = self._get(url)
        title_m = re.search(r"<title>([^<]+)</title>", html_text or "")
        title = self._clean(title_m.group(1)) if title_m else ""
        title = re.sub(r"[-_|].*$", "", title).strip()
        pic_m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            html_text or "",
        )
        desc_m = re.search(
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)',
            html_text or "",
        )
        # 集数：更新至N集 / 共N集；无则单集
        ep_count = 1
        for pattern in (r"更新至(\d+)集", r"共(\d+)集", r"(\d+)集全"):
            m = re.search(pattern, html_text or "")
            if m:
                ep_count = max(1, int(m.group(1)))
                break
        lines = ["海外线路", "国内线路"] if "国内线路" in (html_text or "") else [self.name]
        play_from = "$$$".join(lines)
        play_url = "$$$".join(
            "#".join("%s$%s?ep=%s" % (ep, url, ep)
                     for ep in range(1, ep_count + 1))
            for _ in lines
        )
        return {
            "list": [{
                "vod_id": url,
                "vod_name": title,
                "vod_pic": self._u(pic_m.group(1), url) if pic_m else "",
                "vod_content": self._clean(desc_m.group(1)) if desc_m else "",
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            }]
        }

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        url = "%s/channel?keywords=%s" % (self.site, quote(str(key), safe=""))
        html_text = self._get(url)
        vod_list = self._items(html_text, url)
        return {
            "list": vod_list,
            "page": pg,
            "pagecount": pg,
            "limit": max(self.PAGE_SIZE, len(vod_list)),
            "total": len(vod_list),
        }

    # ---------- 播放 ----------
    def playerContent(self, flag, ids, vipFlags=None):
        url = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        url = self._u(str(url or "").strip())
        header = dict(self.header)
        header["Referer"] = self.site + "/"
        if not url:
            return {"parse": 0, "url": "", "header": header}
        if self.isVideoFormat(url):
            return {"parse": 0, "url": url, "header": header}
        html_text = self._get(url)
        candidates = re.findall(
            r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*)',
            (html_text or "").replace("\\/", "/"),
        )
        candidates = [c for c in candidates
                      if not re.search(r"(preview|trailer|sample)", c, re.I)]
        if candidates:
            candidates.sort(key=lambda c: (".m3u8" in c, "1080" in c), reverse=True)
            return {"parse": 0, "url": candidates[0], "header": header}
        # 播放地址 JS 异步获取，静态页无直链时交壳嗅探详情页
        return {"parse": 1, "url": url, "header": header}

    def localProxy(self, param):
        url = param.get("url", "") if isinstance(param, dict) else ""
        if not url:
            return [403, "text/plain", b"", None]
        if self.s is not None:
            try:
                resp = self.s.get(url, headers=self.header, timeout=15)
                return [resp.status_code,
                        resp.headers.get("Content-Type", "application/octet-stream"),
                        resp.content, None]
            except Exception:
                pass
        return [500, "text/plain", b"", None]
