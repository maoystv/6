# -*- coding: utf-8 -*-
"""kanketv.min.js -> Python (jumi1.0 config)"""
import base64, hashlib, json, re, time
from urllib import request, parse
from Crypto.Cipher import ARC4, AES
from Crypto.Util.Padding import unpad
from concurrent.futures import ThreadPoolExecutor

# 2026-12-06 从 COS 配置剥出的真实参数（两次实测完全一致，属静态封装，原配置 URL 已废弃不用）
BOOT_CFG = {
    "pgUrl": "http://43.248.117.4:1122",
    "yryUrl": "http://43.248.117.45:6001",
    "basePath": "localhost",
    "client": "http://43.248.117.45:6001/Client",
    "auth": "Basic Og==",
    "pgKey": "520720ygq",
    "yryKey": "GN8ZGa4DmaHQrHhSTyQ3FwnhCQt68EXQ",
    "loginMode": 4,
}
APP_ID = "10000"
_home_cache = {}   # 首页推荐缓存（10 分钟）
UA = {"User-Agent": "Dalvik/2.1.0", "Connection": "Keep-Alive"}

_G = {"pgUrl": "", "yryUrl": "", "basePath": "", "client": "", "auth": "",
      "pgKey": "", "yryKey": "", "token": "", "clientMode": 1, "maxClient": 2,
      "loginMode": 4, "booted": False, "regged": False,
      "user": "", "pwd": "", "markcode": ""}

def _md5(s): return hashlib.md5(str(s).encode()).hexdigest()
def _rc4(key, data):
    if isinstance(key, str): key = key.encode()
    return ARC4.new(key).encrypt(data)
def _l(e, n): return _rc4(n, str(e).encode()).hex()
def _u(hexs, key=None):
    return _rc4(key or _G["pgKey"], bytes.fromhex(str(hexs))).decode("utf-8", "replace")
def _http(url, data=None, headers=None, timeout=10):
    h = dict(UA); h.update(headers or {})
    if _G["auth"]: h["Authorization"] = _G["auth"]
    body = None
    if data is not None:
        body = parse.urlencode(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = request.Request(url, data=body, headers=h, method="POST" if body else "GET")
    with request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")
def _w(content):
    try: return json.loads(_u(content.strip()))
    except Exception: return json.loads(content)
def _S():
    tt = str(int(time.time()))
    return "key=" + _l(tt, tt) + "&tt=" + tt

def _boot():
    """静态配置直载（原 COS 拉配置 + 密钥协商链已剥出固化，启动零额外请求）"""
    if _G["booted"]:
        return bool(_G["pgUrl"])
    try:
        for k, v in BOOT_CFG.items():
            _G[k] = v
        _G["booted"] = True
    except Exception:
        _G["booted"] = False
    return _G["booted"]


def _reg_login():
    if _G["regged"]: return
    if not (_G["user"] and _G["pwd"] and _G["markcode"]):
        import random
        if _G["loginMode"] == 2:
            c = "".join(random.choice("0123456789abcdef") for _ in range(16))
        elif _G["loginMode"] == 3:
            c = "".join("%02X" % random.randrange(256) for _ in range(6))
        else:
            c = "".join(str(random.randrange(256) % 10) for _ in range(9))
        _G["user"] = _G["pwd"] = _G["markcode"] = c
        try:
            ip = _http(_G["yryUrl"] + "/ip.json").strip()
            tt = str(int(time.time()))
            c2 = ("user=%s&password=%s&markcode=%s&t=%s&name=xiaomi&phone=xiaomi"
                  % (_G["user"], _G["pwd"], _G["markcode"], tt))
            _http("http://%s/api.php?app=%s&act=user_reg" % (ip, APP_ID),
                  data={"data": _l(c2, _G["pgKey"]), "sign": _md5(c2 + "&" + _G["pgKey"])})
        except Exception: pass
    try:
        tt = str(int(time.time()))
        a = "account=%s&password=%s&markcode=%s&t=%s" % (_G["user"], _G["pwd"], _G["markcode"], tt)
        r = json.loads(_http(_G["yryUrl"] + "/api.php?app=%s&act=user_logon" % APP_ID,
                             data={"data": _l(a, _G["pgKey"]), "sign": _md5(a + "&" + _G["pgKey"])}))
        msg = r["msg"]
        try: _G["token"] = json.loads(_u(msg, _G["yryKey"]))["token"]
        except Exception: _G["token"] = json.loads(msg)["token"]
        _G["regged"] = bool(_G["token"])
    except Exception:
        _G["regged"] = False

def _url_seems_ok(u):
    """拿到的链先探 64B：站方错误页是 JSON（{"code":201,...}），不能给播放器"""
    try:
        req = request.Request(u, headers={"User-Agent": "Windows", "Range": "bytes=0-63"})
        with request.urlopen(req, timeout=6) as r:
            head = r.read(64)
            return not (head[:1] == b"{" and b'"code"' in head[:40])
    except Exception:
        return True       # 网络原因不否定，交给播放器自己试


def _group_merge(lst):
    """搜索/首页通用归组：按「剧名+季号」把同剧同季的多张卡合并成一张
    （vod_id 用 | 连接多 id，详情点进去自动聚合全部线路、4K 排第一）"""
    def _norm(s):
        return re.sub(r"[\s\-_.·:：,，.。!！?？()'\"'\"“”‘’()（）\[\]【】《》<>]+", "", str(s or "")).lower()
    def _season_key(s):
        n = _norm(s)
        n = re.sub(r"4k$", "", n)          # 谷雨4k/谷雨(4K) 与 谷雨 同键
        m = re.search(r"第(\d{1,2})[季部]", n)
        if m:
            return (n[:m.start()], m.group(1))
        m = re.search(r"^(.*?)(\d{1,2})$", n)
        if m and m.group(2) in ("2", "3", "4", "5", "6"):
            return (m.group(1), m.group(2))
        return (n, "")
    groups = []
    for v in (lst or []):
        k = _season_key(v.get("vod_name"))
        hit = None
        for g in groups:
            if g[0] == k:
                hit = g; break
        if hit:
            hit[1].append(v)
        else:
            groups.append((k, [v]))
    out = []
    for _k, members in groups:
        if len(members) == 1:
            out.append(members[0]); continue
        best = members[0]
        for v in members:
            if re.search(r"第\s*\d{1,2}\s*[季部]", v.get("vod_name") or ""):
                best = v; break
        merged = dict(best)
        merged["vod_id"] = "|".join(x["vod_id"] for x in members)
        merged["vod_remarks"] = (best.get("vod_remarks") or "") + " ·多源合并"
        out.append(merged)
    return out


def _4k_pool():
    """4K 分类条目池（1-2 页，缓存 10 分钟）——同剧 4K 上传版的归组合并原料"""
    now = time.time()
    ent = _home_cache.get("4k_pool")
    if ent and ent[0] > now:
        return ent[1]
    pool = []
    try:
        cats = _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/Category?" + _S()))
        k4 = next((c["type_en"] for c in cats if "4k" in (c.get("type_name") or "").lower()), "")
        if k4:
            for pg in (1, 2):
                try:
                    d = _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/vod/?ac=list&class=%s&page=%d&%s" % (k4, pg, _S())))
                    items = d.get("data") or []
                    if not items:
                        break
                    for a in items:
                        pool.append({"vod_id": a.get("tjurl") or a.get("nextlink") or "",
                                     "vod_name": a.get("tjinfo") or a.get("title") or "",
                                     "vod_pic": a.get("tjpicurl") or a.get("pic") or "",
                                     "vod_remarks": a.get("state") or "",
                                     "vod_year": str(a.get("pubtime") or "")[:4]})
                except Exception:
                    break
    except Exception:
        pass
    _home_cache["4k_pool"] = (now + 600, pool)
    return pool


class Spider:
    def init(self, extend=""):
        _G["booted"] = False; _boot()

    def homeContent(self, filter):
        classes = [{"type_id": "home", "type_name": "首页"}]
        if _boot():
            try:
                for c in _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/Category?" + _S())):
                    if str(c.get("type_status")) == "1" and "4k" not in (c.get("type_name") or "").lower():
                        classes.append({"type_id": c["type_en"], "type_name": c["type_name"]})
            except Exception: pass
        filters = {}
        if filter:
            def _vals(names):
                return [{"n": "全部", "v": ""}] + [{"n": n, "v": n} for n in names]
            rows = [
                {"key": "by", "name": "排序",
                 "value": _vals(["time", "hits", "score"])},
                {"key": "class", "name": "题材",
                 "value": _vals(["武侠", "仙侠", "玄幻", "古装", "宫廷", "都市", "悬疑", "推理",
                                  "喜剧", "爱情", "科幻", "奇幻", "动画", "冒险", "战争", "历史",
                                  "犯罪", "剧情", "家庭", "青春", "恐怖", "惊悚", "真人秀", "歌舞"])},
                {"key": "area", "name": "地区",
                 "value": _vals(["大陆", "香港", "台湾", "美国", "韩国", "日本", "泰国",
                                  "英国", "法国", "印度", "新加坡", "其他"])},
                {"key": "year", "name": "年份",
                 "value": _vals([str(y) for y in range(2026, 2009, -1)])},
                {"key": "lang", "name": "语言",
                 "value": _vals(["国语", "粤语", "英语", "韩语", "日语", "泰语", "法语", "其他"])},
            ]
            for c in classes:
                if c["type_id"] != "home":
                    filters[c["type_id"]] = [dict(r, init="") for r in rows]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        if not _boot(): return {"list": []}
        now = time.time()
        hit = _home_cache.get("k")
        if hit and hit[0] > now:
            return {"list": hit[1]}
        try:
            merged = self._x(_w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/top?" + _S())).get("data"))
        except Exception:
            merged = []
        # 各分类首页再抓前几条（并行），凑满首页
        try:
            # 4K 分类不在首页分类栏显示，但它的条目必须抓：是同剧 4K 上传版的归组原料
            cats = [c for c in _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/Category?" + _S()))
                    if str(c.get("type_status")) == "1"]
            def _first_page(c):
                try:
                    d = _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/vod/?ac=list&class=%s&page=1&%s" % (c["type_en"], _S())))
                    return self._x(d.get("data"))[:6]
                except Exception:
                    return []
            with ThreadPoolExecutor(max_workers=6) as ex:
                for part in ex.map(_first_page, cats):
                    merged += part
        except Exception:
            pass
        # 混入 4K 原料池归组：同剧的 4K 上传版并入一张卡（只保留首页原有条目）
        mine = set(v["vod_id"] for v in merged)
        pool = _group_merge(merged + _4k_pool())
        out = [v for v in pool if any(x in mine for x in str(v["vod_id"]).split("|"))][:30]
        _home_cache["k"] = (now + 600, out)
        return {"list": out}

    def categoryContent(self, tid, pg, filter, extend):
        if not _boot(): return {"list": [], "page": 1, "pagecount": 1}
        if str(tid) == "home":
            return {"list": self.homeVideoContent()["list"], "page": 1, "pagecount": 1}
        page = int(pg or 1); pc = page
        try:
            ext = extend if isinstance(extend, dict) else {}
            extra = ""
            for _k in ("by", "class", "area", "year", "lang"):
                if ext.get(_k):
                    extra += "%s=%s&" % (_k, parse.quote(str(ext[_k])))
            u = _G["pgUrl"] + "/api.php/" + _G["basePath"] + "/vod/?ac=list&class=%s&page=%d&%s%s" % (tid, page, extra, _S())
            d = _w(_http(u))
            lst = self._x(d.get("data"))
            # ★ 4K 原料池归组：同剧条目并上 4K 上传版（不新增无关卡片）
            try:
                mine = set(v["vod_id"] for v in lst)
                pool = _group_merge(lst + _4k_pool())
                lst = [v for v in pool if any(x in mine for x in str(v["vod_id"]).split("|"))]
            except Exception:
                pass
            pc = int(d.get("totalpage") or page)
            if not lst: pc = page
            return {"list": lst, "page": page, "pagecount": pc}
        except Exception:
            return {"list": [], "page": page, "pagecount": pc}

    def searchContent(self, key, quick, pg="1"):
        if not _boot(): return {"list": []}
        page = int(pg or 1)
        try:
            u = _G["pgUrl"] + "/api.php/" + _G["basePath"] + "/So/?ac=list&zm=%s&page=%d&%s" % (parse.quote(str(key)), page, _S())
            d = _w(_http(u))
            lst = self._x(d.get("data"))
            # 去重：同名 OR 名字互为子串（庆余年2/庆余年第二季 这类变体）都视为同片，只留首条
            dedup = _group_merge(lst)
            pc = int(d.get("totalpage") or 0) or (page + 1 if len(dedup) >= 10 else page)
            return {"list": dedup, "page": page, "pagecount": pc}
        except Exception:
            return {"list": []}

    def _detail_raw(self, vid):
        if not _boot(): return {"list": []}
        vid = str(vid)
        if "|" in vid:
            rows = {}      # 线路显示名 -> (is4k, 集串)
            base = None
            for one in vid.split("|"):
                rd = self.detailContent([one])
                if not rd.get("list"):
                    continue
                d = rd["list"][0]
                base = d
                for ln, u in zip(d["vod_play_from"].split("$$$"),
                                 d["vod_play_url"].split("$$$")):
                    is4k = "4k" in ln.lower()
                    if ln in rows:
                        old4k, oldu = rows[ln]
                        if len(u.split("#")) > len(oldu.split("#")):
                            rows[ln] = (old4k or is4k, u)
                    else:
                        rows[ln] = (is4k, u)
            if not rows or base is None:
                return {"list": []}
            ordered = sorted(rows.items(), key=lambda kv: 0 if kv[1][0] else 1)
            out = dict(base)
            out["vod_play_from"] = "$$$".join(k for k, _v in ordered)
            out["vod_play_url"] = "$$$".join(v[1] for _k, v in ordered)
            return {"list": [out]}
        try:
            _reg_login()
            n = "token=%s&t=%s" % (_G["token"], str(int(time.time())))
            r = json.loads(_http(_G["yryUrl"] + "/api.php?app=%s&act=motion" % APP_ID,
                                 data={"data": _l(n, _G["pgKey"]), "sign": _md5(n + "&" + _G["pgKey"])}))
            msg = r["msg"]
            _G["clientMode"] = int(msg.get("Clientmode") or 0)
            if _G["clientMode"] == 0 and str(msg.get("Try")) != "1":
                return {"list": []}
            i = _w(_http(_G["pgUrl"] + "/api.php/" + _G["basePath"] + "/vod/%s&%s" % (vid, _S())))
            show = {}
            try: plist = json.loads(_u(i["player"]))
            except Exception:
                try: plist = json.loads(i["player"])
                except Exception: plist = []
            for p in plist:
                if p.get("from") and p.get("from") != p.get("show"):
                    show[p["from"]] = p["show"]
            # ★ 多线路保留，按「4K 源优先」排序（稳定排序，只在源层级重排，集序不变）
            vlist = i.get("videolist") or {}
            src_rows = []     # (是否4K源, 线路名, 集串)
            for name in vlist.keys():
                disp = show.get(name) or name
                is4k = "4k" in (str(name) + str(disp)).lower()
                eps = []
                for ep in (vlist[name] or []):
                    t = re.sub(r"[$#]", "", str(ep.get("title") or ""))
                    oid = parse.quote("%s-%s" % (i.get("title") or "", t)).replace("%20", "+") + "@" + str(ep.get("url"))
                    eps.append("%s$%s" % (t, oid))
                if eps:
                    src_rows.append((is4k, disp, "#".join(eps)))
            src_rows.sort(key=lambda x: 0 if x[0] else 1)   # 4K 线路排最前
            froms = [r[1] for r in src_rows]
            urls = [r[2] for r in src_rows]
            def U_(v):
                return ",".join(v) if isinstance(v, list) else (v or "")
            return {"list": [{"vod_id": vid, "vod_name": i.get("title") or "",
                              "vod_pic": i.get("img_url") or "", "vod_remarks": i.get("trunk") or "",
                              "vod_year": str(i.get("pubtime") or "")[:4], "vod_area": U_(i.get("area")),
                              "vod_actor": U_(i.get("actor")), "vod_director": U_(i.get("director")),
                              "vod_content": i.get("intro") or "",
                              "vod_play_from": "$$$".join(froms), "vod_play_url": "$$$".join(urls)}]}
        except Exception:
            return {"list": []}

    def detailContent(self, ids):
        """详情 = 裸解析 + 同源扩展：按剧名搜一次，把同季其它上传版（含 4K 版）的线路
        全部并进来、4K 置顶。从此首页/分类/搜索/历史任何入口进详情，4K 都在。"""
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        d0 = self._detail_raw(vid)
        if not d0.get("list"):
            return d0
        d = d0["list"][0]
        try:
            now = time.time()
            ck = ("exp", vid)
            ent = _home_cache.get(ck)
            if ent and ent[0] > now:
                return {"list": [ent[1]]}
            title = (d.get("vod_name") or "").strip()
            if title and not title.startswith("http"):
                s = self.searchContent(title, True, "1")
                mine = set(str(vid).split("|"))
                sibs = None
                for v in _group_merge(s.get("list") or []):
                    ids2 = set(str(v["vod_id"]).split("|"))
                    if ids2 & mine:
                        sibs = ids2 - mine
                        break
                if sibs:
                    rows = {}
                    for ln, u in zip(d["vod_play_from"].split("$$$"),
                                     d["vod_play_url"].split("$$$")):
                        rows[ln] = ("4k" in ln.lower(), u)
                    for oid in sibs:
                        dd = self._detail_raw(oid)
                        if not dd.get("list"):
                            continue
                        d2 = dd["list"][0]
                        for ln, u in zip(d2["vod_play_from"].split("$$$"),
                                         d2["vod_play_url"].split("$$$")):
                            is4k = "4k" in ln.lower()
                            if ln in rows:
                                ok4k, ou = rows[ln]
                                if len(u.split("#")) > len(ou.split("#")):
                                    rows[ln] = (ok4k or is4k, u)
                            else:
                                rows[ln] = (is4k, u)
                    ordered = sorted(rows.items(), key=lambda kv: 0 if kv[1][0] else 1)
                    d = dict(d)
                    d["vod_play_from"] = "$$$".join(k for k, _v in ordered)
                    d["vod_play_url"] = "$$$".join(v[1] for _k, v in ordered)
            _home_cache[ck] = (now + 600, d)
        except Exception:
            pass
        return {"list": [d]}

    def playerContent(self, flag, play_id, vipFlags):
        if not _boot(): return {"parse": 0, "url": ""}
        c = str(play_id); s = c.find("@")
        series, url = (c[:s], c[s + 1:]) if s > -1 else ("", c)
        _reg_login()
        f = "&account=%s&password=%s&series=%s&edition=1.0" % (_G["user"], _G["pwd"], series)
        out = ""; jx = 0; tried = 0
        for t in range(1, 4):
            if tried > _G["maxClient"]: break
            try:
                if _G["client"].startswith("http"):
                    e = (_G["client"] + "/?url=" + url) if t == 1 else (_G["client"] + str(t) + "/?url=" + url)
                    if _G["clientMode"] == 1:
                        body = _http(e, data={"app": APP_ID, "key": _l(f, _G["pgKey"])})
                    else:
                        body = _http(e + "&app=" + APP_ID + f)
                    # 实测 client 节点两种响应都有：明文 JSON，或 RC4(pgKey) 加密的 hex——都解
                    a = None
                    try:
                        a = _w(body)
                    except Exception:
                        try:
                            a = json.loads(_rc4(_G["pgKey"].encode(),
                                                bytes.fromhex(body.strip())).decode("utf-8", "replace"))
                        except Exception:
                            a = None
                    if not isinstance(a, dict):
                        out = ""
                    else:
                        _G["maxClient"] = int(a.get("maxClient") or _G["maxClient"])
                        r = a.get("url") or ""
                        if r.startswith("http"):
                            if _url_seems_ok(r):
                                out = r; break
                            out = ""          # 错误页 JSON，换下一个 client 节点
            except Exception:
                out = ""
            tried += 1
        if not out:
            try:
                dec = _u(url)
                if re.search(r"(?:www\.iqiyi|v\.qq|v\.youku|www\.mgtv|www\.bilibili)\.com", dec):
                    jx = 1; out = dec
            except Exception:
                pass
        return {"jx": jx, "parse": 0, "url": out, "header": {"User-Agent": "Windows"}}

    @staticmethod
    def _x(data):
        out = []
        for a in (data or []):
            out.append({"vod_id": a.get("tjurl") or a.get("nextlink") or "",
                        "vod_name": a.get("tjinfo") or a.get("title") or "",
                        "vod_pic": a.get("tjpicurl") or a.get("pic") or "",
                        "vod_remarks": a.get("state") or "",
                        "vod_year": str(a.get("pubtime") or "")[:4]})
        return out

    def isVideoFormat(self, url): return True
    def manualVideoCheck(self): return False
    def localProxy(self, param): return None
    def getName(self): return "看客TV"
    def getDependence(self): return []
    def destroy(self): pass

if __name__ == "__main__":
    sp = Spider(); sp.init("")
    print(json.dumps(sp.homeContent(True), ensure_ascii=False)[:500])
    print(json.dumps(sp.homeVideoContent(), ensure_ascii=False)[:500])
