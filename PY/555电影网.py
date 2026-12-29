# -*- coding: utf-8 -*-
# 555电影网 · FongMi / TVBox Python 点播脚本
# 站点：https://555k80.com （苹果CMS v10 + mxtheme 模板）
#
# 路由说明：
#   分类/筛选  /vodshow/{tid}-{area}-{by}-{genre}-{lang}----{pg}---{year}.html （12段、11个连字符）
#              槽位: 0=tid(1电影 2连续剧 126短剧 4动漫 3综艺纪录) 1=地区 2=排序 3=类型标签
#                    4=语言 8=页码 11=年份；尾页链接 href 里可直接读出最后页码
#   搜索       /vodsearch/{urlencode(关键词)}-------------.html
#              第1页18条最相关结果准确可用；站点自身的搜索分页链接会混入无关影片，故固定只取第1页
#   详情       /voddetail/{id}.html （线路标签 data-dropdown-value 与下方 tab-list 面板顺序一一对应）
#   播放页     /vodplay/{vid}-{sid}-{nid}.html 内嵌 var player_aaaa={...}，encrypt=0 时 url 即 m3u8；
#              部分线路 url 路径含中文（如 /第01集/index.m3u8），返回前需做 UTF-8 百分号编码
import re
import json
import time
import base64
import ssl
import urllib.parse
import urllib.request
import http.cookiejar

try:
    from base.spider import Spider as BaseSpider
except Exception:                      # 本机直接运行时兜底
    class BaseSpider(object):
        pass

DOMAINS = [
    "https://555k80.com",
    "https://555k32.com",
    "https://555k98.com",
    "https://555k91.com",
    "https://555k36.com",
    "https://wuwuinfo.com",
    "https://555k02.com",
    "https://555k35.com",
]
BASE = DOMAINS[0]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
TIMEOUT = 10
NOTICE = "👉【晨瑞黑科】提示您，视频中可能含有虚假不合法广告，切勿相信，谨防诈骗。"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "126", "type_name": "短剧"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "3", "type_name": "综艺纪录"},
]

GENRES = ["Netflix", "仙侠", "剧情", "科幻", "动作", "喜剧", "爱情", "冒险", "儿童", "歌舞",
          "音乐", "奇幻", "动画", "恐怖", "惊悚", "丧尸", "战争", "传记", "纪录", "犯罪",
          "悬疑", "西部", "灾难", "古装", "武侠", "家庭", "短片", "校园", "文艺", "运动",
          "青春", "同性", "励志", "人性", "美食", "女性", "治愈", "历史", "真人秀", "脱口秀"]
AREAS = ["大陆", "香港", "台湾", "美国", "日本", "韩国", "英国", "法国", "德国", "印度",
         "泰国", "丹麦", "瑞典", "巴西", "加拿大", "俄罗斯", "意大利", "比利时", "爱尔兰",
         "西班牙", "澳大利亚"]
LANGS = ["英语", "法语", "国语", "粤语", "日语", "韩语", "泰语", "德语", "俄语", "闽南语",
         "丹麦语", "波兰语", "瑞典语", "印地语", "挪威语", "意大利语", "西班牙语"]
# 站方 90年代 等标签筛选结果异常，仅保留实测正常的四位年份
YEARS = [str(y) for y in range(2026, 1989, -1)]
SORTS = [("时间排序", "time"), ("人气排序", "hits"), ("评分排序", "score")]


def _opts(names):
    return [{"n": "全部", "v": ""}] + [{"n": n, "v": n} for n in names]


FILTERS = [
    {"key": "genre", "name": "类型标签", "value": _opts(GENRES)},
    {"key": "area", "name": "制片地区", "value": _opts(AREAS)},
    {"key": "lang", "name": "语言", "value": _opts(LANGS)},
    {"key": "year", "name": "上映年份", "value": _opts(YEARS)},
    {"key": "by", "name": "排序", "value": [{"n": "默认", "v": ""}] + [{"n": n, "v": v} for n, v in SORTS]},
]


class Spider(BaseSpider):

    def __init__(self):
        self.hosts = list(DOMAINS)
        self.host = self.hosts[0]
        self.extend = ""
        self.ctx = ssl._create_unverified_context()
        self._opener = None
        self._warm = 0.0

    # ------------------------------------------------------------------ 基础
    def init(self, extend=""):
        self.extend = extend or ""
        hosts = list(DOMAINS)
        try:
            if isinstance(extend, dict):
                host = str(extend.get("host") or "")
            else:
                text = str(extend or "").strip()
                host = text if text.startswith("http") else (
                    str(json.loads(text).get("host") or "") if text.startswith("{") else "")
            if host.startswith("http"):
                host = host.rstrip("/")
                hosts = [host] + [h for h in hosts if h != host]
        except Exception:
            pass
        self.hosts = hosts
        self.host = hosts[0]
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=self.ctx),
        )
        return None

    def getName(self):
        return "555电影网"

    def isVideoFormat(self, url):
        return ".m3u8" in (url or "") or ".mp4" in (url or "")

    def manualVideoCheck(self):
        return False

    def _headers(self, referer=None):
        hd = {"User-Agent": UA}
        if referer:
            hd["Referer"] = referer
        return hd

    def _mirror_netlocs(self):
        hosts = list(self.hosts) + [self.host] + list(DOMAINS)
        return {urllib.parse.urlparse(h).netloc for h in hosts}

    def fetch(self, url, referer=None, retry=2):
        if not self._opener:
            self.init("")
        url = str(url or "")
        rel = ""
        if url.startswith("/"):
            rel = url
        elif url.startswith("http"):
            u = urllib.parse.urlparse(url)
            # 站内地址（含缓存里旧域名的播放页）统一转成相对路径，走多域名故障转移
            if u.netloc in self._mirror_netlocs():
                rel = (u.path or "/") + (("?" + u.query) if u.query else "")

        if rel:
            bases = [self.host] + [h for h in self.hosts if h != self.host]
            # 当前域名只先试 1 次（超时 TIMEOUT=10s 即放弃），随后逐个备用域名切换；
            # 一旦某个备用域名成功就更新 self.host，后续请求优先走它
            for base in bases:
                target = urllib.parse.quote(base + rel, safe=":/?#[]@!$&'()*+,;=%")
                hd = self._headers(base + "/" if referer else None)
                try:
                    req = urllib.request.Request(target, headers=hd)
                    resp = self._opener.open(req, timeout=TIMEOUT)
                    data = resp.read()
                    if not data:
                        continue
                    self.host = base
                    try:
                        return data.decode("utf-8")
                    except Exception:
                        return data.decode("gbk", "ignore")
                except Exception:
                    continue
            return ""

        # 非本站外部地址：常规重试
        for i in range(retry + 1):
            try:
                target = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%")
                req = urllib.request.Request(target, headers=self._headers(referer))
                resp = self._opener.open(req, timeout=TIMEOUT)
                data = resp.read()
                try:
                    return data.decode("utf-8")
                except Exception:
                    return data.decode("gbk", "ignore")
            except Exception:
                time.sleep(0.2)
        return ""

    def _clean(self, text):
        if not text:
            return ""
        text = re.sub(r"<[^>]+>", "", text)
        import html as _html
        text = _html.unescape(text).replace("&nbsp;", " ")
        return re.sub(r"\s+", " ", text).strip()

    # ------------------------------------------------------------------ 列表解析
    def _cards(self, html):
        out, seen = [], set()
        if not html:
            return out
        # 1) 海报卡片（首页 / vodshow / vodtype）
        for m in re.finditer(r'<a\b([^>]*class="module-poster-item module-item"[^>]*)>([\s\S]*?)</a>', html):
            attrs, body = m.group(1), m.group(2)
            mh = re.search(r'href="/voddetail/(\d+)\.html"', attrs)
            if not mh:
                continue
            vid = mh.group(1)
            mt = re.search(r'title="([^"]*)"', attrs) or re.search(
                r'module-poster-item-title">([^<]*)<', body)
            name = self._clean(mt.group(1)) if mt else ""
            mp = re.search(r'data-original="([^"]+)"', body)
            mr = re.search(r'module-item-note">([\s\S]*?)</div>', body)
            pic = self._clean(mp.group(1)) if mp else ""
            import html as _html
            pic = _html.unescape(pic)
            if pic.startswith("/"):
                pic = self.host + pic
            if vid not in seen and name:
                seen.add(vid)
                out.append({"vod_id": vid, "vod_name": name, "vod_pic": pic,
                            "vod_remarks": self._clean(mr.group(1)) if mr else ""})
        if out:
            return out

        # 2) 搜索页横条卡片 module-card-item（标题里带 <em> 高亮）
        starts = list(re.finditer(r'<div class="module-card-item module-item">', html))
        for idx, s in enumerate(starts):
            end = starts[idx + 1].start() if idx + 1 < len(starts) else min(len(html), s.start() + 15000)
            blk = html[s.start():end]
            mh = re.search(r'href="/voddetail/(\d+)\.html"', blk)
            mt = re.search(r'module-card-item-title">([\s\S]*?)</div>', blk)
            if not mh or not mt:
                continue
            vid = mh.group(1)
            name = self._clean(mt.group(1))
            mp = re.search(r'data-original="([^"]+)"', blk)
            mr = re.search(r'module-item-note">([\s\S]*?)</div>', blk)
            pic = self._clean(mp.group(1)) if mp else ""
            import html as _html
            pic = _html.unescape(pic)
            if pic.startswith("/"):
                pic = self.host + pic
            if vid not in seen and name:
                seen.add(vid)
                out.append({"vod_id": vid, "vod_name": name, "vod_pic": pic,
                            "vod_remarks": self._clean(mr.group(1)) if mr else ""})
        return out

    def _list_page(self, tid, page, area="", by="", genre="", lang="", year=""):
        page = max(1, int(page or 1))
        slots = [str(tid), area or "", by or "", genre or "", lang or "", "", "",
                 "", str(page), "", "", year or ""]
        parts = [urllib.parse.quote(str(x), safe="") for x in slots]
        path = "/vodshow/%s.html" % "-".join(parts)
        html = self.fetch(path)
        items = self._cards(html)
        pagecount = 0
        m = re.search(r'href="/vodshow/([^"]+)"[^>]*title="尾页"', html or "")
        if not m:
            m = re.search(r'<a[^>]*href="/vodshow/([^"]+)"[^>]*>\s*尾页\s*</a>', html or "")
        if m:
            seg = urllib.parse.unquote(m.group(1)).split("-")
            if len(seg) > 8 and seg[8].isdigit():
                pagecount = int(seg[8])
        if pagecount <= 0:
            pagecount = page if len(items) < 20 else page + 1
        pagecount = max(1, max(pagecount, page))
        return {"list": items, "page": page, "pagecount": pagecount,
                "limit": 24, "total": pagecount * 24}

    def _ext_val(self, extend, key):
        if not isinstance(extend, dict):
            return ""
        v = extend.get(key)
        if isinstance(v, list):
            v = v[0] if v else ""
        if isinstance(v, dict):
            v = v.get("v") or v.get("value") or ""
        return str(v or "").strip()

    # ------------------------------------------------------------------ 接口
    def homeContent(self, filter=False):
        ret = {"class": [dict(c) for c in CLASSES]}
        if filter:
            ret["filters"] = {c["type_id"]: [json.loads(json.dumps(f)) for f in FILTERS]
                              for c in CLASSES}
        return ret

    def homeVideoContent(self):
        items = self._cards(self.fetch("/"))
        if not items:
            items = self._list_page("1", 1)["list"]
        return {"list": items[:30]}

    def categoryContent(self, tid, pg, filter, extend=None):
        extend = extend or {}
        return self._list_page(
            str(tid), pg,
            area=self._ext_val(extend, "area"),
            by=self._ext_val(extend, "by"),
            genre=self._ext_val(extend, "genre") or self._ext_val(extend, "class"),
            lang=self._ext_val(extend, "lang"),
            year=self._ext_val(extend, "year"),
        )

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        try:
            p = int(pg or 1)
        except Exception:
            p = 1
        if p != 1:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 18, "total": 0}
        kw = urllib.parse.quote(str(key or "").strip(), safe="")
        html = self.fetch("/vodsearch/%s-------------.html" % kw)
        items = self._cards(html)[:18]
        return {"list": items, "page": 1, "pagecount": 1, "limit": 18, "total": len(items)}

    # ------------------------------------------------------------------ 详情
    def detailContent(self, ids):
        out = []
        for vid in ids or []:
            vid = re.sub(r"\D", "", str(vid))
            if not vid:
                continue
            vod = self._detail(vid)
            if vod:
                out.append(vod)
        return {"list": out}

    def _info_field(self, html, label):
        m = re.search(r'module-info-item-title">\s*%s\s*[：:]\s*</span>\s*<div class="module-info-item-content">([\s\S]*?)</div>' % label, html)
        if not m:
            return ""
        vals = [self._clean(x) for x in re.findall(r'<a\b[^>]*>([\s\S]*?)</a>', m.group(1))]
        vals = [x for x in vals if x]
        if vals:
            return ",".join(vals)
        return self._clean(m.group(1)).strip("/ ")

    def _detail(self, vid):
        html = self.fetch("/voddetail/%s.html" % vid)
        if not html:
            return None
        name = ""
        m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            name = "影片%s" % vid

        pic = ""
        mp = re.search(r'data-original="([^"]+)"', html)
        if mp:
            import html as _html
            pic = _html.unescape(mp.group(1))

        year = ""
        my = re.search(r'href="/vodshow/[^"]*?-(\d{4})\.html"[^>]*>\1</a>', html)
        if not my:
            my = re.search(r'(\d{4})</a>', html)
        if my:
            year = my.group(1)

        content = ""
        mc = re.search(r'module-info-introduction-content[^"]*"[^>]*>([\s\S]*?)</div>', html)
        if mc:
            content = self._clean(mc.group(1))

        remarks = ""
        mr = re.search(r'class="[^"]*module-info-tag[^"]*"[^>]*>([\s\S]*?)</div>', html)
        if mr:
            remarks = self._clean(mr.group(1))

        # 标签与剧集面板按顺序配对（播放页 Player555Options.sources 已验证顺序一致）
        labels = [self._clean(m.group(2)) or m.group(1) for m in re.finditer(
            r'data-dropdown-value="([^"]+)"[^>]*>\s*<span>([^<]*)</span>\s*<small>\d+</small>', html)]
        marks = list(re.finditer(r'<div class="module-list[^"]*tab-list[^"]*"[^>]*>', html))
        froms, urls = [], []
        seen_sid = set()
        for i, mk in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(html)
            blk = html[mk.end():end]
            ms = re.search(r'/vodplay/%s-(\d+)-\d+\.html' % vid, blk)
            if not ms:
                continue
            sid = ms.group(1)
            if sid in seen_sid:
                continue
            eps = []
            for em in re.finditer(r'href="(/vodplay/%s-%s-\d+\.html)"[^>]*>([\s\S]*?)</a>' % (vid, sid), blk):
                ep_name = self._clean(em.group(2)) or ("第%s集" % (len(eps) + 1))
                eps.append("%s$%s%s" % (ep_name, self.host, em.group(1)))
            # 去重保序（避免个别块内重复链接）
            uniq, s2 = [], set()
            for e in eps:
                k = e.split("$")[0]
                if k not in s2:
                    s2.add(k)
                    uniq.append(e)
            if uniq:
                seen_sid.add(sid)
                froms.append(labels[i] if i < len(labels) and labels[i] else ("线路" + sid))
                urls.append("#".join(uniq))

        if not urls:
            # 兜底：按 sid 聚合页面里出现的全部播放地址
            by_sid = {}
            for m in re.finditer(r'href="(/vodplay/%s-(\d+)-(\d+)\.html)"[^>]*>([\s\S]*?)</a>' % vid, html):
                sid, href, inner = m.group(2), m.group(1), m.group(4)
                by_sid.setdefault(sid, []).append("%s$%s%s" % (self._clean(inner) or ("第" + m.group(3) + "集"), self.host, href))
            for sid, lst in by_sid.items():
                froms.append("线路" + sid)
                urls.append("#".join(lst))

        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": "",
            "vod_year": year,
            "vod_area": self._info_field(html, "地区"),
            "vod_remarks": remarks or ("更新至%d集" % max(1, len(urls[0].split("#")) if urls else 1)),
            "vod_actor": self._info_field(html, "主演"),
            "vod_director": self._info_field(html, "导演"),
            "vod_content": NOTICE + "\n" + content,
            "vod_play_from": "$$$".join(froms) if froms else "555电影网",
            "vod_play_url": "$$$".join(urls) if urls else ("正片$%s/vodplay/%s-1-1.html" % (self.host, vid)),
        }

    # ------------------------------------------------------------------ 播放
    def playerContent(self, flag, id, vipFlags=None):
        play = str(id or "").strip()
        if not play:
            return {"parse": 0, "url": "", "msg": "播放参数无效"}
        if not play.startswith("http"):
            play = self.host + (play if play.startswith("/") else "/" + play)
        html = self.fetch(play, referer=self.host + "/")
        if play.startswith("http"):
            pu = urllib.parse.urlparse(play)
            if pu.netloc in self._mirror_netlocs():
                play = self.host + (pu.path or "/") + (("?" + pu.query) if pu.query else "")
        data = self._player_data(html)
        url = ""
        if isinstance(data, dict):
            raw = str(data.get("url") or "").replace("\\/", "/").strip()
            try:
                enc = int(data.get("encrypt") or 0)
            except Exception:
                enc = 0
            if enc == 1 and raw:
                try:
                    raw = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "ignore").strip()
                except Exception:
                    pass
            elif enc == 2 and raw:
                raw = urllib.parse.unquote(raw)
            if raw.startswith("http"):
                # 路径可能含中文（第01集等），必须编码后再交给播放器
                url = urllib.parse.quote(raw.split("#")[0], safe=":/?#[]@!$&'()*+,;=%")
        header = {"User-Agent": UA, "Referer": self.host + "/"}
        if url:
            return {"parse": 0, "url": url, "header": header}
        # 未解析出直链时交给壳嗅探播放页
        return {"parse": 1, "playUrl": "", "url": play, "header": header}

    def _player_data(self, html):
        i = html.find("player_aaaa")
        if i < 0:
            return None
        start = html.find("{", i)
        if start < 0:
            return None
        depth, in_str, esc = 0, False, False
        for pos in range(start, min(len(html), start + 300000)):
            ch = html[pos]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[start:pos + 1])
                    except Exception:
                        return None
        return None


if __name__ == "__main__":
    sp = Spider()
    sp.init("")
    print("名称:", sp.getName())
    print("分类:", [c["type_name"] for c in sp.homeContent(True)["class"]])
    print("首页推荐:", len(sp.homeVideoContent()["list"]))
    c = sp.categoryContent("1", "1", True, {"area": "大陆", "genre": "动作"})
    print("分类筛选 大陆+动作:", len(c["list"]), "部, 共", c["pagecount"], "页")
    s = sp.searchContent("庆余年")
    print("搜索 庆余年:", len(s["list"]), [x["vod_name"] for x in s["list"][:3]])
    vid = s["list"][0]["vod_id"] if s["list"] else "570127"
    d = sp.detailContent([vid])["list"][0]
    print("详情:", d["vod_name"], "| 线路数:", len(d["vod_play_from"].split("$$$")),
          "| 简介前30字:", d["vod_content"][:30])
    first = d["vod_play_url"].split("$$$")[0].split("#")[0].split("$")[-1]
    p = sp.playerContent("", first, None)
    print("播放:", p.get("parse"), p.get("url"))
