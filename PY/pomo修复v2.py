# -*- coding: utf-8 -*-
"""POMO4K 点播源（FongMi 影视TV Python 爬虫）。

站方播放页已改版：多数影片的 route1Data/route2Data 为空数组，
改走自动搜索模式（hasDbContent=false），由
/content/plugins/plyr_player/api.php?type=auto_search&wd=<片名>
返回各来源的 play_url（标准 $$$ / # / $ 格式）。
旧版只读 route 数据，所以详情页没有任何播放线路、播不了。

本版做法：
1. 详情先用片名调用 auto_search，精确匹配片名（容忍「片名+年份」），
   默认来源（西瓜）排最前，其余来源保留为可切换线路。
2. 同一来源有分享页与 m3u8 直链两条路由时只留直链（与站方播放器一致）。
3. 集数 ID 直接编码播放网址，playerContent 不必再重搜一次；
   同时兼容旧版「vid-线路-集数序号」形式的历史播放 ID。
4. auto_search 无结果时才回退读播放页：后台手动添加的 route 数据，
   或播放页给的 searchKeyword 再搜一次。
5. 网络优先用新版规范的 self.net.req，旧版 self.fetch 兜底。
"""
import sys
import re
import json
import time
import html as html_lib
from urllib.parse import quote, unquote, urlsplit

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider:
        """本机测试用的兜底基类；App 内会用真正的 base.spider.Spider。"""
        def fetch(self, url, headers=None, **kw):
            import requests as rq
            kw.pop('timeout', None)
            r = rq.get(url, headers=headers, timeout=20, **kw)
            r.encoding = 'utf-8'
            return r

HOST = "https://pomo.mom"
API = HOST + "/content/plugins/plyr_player/api.php"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
CATEGORIES = {"huayurm": "华语热门", "jiating": "家庭影院", "donghuadadiany": "动画大电影", "lengmenjiapian": "冷门佳片", "paihangbang": "TOP250", "sort/12": "蓝光原盘", "dianshiju": "剧集"}
DIRECT_SUFFIXES = (".m3u8", ".mp4", ".mkv", ".flv", ".mpd", ".ts")
MEDIA_FORMATS = {".m3u8": "application/x-mpegURL", ".mpd": "application/dash+xml",
                 ".mp4": "video/mp4", ".mkv": "video/x-matroska", ".flv": "video/x-flv"}


class Spider(BaseSpider):
    def init(self, extend=""):
        self.extend = extend
        self._detail_cache = {}

    # ---------- 网络 ----------
    def _get(self, url, referer=""):
        headers = {"User-Agent": UA,
                   "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                   "Referer": referer or (HOST + "/")}
        for attempt in range(3):
            text = self._get_once(url, headers)
            if text:
                return text
            if attempt < 2:
                time.sleep(0.5)
        return ""

    def _get_once(self, url, headers):
        # 新版规范：self.net.req 返回 {code, headers, content, error}
        net = getattr(self, "net", None)
        if net is not None and hasattr(net, "req"):
            try:
                resp = net.req(url, {"headers": headers, "timeout": 15000, "callTimeout": 20000})
                if isinstance(resp, dict):
                    if resp.get("error") or not (200 <= int(resp.get("code") or 0) < 400):
                        return ""
                    content = resp.get("content") or ""
                else:
                    if not (200 <= int(getattr(resp, "code", 0) or 0) < 400):
                        return ""
                    content = getattr(resp, "content", "") or ""
                if isinstance(content, (bytes, bytearray)):
                    return bytes(content).decode("utf-8", "ignore")
                return str(content)
            except Exception:
                pass  # 落到旧版 fetch 兜底
        # 旧版：self.fetch（签名各版本不一，逐级退让）
        fetch = getattr(self, "fetch", None)
        if fetch is None:
            return ""
        try:
            try:
                r = fetch(url, headers=headers, timeout=15000)
            except TypeError:
                r = fetch(url, headers=headers)
        except Exception:
            return ""
        if r is None:
            return ""
        if hasattr(r, "status_code") and not (200 <= r.status_code < 400):
            return ""
        text = r.text if hasattr(r, "text") else str(r)
        return text or ""

    def _get_json(self, url, referer=""):
        text = self._get(url, referer=referer)
        if not text:
            return {}
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    # ---------- 工具 ----------
    @staticmethod
    def _clean(fragment):
        return html_lib.unescape(re.sub(r'<[^>]+>', '', fragment or '')).strip()

    @staticmethod
    def _safe_label(name):
        # 集名不能含 $ 与 #，否则会切坏 vod_play_url
        return str(name or "").replace("$", "＄").replace("#", "＃").strip() or "正片"

    @staticmethod
    def _norm(name):
        name = re.sub(r'[（(]\s*\d{4}\s*[）)]\s*$', '', str(name or ""))
        return re.sub(r'[\s\-_·:：,，.。!！?？\'"“”‘’《》【】\[\]()（）/\\]+', '', name).lower()

    @staticmethod
    def _is_direct(url):
        try:
            return urlsplit(str(url or "")).path.lower().endswith(DIRECT_SUFFIXES)
        except Exception:
            return False

    @classmethod
    def _pick_routes(cls, routes):
        """routes: [(线路名, [(集名, url), ...]), ...]
        有直链路由时丢弃分享页路由；直链路由内也只留直链集数。"""
        direct = []
        for name, eps in routes:
            deps = [(n, u) for n, u in eps if cls._is_direct(u)]
            if deps:
                direct.append((name, deps))
        return direct if direct else [(n, eps) for n, eps in routes if eps]

    @staticmethod
    def _parse_play_url(play_url):
        """解析标准 play_url：路由以 $$$ 分隔、集数以 # 分隔、集名与网址以 $ 分隔。"""
        routes = []
        for chunk in str(play_url or "").split("$$$"):
            eps = []
            for ep in chunk.split("#"):
                if "$" not in ep:
                    continue
                name, url = ep.split("$", 1)
                url = url.strip()
                if url.startswith("http"):
                    eps.append((name.strip(), url))
            if eps:
                routes.append(eps)
        return routes

    # ---------- 列表 ----------
    def _items(self, html, include_hero=True):
        items, seen = [], set()
        for m in re.finditer(r'<a href="https?://pomo\.mom/(\d+)(?:\.html)?" class="block h-full flex flex-col">(.*?)</a>', html, re.DOTALL):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            b = m.group(2)
            nm = re.search(r'<h3[^>]*>(.*?)</h3>', b, re.DOTALL)
            pic, alt = "", ""
            im = re.search(r'<img[^>]*src="(https?://[^"]+)"[^>]*alt="([^"]*)"', b)
            if im:
                pic, alt = im.group(1), im.group(2)
            else:
                im = re.search(r'<img[^>]*alt="([^"]*)"[^>]*src="(https?://[^"]+)"', b)
                if im:
                    alt, pic = im.group(1), im.group(2)
            tags = re.findall(r'<div class="tag">(?:IMDB)?<span[^>]*>([^<]+)</span>|class="tag">([^<]+)<', b)
            name = self._clean(nm.group(1)) if nm else ''
            items.append({
                "vod_id": vid,
                "vod_name": (name or html_lib.unescape(alt).strip())[:80],
                "vod_pic": pic,
                "vod_remarks": ' '.join([x[0] or x[1] for x in tags])[:60],
            })
        hero = re.finditer(r'<a href="https?://pomo\.mom/(\d+)" class="hover:text-accent transition">([^<]+)</a>', html) if include_hero else []
        for m in hero:
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            i0 = html.rfind('<img', 0, m.start())
            im = re.search(r'src="(https?://[^"]+)"', html[i0:m.start()]) if i0 >= 0 else None
            items.append({"vod_id": vid, "vod_name": html_lib.unescape(m.group(2)).strip()[:80],
                          "vod_pic": im.group(1) if im else "", "vod_remarks": ""})
        return items

    def homeContent(self, filter=False):
        return {"class": [{"type_id": k, "type_name": v} for k, v in CATEGORIES.items()],
                "list": self._items(self._get(HOST))[:50]}

    def homeVideoContent(self):
        return {"list": self._items(self._get(HOST))[:50]}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            pn = max(int(str(pg)), 1)
        except Exception:
            pn = 1
        cat = str(tid) if str(tid) in CATEGORIES else "dianshiju"
        url = f"{HOST}/{cat}/page/{pn}" if pn > 1 else f"{HOST}/{cat}"
        html = self._get(url)
        items = self._items(html)
        return {"page": pn, "pagecount": self._pagecount(html, pn), "limit": 24,
                "total": len(items), "list": items}

    def searchContent(self, key, quick=False, pg="1"):
        items = self._items(self._get(f"{HOST}/?keyword={quote(str(key or ''))}"), include_hero=False)
        return {"list": items, "page": 1, "pagecount": 1, "limit": len(items), "total": len(items)}

    def _pagecount(self, html, current_page=1):
        pages = [int(p) for p in re.findall(r'/page/(\d+)', html)]
        max_page = max([current_page] + pages)
        if max_page == current_page and re.search(r'下一页|page/%d' % (current_page + 1), html):
            max_page = current_page + 1
        return max_page

    # ---------- 播放线路 ----------
    def _match_score(self, item, keyword, year):
        name, key = self._norm(item.get("name")), self._norm(keyword)
        if not name or not key:
            return 0
        if name == key:
            score = 100
        elif year and name in (key + str(year), str(year) + key):
            score = 90  # 例：新聊斋2026
        elif name.startswith(key) and re.fullmatch(r'\d{4}|第.+[季部]|国语版|粤语版|闽南语版|中字版|.*版', name[len(key):]):
            score = 80
        elif key in name or name in key:
            score = 50
        else:
            return 0
        item_year = str(item.get("year") or "")
        if year and item_year and item_year != str(year) and score == 100:
            score = 60  # 同名不同年，可能是翻拍，降级但不直接丢弃
        return score

    def _auto_routes(self, keyword, year="", default_source="西瓜"):
        """调用站方 auto_search，返回 [(线路名, [(集名, url), ...]), ...]。"""
        if not keyword:
            return []
        res = self._get_json(f"{API}?type=auto_search&wd={quote(keyword)}",
                             referer=f"{HOST}/?plugin=plyr_player")
        data = res.get("data") if res.get("code") == 200 else None
        if not isinstance(data, dict):
            return []
        sources = list(data.keys())
        if default_source in sources:  # 站方默认来源排最前
            sources.remove(default_source)
            sources.insert(0, default_source)

        # 先只收精确匹配（>=80）；全无精确匹配才退到模糊匹配（>=50），
        # 且线路名带上实际片名，避免把别的片当成本片播。
        for threshold in (80, 50):
            routes, seen_urls = [], set()
            for source in sources:
                items = data.get(source) or []
                scored = sorted(
                    ((self._match_score(it, keyword, year), idx, it)
                     for idx, it in enumerate(items) if isinstance(it, dict)),
                    key=lambda x: (-x[0], x[1]))
                picked = [(s, it) for s, _, it in scored if s >= threshold][:2]
                for score, item in picked:
                    for flag, episodes in self._pick_routes(
                            [(source, eps) for eps in self._parse_play_url(item.get("play_url"))]):
                        if len(picked) > 1 and item.get("remarks"):
                            flag = f"{source}·{item['remarks']}"
                        if threshold < 80:
                            flag = f"{flag}·{item.get('name', '')}"
                        key = tuple(u for _, u in episodes)
                        if key in seen_urls:
                            continue
                        seen_urls.add(key)
                        routes.append((flag, episodes))
            if routes:
                return routes
        return []

    def _plyr_info(self, vid):
        """读播放页：后台手动 route 数据、searchKeyword、defaultSource。"""
        html = self._get(f"{HOST}/?plugin=plyr_player&gid={vid}", referer=f"{HOST}/{vid}")
        info = {"routes": [], "keyword": "", "default_source": "西瓜"}
        if not html:
            return info
        for key, field in (("searchKeyword", "keyword"), ("defaultSource", "default_source")):
            m = re.search(r'const\s+%s\s*=\s*("(?:[^"\\]|\\.)*")' % key, html)
            if m:
                try:
                    info[field] = json.loads(m.group(1))
                except Exception:
                    pass
        has = dict(re.findall(r'const\s+hasRoute(\d+)\s*=\s*(true|false)', html))
        decoder = json.JSONDecoder()
        for m in re.finditer(r'const\s+route(\d+)Data\s*=\s*', html):
            num = int(m.group(1))
            if num > 1 and has.get(str(num), 'true') != 'true':
                continue
            try:
                arr, _ = decoder.raw_decode(html[m.end():].lstrip())
            except Exception:
                continue
            eps = []
            for entry in arr if isinstance(arr, list) else []:
                if isinstance(entry, str) and '$' in entry:
                    name, url = entry.split('$', 1)
                    if url.strip().startswith('http'):
                        eps.append((name.strip(), url.strip()))
            if eps:
                info["routes"].append((f"线路{num}", eps))
        info["routes"] = self._pick_routes(info["routes"])
        return info

    def _play_routes(self, vid, title, year):
        keyword = re.sub(r'[（(]\s*\d{4}\s*[）)]\s*$', '', title or '').strip()
        routes = self._auto_routes(keyword, year)
        if routes:
            return routes
        info = self._plyr_info(vid)
        if info["routes"]:
            return info["routes"]
        if info["keyword"] and info["keyword"] != keyword:
            return self._auto_routes(info["keyword"], year, info["default_source"])
        return []

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if ids is None:
            return {"list": []}
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        # 规范：依输入顺序返回、保留重复 ID、空集合回空 list
        return {"list": [self._detail_one(str(i)) for i in ids]}

    def _detail_one(self, raw_id):
        m = re.search(r'(\d+)', raw_id)
        if not m:
            return {"vod_id": raw_id, "vod_name": "", "vod_play_from": "", "vod_play_url": ""}
        vid = m.group(1)
        if vid in self._detail_cache:
            return dict(self._detail_cache[vid])
        html = self._get(f"{HOST}/{vid}")
        d = {"vod_id": vid, "vod_name": "", "vod_pic": "", "vod_year": "", "vod_area": "",
             "vod_class": "", "type_name": "", "vod_director": "", "vod_actor": "",
             "vod_content": "", "vod_remarks": "", "vod_play_from": "", "vod_play_url": ""}
        if html:
            tn = re.search(r'<h2[^>]*class="[^"]*x-dbjs-title[^"]*"[^>]*>(.*?)</h2>', html, re.DOTALL)
            if tn:
                d["vod_name"] = self._clean(tn.group(1))
            else:
                tn = re.search(r'<title>(.*?)</title>', html)
                if tn:
                    d["vod_name"] = re.sub(r'\s*-\s*4K原盘免费下载\s*$', '', self._clean(tn.group(1)))
            pm = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', html)
            if pm:
                d["vod_content"] = html_lib.unescape(pm.group(1)).strip()[:500]
            pi = (re.search(r'src="(https?://[^"]*poster_[^"]+\.(?:jpg|jpeg|webp))"', html)
                  or re.search(r'src="(https?://[^"]+\.(?:jpg|jpeg|webp))"', html))
            if pi:
                d["vod_pic"] = pi.group(1)
            for key, pat in (("vod_director", r'导演：</span>([^<]+)<'),
                             ("vod_actor", r'演员阵容：</span>([^<]+)<'),
                             ("vod_area", r'国家：</span>([^<]+)<'),
                             ("vod_class", r'类型：</span>([^<]+)<')):
                mm = re.search(pat, html)
                if mm:
                    d[key] = html_lib.unescape(mm.group(1)).strip()
            d["type_name"] = d["vod_class"]
            ym = re.search(r'时间：</span>(\d{4})', html)
            if ym:
                d["vod_year"] = ym.group(1)
            mags = re.findall(r'data-url="(magnet:[^"]+)"', html)
            if mags:
                d["vod_remarks"] = f"{len(mags)}个磁力源"
        routes = self._play_routes(vid, d["vod_name"], d["vod_year"]) if d["vod_name"] else []
        if routes:
            d["vod_play_from"] = "$$$".join(self._safe_label(flag) for flag, _ in routes)
            d["vod_play_url"] = "$$$".join(
                "#".join(f"{self._safe_label(name)}$u:{quote(url, safe='')}" for name, url in eps)
                for _, eps in routes)
        self._detail_cache[vid] = dict(d)
        return d

    # ---------- 播放 ----------
    def _play_result(self, url):
        header = {"User-Agent": UA, "Referer": HOST + "/"}
        if self._is_direct(url):
            result = {"parse": 0, "jx": 0, "url": url, "header": header}
            suffix = "." + urlsplit(url).path.lower().rsplit(".", 1)[-1]
            if suffix in MEDIA_FORMATS:
                result["format"] = MEDIA_FORMATS[suffix]
            return result
        # 分享页：先走站方 parse 接口（与站方播放器相同），失败再交 App 嗅探
        res = self._get_json(f"{API}?type=parse&url={quote(url, safe='')}",
                             referer=f"{HOST}/?plugin=plyr_player")
        real = res.get("data") if res.get("code") == 200 else None
        if isinstance(real, str) and real.startswith("http") and real != url:
            return self._play_result(real)
        return {"parse": 1, "jx": 0, "url": url, "header": header}

    def playerContent(self, flag, id, vipFlags=None):
        pid = str(id or "").strip()
        if pid.startswith("u:"):
            url = unquote(pid[2:])
            if url.startswith("http"):
                return self._play_result(url)
        elif pid.startswith("http"):
            return self._play_result(pid)
        else:
            # 兼容旧版历史 ID：vid-线路序号-集数序号
            m = re.fullmatch(r'(\d+)-(\d+)-(\d+)', pid)
            if m:
                vid, route_no, ep_idx = m.group(1), int(m.group(2)), int(m.group(3))
                for name, eps in self._plyr_info(vid)["routes"]:
                    if name == f"线路{route_no}" and ep_idx < len(eps):
                        return self._play_result(eps[ep_idx][1])
                # 旧 route 已空（站方改版），用详情重新取线路
                detail = self._detail_one(vid)
                first = (detail.get("vod_play_url") or "").split("$$$")[0].split("#")
                if ep_idx < len(first) and "$" in first[ep_idx]:
                    return self.playerContent(flag, first[ep_idx].split("$", 1)[1], vipFlags)
        return {"parse": 0, "msg": "播放地址无效或该片暂无可用线路，请换一条线路重试"}

    # ---------- 其他规范入口 ----------
    def manualVideoCheck(self):
        return True

    def isVideoFormat(self, url):
        return self._is_direct(url)

    def proxy(self, params):
        return [404, "text/plain; charset=utf-8", "not found", {}]

    def localProxy(self, param):
        return self.proxy(param)

    def getName(self):
        return "POMO4K"

    def destroy(self):
        self._detail_cache = {}
