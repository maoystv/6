from __future__ import annotations
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse
import requests

try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass
try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:
    Cipher = algorithms = modes = None
try:
    from Crypto.Cipher import AES as CryptoAES
except ImportError:
    CryptoAES = None
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        sys.path.append("..")
        from base.spider import Spider as _BaseSpider
    except Exception:
        class _BaseSpider:
            pass

if Cipher is not None:
    AES_BACKEND = "cryptography"
elif CryptoAES is not None:
    AES_BACKEND = "pycryptodome"
else:
    AES_BACKEND = "none"

SITE = "https://huashijie.tv"
API = SITE + "/api.php"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
MEDIA_UA = UA
CATEGORY_TREE = [
    {"type_id": "1", "type_name": "电影", "subcategories": {"key": "sub", "name": "栏目", "value": [["动作片", "6"], ["喜剧片", "7"], ["爱情片", "8"], ["科幻片", "9"], ["恐怖片", "10"], ["战争片", "12"], ["犯罪片", "20"], ["动漫片", "21"]]}, "groups": []},
    {"type_id": "2", "type_name": "连续剧", "subcategories": {"key": "sub", "name": "栏目", "value": [["国产剧", "13"], ["港台剧", "14"], ["日韩剧", "15"], ["欧美剧", "16"], ["海外剧", "25"]]}, "groups": []},
    {"type_id": "3", "type_name": "综艺", "subcategories": {"key": "sub", "name": "栏目", "value": [["大陆综艺", "26"], ["日韩综艺", "27"], ["港台综艺", "28"], ["欧美综艺", "29"], ["海外综艺", "30"]]}, "groups": []},
    {"type_id": "4", "type_name": "动漫", "subcategories": {"key": "sub", "name": "栏目", "value": [["国产动漫", "31"], ["日本动漫", "32"], ["欧美动漫", "33"], ["海外动漫", "34"]]}, "groups": []},
    {"type_id": "37", "type_name": "短剧", "subcategories": None, "groups": []},
    {"type_id": "38", "type_name": "纪录片", "subcategories": None, "groups": []},
]
LEGACY_TID = {}
PAGE_LIMIT = 20
ORDERBY = "pubdate"
_CACHE_DIR = None
_CACHE_MAX_FILES = 8
_CACHE_MAX_BYTES = 400 * 1024 * 1024
_CACHE_MAX_AGE = 6 * 3600
_STREAM_PORT = 0


class _PureAES128:
    _S = (
        99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
        173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
        4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
        179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
        77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
        210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
        238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
        109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
        75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
        217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
        187,22
    )
    _RCON = (0x00,0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1B,0x36)

    def __init__(self, key):
        if len(key) != 16:
            raise ValueError("AES-128 only")
        self._rk = self._expand(key)

    def _expand(self, key):
        s = self._S
        w = list(key)
        for i in range(4, 44):
            t0, t1, t2, t3 = w[-4], w[-3], w[-2], w[-1]
            if i % 4 == 0:
                t0, t1, t2, t3 = s[t1], s[t2], s[t3], s[t0]
                t0 ^= self._RCON[i // 4]
            base = (i - 4) * 4
            w.extend((w[base] ^ t0, w[base + 1] ^ t1, w[base + 2] ^ t2, w[base + 3] ^ t3))
        return w

    @staticmethod
    def _xtime(a):
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else ((a << 1) & 0xFF)

    def encrypt_block(self, block):
        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[i]
        for rnd in range(1, 10):
            s = [self._S[b] for b in s]
            s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
                 s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                t = a ^ b ^ c0 ^ d
                u = a
                a ^= t ^ self._xtime(a ^ b)
                b ^= t ^ self._xtime(b ^ c0)
                c0 ^= t ^ self._xtime(c0 ^ d)
                d ^= t ^ self._xtime(d ^ u)
                s[i], s[i + 1], s[i + 2], s[i + 3] = a, b, c0, d
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
        s = [self._S[b] for b in s]
        s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
        for i in range(16):
            s[i] ^= rk[160 + i]
        return bytes(s)

    def decrypt_block(self, block):
        def mul(a, b):
            p = 0
            for _ in range(8):
                if b & 1:
                    p ^= a
                hi = a & 0x80
                a = (a << 1) & 0xFF
                if hi:
                    a ^= 0x1B
                b >>= 1
            return p

        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[160 + i]
        for rnd in range(9, 0, -1):
            s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
                 s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
            s = [self._SI[b] for b in s]
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                s[i] = mul(a, 0x0E) ^ mul(b, 0x0B) ^ mul(c0, 0x0D) ^ mul(d, 0x09)
                s[i + 1] = mul(a, 0x09) ^ mul(b, 0x0E) ^ mul(c0, 0x0B) ^ mul(d, 0x0D)
                s[i + 2] = mul(a, 0x0D) ^ mul(b, 0x09) ^ mul(c0, 0x09) ^ mul(d, 0x0E)
                s[i + 3] = mul(a, 0x0B) ^ mul(b, 0x0D) ^ mul(c0, 0x0D) ^ mul(d, 0x09)
        s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
             s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
        s = [self._SI[b] for b in s]
        for i in range(16):
            s[i] ^= rk[i]
        return bytes(s)


_PureAES128._SI = tuple({v: i for i, v in enumerate(_PureAES128._S)}[i] for i in range(256))


def _aes_is_fast():
    return AES_BACKEND in ("cryptography", "pycryptodome")


def _pure_ctr_decrypt(key, counter, data):
    if not data:
        return b""
    counter = counter[:16].ljust(16, b"\0") if len(counter) >= 16 else counter.ljust(16, b"\0")
    aes = _PureAES128(key)
    ctr = int.from_bytes(counter, "big")
    out = bytearray()
    for offset in range(0, len(data), 16):
        ks = aes.encrypt_block(ctr.to_bytes(16, "big"))
        ctr = (ctr + 1) & ((1 << 128) - 1)
        chunk = data[offset:offset + 16]
        out.extend(c ^ k for c, k in zip(chunk, ks))
    return bytes(out)


def _pure_cbc_decrypt(key, iv, data):
    if not data:
        return b""
    if len(data) % 16:
        data = data[:len(data) - (len(data) % 16)]
    aes = _PureAES128(key)
    prev = (iv[:16] if len(iv) >= 16 else iv).ljust(16, b"\0")
    out = bytearray()
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        dec = aes.decrypt_block(block)
        out.extend(d ^ p for d, p in zip(dec, prev))
        prev = block
    return bytes(out)


def _aes_ctr_decrypt(key, counter, data):
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        return CryptoAES.new(key, CryptoAES.MODE_CTR, nonce=b"", initial_value=counter).decrypt(data)
    return _pure_ctr_decrypt(key, counter, data)


def _aes_cbc_decrypt(key, iv, data):
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        return CryptoAES.new(key, CryptoAES.MODE_CBC, iv).decrypt(data)
    return _pure_cbc_decrypt(key, iv, data)


def _cache_dir():
    global _CACHE_DIR
    if _CACHE_DIR and os.path.isdir(_CACHE_DIR):
        return _CACHE_DIR
    roots = (
        "/data/user/0/com.fongmi.android.oktv/cache",
        "/data/data/com.fongmi.android.oktv/cache",
        "/data/user/0/com.fongmi.android.tv/cache",
        "/data/data/com.fongmi.android.tv/cache",
        "/sdcard/Android/data/com.fongmi.android.oktv/cache",
        "/sdcard/Android/data/com.fongmi.android.tv/cache",
        "/sdcard/Download",
    )
    candidates = [os.path.join(root, "spider_cache") for root in roots]
    try:
        candidates.append(os.path.join(tempfile.gettempdir(), "spider_cache"))
    except Exception:
        pass
    try:
        candidates.append(os.path.join(os.getcwd(), "spider_cache"))
    except Exception:
        pass
    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            test = os.path.join(path, ".w")
            with open(test, "wb") as fh:
                fh.write(b"1")
            os.remove(test)
            _CACHE_DIR = path
            return path
        except Exception:
            continue
    _CACHE_DIR = tempfile.mkdtemp(prefix="spider_cache_")
    return _CACHE_DIR


def _get(url, headers=None, timeout=20, attempts=3):
    h = {"User-Agent": UA, "Referer": SITE + "/", "Accept-Language": "zh-CN,zh;q=0.9", "Accept": "application/json, text/html;q=0.8,*/*;q=0.5"}
    if headers:
        h.update(headers)
    last = None
    for i in range(attempts):
        try:
            r = requests.get(url, headers=h, timeout=timeout, verify=False)
            r.raise_for_status()
            r.encoding = r.encoding or "utf-8"
            if not r.text:
                raise RuntimeError("empty response")
            return r.text
        except Exception as err:
            last = err
            time.sleep(0.6 * (i + 1))
    raise RuntimeError("fetch failed: %s %s" % (url, last))


def _api_json(path, params=None):
    url = API + path
    if params:
        url = url + "?" + urlencode(params)
    text = _get(url)
    data = json.loads(text)
    if not isinstance(data, dict) or str(data.get("code")) not in ("1", 1):
        raise RuntimeError("api code != 1")
    return data.get("info") or {}


def _abs(url):
    url = str(url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("/"):
        return SITE + url
    return url


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _play_token(vid, sid, nid):
    return "hsj-v1:%s:%s:%s" % (vid, sid, nid)


def _parse_token(token):
    m = re.search(r"hsj-v1:(\d+):(\d+):(\d+)", str(token or ""))
    if m:
        return m.group(1), m.group(2), m.group(3)
    nums = re.findall(r"\d+", str(token or ""))
    if len(nums) >= 3:
        return nums[-3], nums[-2], nums[-1]
    if len(nums) == 1:
        return nums[0], "1", "1"
    return "", "", ""


def _play_page_url(vid, sid, nid):
    return "%s/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (SITE, vid, sid, nid)


def _pagecount(total):
    try:
        total = int(total or 0)
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        return 1
    return max(1, -(-total // PAGE_LIMIT))


def _list_item(row):
    row = row or {}
    vid = str(row.get("vod_id") or row.get("id") or "").strip()
    name = _clean(row.get("vod_name") or row.get("name") or "")
    if not vid or not name:
        return None
    return {
        "vod_id": vid,
        "vod_name": name,
        "vod_pic": _abs(row.get("vod_pic") or row.get("pic") or ""),
        "vod_remarks": _clean(row.get("vod_remarks") or row.get("remarks") or ""),
        "vod_content": _clean(row.get("vod_blurb") or row.get("blurb") or ""),
    }


def _rows_of(info):
    if isinstance(info, dict):
        rows = info.get("rows")
        if isinstance(rows, list):
            return rows, info.get("total")
    if isinstance(info, list):
        return info, 0
    return [], 0


def _item(x):
    x = x or {}
    return {
        "vod_id": str(x.get("vod_id") or ""),
        "vod_name": str(x.get("vod_name") or ""),
        "vod_pic": str(x.get("vod_pic") or ""),
        "vod_remarks": str(x.get("vod_remarks") or ""),
        "vod_content": str(x.get("vod_content") or ""),
    }


def _media_total(vid):
    return 0


def _media_range(vid, start, end):
    return b""


def _stream_params(path):
    parsed = urlparse(path)
    q = parse_qs(parsed.query)
    vid = (q.get("vid") or q.get("id") or [""])[0]
    if not vid:
        vid = parsed.path.rsplit("/", 1)[-1].split(".")[0]
    return {"vid": vid, "q": (q.get("q") or [""])[0]}


def _parse_range(value, total):
    text = str(value or "").strip().lower()
    if not text.startswith("bytes=") or not total:
        return None
    spec = text[6:].split(",")[0].strip()
    if "-" not in spec:
        return None
    left, right = spec.split("-", 1)
    if not left:
        if not right.isdigit():
            return None
        length = min(int(right), total)
        return (total - length, total - 1) if length else "unsatisfiable"
    if not left.isdigit():
        return None
    start = int(left)
    end = int(right) if right.isdigit() else total - 1
    end = min(end, total - 1)
    if start >= total or start > end:
        return "unsatisfiable"
    return start, end


class _StreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        return None

    def _fail(self, code, message):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(message)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(message)
        except OSError:
            pass

    def do_HEAD(self):
        self._serve(False)

    def do_GET(self):
        self._serve(True)

    def _serve(self, body):
        route = urlparse(self.path).path
        if not route.endswith(".mp4"):
            self._fail(404, b"not found")
            return
        params = _stream_params(self.path)
        total = _media_total(params["vid"])
        if not params["vid"] or not total:
            self._fail(502, b"media session failed")
            return
        requested = _parse_range(self.headers.get("Range"), total)
        if requested == "unsatisfiable":
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        start, end = requested if requested else (0, total - 1)
        data = _media_range(params["vid"], start, end) if body else b""
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data)))
        if requested:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
        self.end_headers()
        if body and data:
            try:
                self.wfile.write(data)
            except Exception:
                self.close_connection = True


def _start_stream_server():
    global _STREAM_PORT
    if _STREAM_PORT:
        return _STREAM_PORT
    for port in range(9990, 10000):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), _StreamHandler)
        except OSError:
            continue
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        _STREAM_PORT = port
        return port
    return 0


class Spider(_BaseSpider):
    def getName(self):
        return "花世界"

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return any(k in u for k in (".mp4", ".m3u8", "video_mp4", "mime_type=video"))

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return []

    def download(self, path, url):
        return ""

    def liveContent(self):
        return {}

    def isVPAYard(self, flag):
        return False

    def action(self, action):
        return ""

    def init(self, extend=""):
        return None

    def destroy(self):
        return None

    def homeContent(self, filter):
        class_list = [
            {"type_id": c["type_id"], "type_name": c["type_name"]}
            for c in CATEGORY_TREE
        ]
        filters = {}
        for c in CATEGORY_TREE:
            groups = []
            source_groups = []
            if c.get("subcategories"):
                source_groups.append(c["subcategories"])
            source_groups.extend(c.get("groups", []))
            for g in source_groups:
                opts = [{"n": n, "v": v} for n, v in g.get("value", [])]
                if not opts:
                    continue
                values = [{"n": "全部", "v": ""}]
                values += opts
                groups.append({"key": g["key"], "name": g["name"], "value": values})
            filters[c["type_id"]] = groups
        return {"class": class_list, "filters": filters, "list": []}

    def homeVideoContent(self):
        try:
            info = _api_json("/vod/get_list", {"limit": PAGE_LIMIT, "offset": 0, "orderby": ORDERBY})
            rows, _ = _rows_of(info)
            items = [_item(x) for x in (_list_item(r) for r in rows) if x]
            return {"list": items}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except (TypeError, ValueError):
            page = 1
        raw = str(tid or "").strip()
        base = LEGACY_TID.get(raw, raw)
        if isinstance(extend, str) and extend:
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        chosen = base
        child_ids = set()
        for c in CATEGORY_TREE:
            if c["type_id"] == base:
                if c.get("subcategories"):
                    child_ids = {v for _, v in c["subcategories"].get("value", [])}
                break
        sub = str(extend.get("sub") or "").strip()
        if sub in child_ids:
            chosen = sub
        known = {c["type_id"] for c in CATEGORY_TREE} | child_ids
        if chosen not in known:
            chosen = "1"
        offset = (page - 1) * PAGE_LIMIT
        try:
            info = _api_json("/vod/get_list", {"type_id": chosen, "limit": PAGE_LIMIT, "offset": offset, "orderby": ORDERBY})
            rows, total = _rows_of(info)
            items = [_item(x) for x in (_list_item(r) for r in rows) if x]
        except Exception:
            items, total = [], 0
        return {
            "page": page,
            "pagecount": _pagecount(total),
            "limit": PAGE_LIMIT,
            "total": int(total or 0),
            "list": items,
        }

    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = max(1, int(pg))
        except (TypeError, ValueError):
            page = 1
        word = str(key or "").strip()
        if not word:
            return {"page": page, "pagecount": 1, "limit": PAGE_LIMIT, "total": 0, "list": []}
        try:
            info = _api_json("/search/index", {"module": "all", "limit": PAGE_LIMIT, "page": page, "wd": word})
            vod = info.get("vod") if isinstance(info, dict) else None
            vod = vod if isinstance(vod, dict) else {}
            rows = vod.get("list") or []
            total = vod.get("total")
            items = [_item(x) for x in (_list_item(r) for r in rows) if x]
        except Exception:
            items, total = [], 0
        return {
            "page": page,
            "pagecount": _pagecount(total),
            "limit": PAGE_LIMIT,
            "total": int(total or 0),
            "list": items,
        }

    def _fetch_detail(self, vid):
        return _api_json("/vod/get_detail", {"vod_id": vid})

    def detailContent(self, ids):
        raw = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        vid, _, _ = _parse_token(raw)
        if not vid:
            vid = re.sub(r"\D", "", raw) or ""
        if not vid:
            return {"list": []}
        result = {
            "vod_id": vid,
            "vod_name": "",
            "vod_pic": "",
            "vod_year": "",
            "vod_area": "",
            "vod_director": "",
            "vod_actor": "",
            "vod_content": "",
            "vod_remarks": "",
            "vod_play_from": "",
            "vod_play_url": "",
        }
        try:
            info = self._fetch_detail(vid)
        except Exception:
            return {"list": [result]}
        result["vod_name"] = _clean(info.get("vod_name") or info.get("name") or "")
        result["vod_pic"] = _abs(info.get("vod_pic") or info.get("pic") or "")
        result["vod_year"] = _clean(info.get("vod_year") or info.get("year") or "")
        result["vod_area"] = _clean(info.get("vod_area") or info.get("area") or "")
        result["vod_director"] = _clean(info.get("vod_director") or info.get("director") or "")
        result["vod_actor"] = _clean(info.get("vod_actor") or info.get("actor") or "")
        result["vod_remarks"] = _clean(info.get("vod_remarks") or info.get("remarks") or "")
        result["vod_content"] = _clean(info.get("vod_blurb") or info.get("blurb") or "")[:600]
        play_list = info.get("vod_play_list") or []
        if not isinstance(play_list, list):
            play_list = []
        for idx, line in enumerate(play_list):
            if not isinstance(line, dict):
                continue
            line = line or {}
            sid = str(line.get("sid") or (idx + 1))
            pi = line.get("player_info") if isinstance(line.get("player_info"), dict) else {}
            line_name = _clean(pi.get("show") or pi.get("from") or line.get("from") or "") or ("线路%d" % (idx + 1))
            urls = line.get("urls") if isinstance(line.get("urls"), list) else []
            episodes = []
            for uidx, u in enumerate(urls):
                if not isinstance(u, dict):
                    continue
                ep_name = _clean(u.get("name") or "") or ("第%d集" % (uidx + 1))
                episodes.append("%s$%s" % (ep_name, _play_token(vid, sid, uidx + 1)))
            if episodes:
                result["vod_play_from"] += ("$$$" if result["vod_play_from"] else "") + line_name
                result["vod_play_url"] += ("$$$" if result["vod_play_url"] else "") + "#".join(episodes)
        return {"list": [result]}

    def _play_url_of(self, vid, sid, nid):
        info = self._fetch_detail(vid)
        play_list = info.get("vod_play_list") or []
        if not isinstance(play_list, list):
            return ""
        try:
            nid_i = int(nid)
        except (TypeError, ValueError):
            nid_i = 1
        try:
            sid_i = int(sid)
        except (TypeError, ValueError):
            sid_i = 1
        for line in play_list:
            if not isinstance(line, dict):
                continue
            try:
                lsid = int(line.get("sid"))
            except (TypeError, ValueError):
                continue
            if lsid != sid_i:
                continue
            urls = line.get("urls") if isinstance(line.get("urls"), list) else []
            if 1 <= nid_i <= len(urls):
                u = urls[nid_i - 1]
                if isinstance(u, dict):
                    return str(u.get("url") or "").strip()
        for line in play_list:
            if isinstance(line, dict):
                urls = line.get("urls") if isinstance(line.get("urls"), list) else []
                if 1 <= nid_i <= len(urls):
                    u = urls[nid_i - 1]
                    if isinstance(u, dict):
                        return str(u.get("url") or "").strip()
        return ""

    def _extract_direct(self, flag, id):
        vid, sid, nid = _parse_token(id)
        if not vid:
            return "", {}
        header = {"User-Agent": MEDIA_UA, "Referer": SITE + "/"}
        url = ""
        try:
            url = self._play_url_of(vid, sid, nid)
        except Exception:
            url = ""
        if url.startswith(("http://", "https://")) and url.lower().startswith(("http://", "https://")):
            return url, header
        try:
            html = _get(_play_page_url(vid, sid, nid))
            m = re.search(r'"contentUrl"\s*:\s*"([^"]+)"', html)
            if m:
                url = m.group(1).replace("\\/", "/")
                if url.lower().startswith(("http://", "https://")) and (".m3u8" in url.lower() or ".mp4" in url.lower()):
                    return url, header
        except Exception:
            pass
        return "", {}

    def playerContent(self, flag, id, vipFlags=None):
        direct = ""
        direct_header = {}
        try:
            direct, direct_header = self._extract_direct(flag, id)
        except Exception:
            direct, direct_header = "", {}
        direct = str(direct or "").strip()
        if direct.startswith(("http://", "https://")):
            header = {"User-Agent": MEDIA_UA}
            if isinstance(direct_header, dict):
                header.update(direct_header)
            return {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": direct,
                "header": header,
            }
        proxy = ""
        try:
            if hasattr(self, "getProxyUrl"):
                proxy = (self.getProxyUrl() or "").strip()
        except Exception:
            proxy = ""
        if proxy:
            sep = "&" if "?" in proxy else "?"
            return {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": proxy + sep + urlencode({"id": str(id), "q": "1080"}),
                "header": {"User-Agent": MEDIA_UA},
            }
        port = 0
        try:
            port = _start_stream_server()
        except Exception:
            port = 0
        if port:
            return {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": "http://127.0.0.1:%d/stream.mp4?%s" % (port, urlencode({"vid": str(id), "q": "1080"})),
                "header": {"User-Agent": UA},
            }
        vid, sid, nid = _parse_token(id)
        return {
            "parse": 1,
            "jx": 0,
            "playUrl": "",
            "url": _play_page_url(vid or "", sid or "1", nid or "1"),
            "header": {"User-Agent": UA},
        }

    def proxy(self, param):
        return self.localProxy(param)

    def localProxy(self, param):
        param = param or {}
        vid = str(param.get("vid") or param.get("id") or param.get("mediaId") or "").strip()
        if not vid:
            for key, value in param.items():
                text = str(value or "").strip()
                if text.isdigit() and len(text) >= 10:
                    vid = text
                    break
        if not vid:
            return [400, "text/plain; charset=utf-8", b"missing vid"]
        return [500, "text/plain; charset=utf-8", b"media source not implemented"]
