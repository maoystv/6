# -*- coding: utf-8 -*-
"""小鹿快看 TVBox Spider：使用 App 正式配置、原生接口与远程 VOD 规则。"""
from __future__ import print_function

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import threading
import time

try:
    from urllib.parse import quote, unquote, urlencode, urljoin
    import urllib.request as _ur
    _PY3 = True
except ImportError:
    from urllib import quote, unquote, urlencode
    from urlparse import urljoin
    import urllib2 as _ur
    _PY3 = False

try:
    import ssl
    _SSL_CONTEXT = ssl._create_unverified_context()
except Exception:
    _SSL_CONTEXT = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object

try:
    from Crypto.Cipher import AES as _CryptoAES
except Exception:
    _CryptoAES = None

try:
    _TEXT = unicode
except NameError:
    _TEXT = str


def _s(value):
    if value is None:
        return ""
    if isinstance(value, _TEXT):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return _TEXT(value)


def _bytes(value):
    if isinstance(value, bytes):
        return value
    return _s(value).encode("utf-8")


APP_NAME = "小鹿快看"
DEFAULT_API_BASE = "https://jar.td866181.com:5010"
APP_VERSION = "11000"
APP_CHANNEL = "selfOperated"
APP_SIGN = "a12f56de370c3882757939710bfc153a157353f27f5799f2d45f4e927f609823"
AES_KEY = b"AD42F8897B035B7580E4FEF999857481"
AES_IV = b"8866668865741258"
USER_AGENT = "okhttp/4.12.0"

# 纯 Python AES-256-CBC 回退；有 pycryptodome 时自动使用其高速实现。
_SBOX = (
99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,
202,130,201,125,250,89,71,240,173,212,162,175,156,164,114,192,
183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,
9,131,44,26,27,110,90,160,82,59,214,179,41,227,47,132,
83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,
208,239,170,251,67,77,51,133,69,249,2,127,80,60,159,168,
81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,210,
205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,
96,129,79,220,34,42,144,136,70,238,184,20,222,94,11,219,
224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,
231,200,55,109,141,213,78,169,108,86,244,234,101,122,174,8,
186,120,37,46,28,166,180,198,232,221,116,31,75,189,139,138,
112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,
225,248,152,17,105,217,142,148,155,30,135,233,206,85,40,223,
140,161,137,13,191,230,66,104,65,153,45,15,176,84,187,22)
_INV_SBOX = (
82,9,106,213,48,54,165,56,191,64,163,158,129,243,215,251,
124,227,57,130,155,47,255,135,52,142,67,68,196,222,233,203,
84,123,148,50,166,194,35,61,238,76,149,11,66,250,195,78,
8,46,161,102,40,217,36,178,118,91,162,73,109,139,209,37,
114,248,246,100,134,104,152,22,212,164,92,204,93,101,182,146,
108,112,72,80,253,237,185,218,94,21,70,87,167,141,157,132,
144,216,171,0,140,188,211,10,247,228,88,5,184,179,69,6,
208,44,30,143,202,63,15,2,193,175,189,3,1,19,138,107,
58,145,17,65,79,103,220,234,151,242,207,206,240,180,230,115,
150,172,116,34,231,173,53,133,226,249,55,232,28,117,223,110,
71,241,26,113,29,41,197,137,111,183,98,14,170,24,190,27,
252,86,62,75,198,210,121,32,154,219,192,254,120,205,90,244,
31,221,168,51,136,7,199,49,177,18,16,89,39,128,236,95,
96,81,127,169,25,181,74,13,45,229,122,159,147,201,156,239,
160,224,59,77,174,42,245,176,200,235,187,60,131,83,153,97,
23,43,4,126,186,119,214,38,225,105,20,99,85,33,12,125)


def _xtime(x):
    return ((x << 1) ^ (0x11B if x & 0x80 else 0)) & 255


def _gmul(a, b):
    out = 0
    while b:
        if b & 1:
            out ^= a
        a = _xtime(a)
        b >>= 1
    return out


_M9 = tuple(_gmul(x, 9) for x in range(256))
_M11 = tuple(_gmul(x, 11) for x in range(256))
_M13 = tuple(_gmul(x, 13) for x in range(256))
_M14 = tuple(_gmul(x, 14) for x in range(256))
_ROUND_KEYS = None


def _make_round_keys(key):
    raw = bytearray(key)
    words = [list(raw[i:i + 4]) for i in range(0, 32, 4)]
    rcon = 1
    for i in range(8, 60):
        temp = list(words[i - 1])
        if i % 8 == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[x] for x in temp]
            temp[0] ^= rcon
            rcon = _xtime(rcon)
        elif i % 8 == 4:
            temp = [_SBOX[x] for x in temp]
        words.append([words[i - 8][j] ^ temp[j] for j in range(4)])
    return [sum(words[i:i + 4], []) for i in range(0, 60, 4)]


def _decrypt_block(block, round_keys):
    state = list(bytearray(block))

    def add_key(round_no):
        key = round_keys[round_no]
        for i in range(16):
            state[i] ^= key[i]

    def inv_shift_rows():
        for row_no in range(1, 4):
            row = [state[4 * col + row_no] for col in range(4)]
            row = row[-row_no:] + row[:-row_no]
            for col in range(4):
                state[4 * col + row_no] = row[col]

    def inv_sub_bytes():
        for i in range(16):
            state[i] = _INV_SBOX[state[i]]

    def inv_mix_columns():
        for col in range(4):
            i = 4 * col
            a0, a1, a2, a3 = state[i:i + 4]
            state[i] = _M14[a0] ^ _M11[a1] ^ _M13[a2] ^ _M9[a3]
            state[i + 1] = _M9[a0] ^ _M14[a1] ^ _M11[a2] ^ _M13[a3]
            state[i + 2] = _M13[a0] ^ _M9[a1] ^ _M14[a2] ^ _M11[a3]
            state[i + 3] = _M11[a0] ^ _M13[a1] ^ _M9[a2] ^ _M14[a3]

    add_key(14)
    for round_no in range(13, 0, -1):
        inv_shift_rows()
        inv_sub_bytes()
        add_key(round_no)
        inv_mix_columns()
    inv_shift_rows()
    inv_sub_bytes()
    add_key(0)
    return state


def _pure_aes256_cbc_decrypt(data, key=AES_KEY, iv=AES_IV):
    global _ROUND_KEYS
    source = bytearray(data)
    if not source or len(source) % 16:
        raise ValueError("invalid AES-CBC ciphertext length")
    if _ROUND_KEYS is None:
        _ROUND_KEYS = _make_round_keys(key)
    previous = bytearray(iv)
    output = bytearray()
    for offset in range(0, len(source), 16):
        current = source[offset:offset + 16]
        decoded = _decrypt_block(current, _ROUND_KEYS)
        output.extend(decoded[i] ^ previous[i] for i in range(16))
        previous = current
    pad = output[-1]
    if pad < 1 or pad > 16 or output[-pad:] != bytearray([pad]) * pad:
        raise ValueError("invalid PKCS#7 padding")
    output = output[:-pad]
    return bytes(output) if _PY3 else b"".join(chr(x) for x in output)


def _aes_decrypt_base64(text):
    encrypted = base64.b64decode(_s(text).strip())
    if _CryptoAES is not None:
        plain = _CryptoAES.new(AES_KEY, _CryptoAES.MODE_CBC, AES_IV).decrypt(encrypted)
        pad = bytearray(plain)[-1]
        if pad < 1 or pad > 16 or bytearray(plain)[-pad:] != bytearray([pad]) * pad:
            raise ValueError("invalid PKCS#7 padding")
        return plain[:-pad]
    return _pure_aes256_cbc_decrypt(encrypted)


def _decode_payload(text):
    text = _s(text).strip()
    try:
        return json.loads(text)
    except Exception:
        return json.loads(_aes_decrypt_base64(text).decode("utf-8"))


def _unpack_array(raw):
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in ("list", "data", "records"):
            if isinstance(raw.get(key), list):
                return raw[key]
        return []
    if not raw:
        return []
    text = _s(raw).strip()
    try:
        value = json.loads(text) if text.startswith("[") else json.loads(
            _aes_decrypt_base64(text).decode("utf-8"))
        return value if isinstance(value, list) else []
    except Exception:
        return []


def _http_get(url, timeout=15, headers=None):
    request_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Connection": "close",
    }
    if headers:
        request_headers.update(headers)
    request = _ur.Request(url, headers=request_headers)
    if _SSL_CONTEXT is not None:
        try:
            response = _ur.urlopen(request, timeout=timeout, context=_SSL_CONTEXT)
        except TypeError:
            response = _ur.urlopen(request, timeout=timeout)
    else:
        response = _ur.urlopen(request, timeout=timeout)
    try:
        status = getattr(response, "status", None) or response.getcode()
        content = response.read()
        if status < 200 or status >= 300:
            raise ValueError("HTTP %s" % status)
        return content.decode("utf-8", "replace")
    finally:
        try:
            response.close()
        except Exception:
            pass


class _Cache(object):
    def __init__(self, maximum=192):
        self.maximum = maximum
        self.data = {}
        self.lock = threading.RLock()

    def get(self, key):
        with self.lock:
            item = self.data.get(key)
            if not item:
                return None
            expires, value = item
            if expires < time.time():
                self.data.pop(key, None)
                return None
            return value

    def set(self, key, value, ttl=300):
        with self.lock:
            if len(self.data) >= self.maximum:
                try:
                    self.data.pop(next(iter(self.data)))
                except Exception:
                    self.data.clear()
            self.data[key] = (time.time() + ttl, value)

    def clear(self):
        with self.lock:
            self.data.clear()


_CACHE = _Cache()


def _unique(values):
    output = []
    for value in values:
        value = _s(value).strip().rstrip("/")
        if value.startswith(("http://", "https://")) and value not in output:
            output.append(value)
    return output


def _urlencode(params):
    if _PY3:
        return urlencode(params)
    items = params.items() if isinstance(params, dict) else params
    encoded = []
    for key, value in items:
        if isinstance(key, _TEXT):
            key = key.encode("utf-8")
        if isinstance(value, _TEXT):
            value = value.encode("utf-8")
        encoded.append((key, value))
    return urlencode(encoded)


def _parse_extend(extend):
    if isinstance(extend, dict):
        return extend
    text = _s(extend).strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
        if isinstance(value, dict):
            return value
    except Exception:
        pass
    output = {}
    for part in text.split("&"):
        if "=" in part:
            key, value = part.split("=", 1)
            output[unquote(key)] = unquote(value)
    return output


def _clean(value):
    value = _s(value)
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).strip()


def _picture(value):
    value = _s(value).strip()
    if value.startswith("//"):
        return "https:" + value
    return value


def _short_vod(item):
    remarks = item.get("vod_remarks") or item.get("overlay_2") or item.get("overlay_3") or ""
    result = {
        "vod_id": _s(item.get("vod_id") or item.get("id")),
        "vod_name": _clean(item.get("vod_name") or item.get("title")),
        "vod_pic": _picture(item.get("vod_pic") or item.get("vod_pic_thumb") or item.get("pic")),
        "vod_remarks": _clean(remarks),
    }
    if item.get("type_id") not in (None, ""):
        result["type_id"] = item.get("type_id")
    if item.get("type_name"):
        result["type_name"] = _s(item.get("type_name"))
    return result


def _integer(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


# ---------------- 搜索关键词处理 ----------------
_PUNCT_RE = re.compile(u"[《》〈〉“”‘’\"'·•,，、.。!！?？:：;；()（）\\[\\]【】<>《》\\-—_/\\\\|~～]+")
_SPACE_RE = re.compile(u"[\\s\\u3000]+")
_NOISE_RE = re.compile(
    u"(第[一二三四五六七八九十\\d]+[季部集期]|在线观看|免费观看|完整版|未删减|无删减|高清版|高清|超清|蓝光|"
    u"国语版|粤语版|国语|粤语|中字版|电影版|电视剧|全集|更新中|抢先版|枪版|"
    u"\\b(?:HD|BD|4K|8K|1080P|720P|2160P)\\b)", re.I)
_CJK_RE = re.compile(u"^[\\u4e00-\\u9fa5]+$")


def _normalize_keyword(value):
    """全角转半角、去书名号引号、压缩空白。"""
    text = _s(value)
    out = []
    for ch in text:
        code = ord(ch)
        if code == 0x3000:
            out.append(u" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    text = _SPACE_RE.sub(u" ", u"".join(out)).strip()
    text = text.strip(u"《》\"'“”‘’ ")
    return text


def _search_variants(keyword):
    """生成降级搜索关键词：原名 → 去标点 → 去季数/清晰度尾巴 → 拆词 → 前缀。"""
    base = _normalize_keyword(keyword)
    variants = []

    def add(value):
        value = _SPACE_RE.sub(u" ", _s(value)).strip()
        if len(value) >= 1 and value not in variants:
            variants.append(value)

    add(base)
    no_punct = _SPACE_RE.sub(u" ", _PUNCT_RE.sub(u" ", base)).strip()
    add(no_punct)
    no_noise = _SPACE_RE.sub(u" ", _NOISE_RE.sub(u" ", no_punct)).strip()
    add(no_noise)
    if u" " in no_noise:
        tokens = [x for x in no_noise.split(u" ") if x]
        for token in sorted(tokens, key=len, reverse=True)[:2]:
            if len(token) >= 2:
                add(token)
    if len(no_noise) >= 5 and _CJK_RE.match(no_noise):
        add(no_noise[:4])
    return variants[:6]


class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self._lock = threading.RLock()
        self.api_bases = [DEFAULT_API_BASE]
        self.vod_bases = [DEFAULT_API_BASE]
        self.rule_urls = []
        self.config = {}
        self._config_expires = 0

    def getName(self):
        return APP_NAME

    def getDependence(self):
        return []

    def init(self, extend=""):
        # 启动阶段不联网：避免首次进入或首次搜索被配置请求拖到超时。
        try:
            options = _parse_extend(extend)
        except Exception:
            options = {}
        host = ""
        for key in ("host", "api", "base_url", "api_base", "site"):
            value = _s(options.get(key)).strip().rstrip("/")
            if value.startswith(("http://", "https://")):
                host = value
                break
        if host:
            self.api_bases = _unique([host] + self.api_bases)
            self.vod_bases = _unique([host] + self.vod_bases)
            self._config_expires = time.time() + 21600

    def destroy(self):
        _CACHE.clear()

    @staticmethod
    def _launch_query():
        timestamp = int(time.time())
        nonce = binascii.hexlify(os.urandom(16)).decode("ascii")
        raw = "v1|%s|%s|%s|%d|%s" % (
            APP_VERSION, APP_CHANNEL, APP_SIGN, timestamp, nonce)
        signature = hmac.new(AES_KEY, _bytes(raw), hashlib.sha256).hexdigest()
        return _urlencode([
            ("version", APP_VERSION), ("channel", APP_CHANNEL),
            ("sign", APP_SIGN), ("ts", _s(timestamp)),
            ("nonce", nonce), ("sig", signature),
        ])

    def _ensure_config(self):
        if time.time() >= self._config_expires:
            self._refresh_config()

    def _refresh_config(self):
        with self._lock:
            if time.time() < self._config_expires:
                return
            succeeded = False
            for base in _unique(self.api_bases + [DEFAULT_API_BASE]):
                try:
                    url = base + "/app-config/launch/json?" + self._launch_query()
                    root = json.loads(_http_get(url, timeout=6))
                    data = root.get("data") or {}
                    if root.get("code") != 0 or not data.get("access_granted"):
                        continue
                    self.config = data
                    api_base = data.get("base_url") or base
                    self.api_bases = _unique([api_base, base] + self.api_bases)
                    self.vod_bases = _unique([api_base, base] + self.vod_bases)
                    self.rule_urls = _unique([
                        data.get("rule_url", ""), data.get("rule_url_backup", "")])
                    succeeded = True
                    try:
                        self._load_remote_rule()
                    except Exception:
                        pass
                    break
                except Exception:
                    continue
            # 配置服务暂时失败时仍可使用已验证的正式接口，稍后再试。
            self._config_expires = time.time() + (21600 if succeeded else 600)

    def _load_remote_rule(self):
        for rule_url in self.rule_urls:
            try:
                root = _decode_payload(_http_get(rule_url, timeout=5))
                for item in root.get("data") or []:
                    if _s(item.get("ruleType")) != "1":
                        continue
                    code = item.get("jsCode") or item.get("code") or ""
                    match = re.search(r"\bHOST\s*=\s*['\"]([^'\"]+)", _s(code))
                    if match:
                        self.vod_bases = _unique([match.group(1)] + self.vod_bases)
                    return
            except Exception:
                continue

    def _api_get(self, path, params=None, timeout=15):
        self._ensure_config()
        is_vod = path.startswith("/vod/")
        bases = list(self.vod_bases if is_vod else self.api_bases)
        bases = _unique(bases + [DEFAULT_API_BASE])
        last_error = None
        for base in bases:
            try:
                url = base + path
                if params:
                    url += "?" + _urlencode(params)
                result = _decode_payload(_http_get(url, timeout=timeout))
                if isinstance(result, dict):
                    code = result.get("code")
                    if (code not in (0, 1, "0", "1", None)
                            and not result.get("data") and not result.get("list")):
                        last_error = ValueError("code=%s" % code)
                        continue
                with self._lock:
                    target = self.vod_bases if is_vod else self.api_bases
                    reordered = _unique([base] + target)
                    if is_vod:
                        self.vod_bases = reordered
                    else:
                        self.api_bases = reordered
                return result
            except Exception as error:
                last_error = error
        raise ValueError("API request failed: %s" % last_error)

    def _cached_api(self, key, path, params=None, ttl=300):
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        result = self._api_get(path, params)
        if result:
            _CACHE.set(key, result, ttl)
        return result

    def _navigation(self):
        root = self._cached_api("home:nav", "/tb-home-tag-model/select", ttl=1800)
        rows = root.get("list") or root.get("data") or []
        rows = [x for x in rows if isinstance(x, dict) and x.get("enabled", 1) == 1]
        return sorted(rows, key=lambda x: _integer(x.get("position"), 999))

    def _filter_navigation(self):
        root = self._cached_api("home:filters", "/filter/nav", ttl=1800)
        return root.get("list") or root.get("data") or []

    def homeContent(self, filter=False):
        classes = []
        filters = {}
        try:
            filter_rows = [x for x in self._filter_navigation() if isinstance(x, dict)]
        except Exception:
            filter_rows = []
        try:
            navigation = self._navigation()
        except Exception:
            navigation = []
        by_tid = dict((_s(x.get("type_id")), x) for x in filter_rows)
        added = set()
        for item in navigation:
            tid = _s(item.get("type_id"))
            name = _clean(item.get("type_name"))
            if (not tid or not name or "主页" in name or item.get("embed_web") == 1
                    or tid in added or (filter_rows and tid not in by_tid)):
                continue
            filter_name = by_tid.get(tid, {}).get("type_name")
            classes.append({"type_id": tid, "type_name": filter_name or name})
            added.add(tid)
        for item in filter_rows:
            tid = _s(item.get("type_id"))
            name = _clean(item.get("type_name"))
            if tid and name and tid not in added:
                classes.append({"type_id": tid, "type_name": name})
                added.add(tid)
            extend = item.get("type_extend") or {}
            definitions = []
            for key, label in (("class", "类型"), ("area", "地区"),
                               ("lang", "语言"), ("year", "年份")):
                values = [_s(x).strip() for x in _s(extend.get(key)).split(",") if _s(x).strip()]
                if values:
                    definitions.append({
                        "key": key, "name": label,
                        "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in values],
                    })
            if tid and definitions:
                filters[tid] = definitions
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            root = self._cached_api("home:recommend", "/film-recommend-model/select", ttl=600)
            rows = root.get("data") or root.get("list") or []
            if not isinstance(rows, list):
                rows = _unpack_array(rows)
            return {"list": [_short_vod(x) for x in rows if isinstance(x, dict)]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        page = max(1, _integer(pg, 1))
        params = {"tid": _s(tid), "pg": _s(page)}
        selected = _parse_extend(extend)
        for key in ("class", "area", "lang", "year"):
            value = _s(selected.get(key)).strip()
            if value and value != "全部":
                params[key] = value
        try:
            root = self._api_get("/filter/qjvideo", params)
            rows = root.get("list") or []
            if not isinstance(rows, list):
                rows = _unpack_array(rows)
            return {
                "list": [_short_vod(x) for x in rows if isinstance(x, dict)],
                "page": _integer(root.get("page"), page),
                "pagecount": _integer(root.get("pagecount"), page),
                "limit": _integer(root.get("limit"), 24),
                "total": _integer(root.get("total"), 0),
            }
        except Exception:
            return {"list": [], "page": page, "pagecount": page,
                    "limit": 24, "total": 0}

    def _search_bases(self, keyword, bases, timeout=12):
        """按候选 base 依次打搜索；返回 (行数据, 是否拿到过有效响应)。"""
        answered = False
        for base in bases:
            try:
                url = base + "/vod/search?" + _urlencode({"wd": keyword})
                root = _decode_payload(_http_get(url, timeout=timeout))
            except Exception:
                continue
            if isinstance(root, dict):
                code = root.get("code")
                rows = _unpack_array(root.get("data") if root.get("data") is not None
                                     else root.get("list"))
                rows = [x for x in rows if isinstance(x, dict)]
                if not rows and code not in (0, 1, "0", "1", None):
                    continue
            elif isinstance(root, list):
                rows = [x for x in root if isinstance(x, dict)]
            else:
                continue
            answered = True
            with self._lock:
                self.api_bases = _unique([base] + self.api_bases)
                self.vod_bases = _unique([base] + self.vod_bases)
            if rows:
                return rows, True
        return [], answered

    def _search_request(self, keyword, timeout=12):
        bases = _unique(list(self.api_bases) + list(self.vod_bases) + [DEFAULT_API_BASE])
        rows, answered = self._search_bases(keyword, bases, timeout)
        if rows or answered:
            return rows
        # 一个 base 都没应答，可能是接口地址换了：拉一次配置再试。
        try:
            self._refresh_config()
        except Exception:
            pass
        bases = _unique(list(self.api_bases) + list(self.vod_bases) + [DEFAULT_API_BASE])
        rows, _answered = self._search_bases(keyword, bases, timeout)
        return rows

    @staticmethod
    def _rank_search(rows, keyword):
        items = []
        seen = set()
        for row in rows:
            item = _short_vod(row)
            vod_id = _s(item.get("vod_id"))
            name = _s(item.get("vod_name"))
            if not vod_id or not name or vod_id in seen:
                continue
            seen.add(vod_id)
            items.append(item)
        target = _SPACE_RE.sub(u"", _normalize_keyword(keyword))
        if target:
            def weight(entry):
                name = _SPACE_RE.sub(u"", _s(entry.get("vod_name")))
                if name == target:
                    return 0
                if name.startswith(target):
                    return 1
                if target in name:
                    return 2
                return 3
            items.sort(key=weight)
        return items

    def searchContent(self, key, quick=False, pg="1"):
        page = max(1, _integer(pg, 1))
        keyword = _normalize_keyword(key)
        if not keyword:
            return {"list": [], "page": 1, "pagecount": 0, "limit": 0, "total": 0}
        if page > 1:
            # 站点搜索只有一页结果，翻页时不再重复请求。
            return {"list": [], "page": page, "pagecount": 1, "limit": 0, "total": 0}
        cache_key = "search:" + keyword
        cached = _CACHE.get(cache_key)
        if cached is not None:
            return cached
        rows = []
        matched = keyword
        deadline = time.time() + 20
        for index, variant in enumerate(_search_variants(keyword)):
            if index > 0 and time.time() >= deadline:
                break
            attempts = 2 if index == 0 else 1
            for attempt in range(attempts):
                try:
                    rows = self._search_request(variant, timeout=9)
                except Exception:
                    rows = []
                if rows:
                    matched = variant
                    break
                if time.time() >= deadline:
                    break
                time.sleep(0.25 * (attempt + 1))
            if rows:
                break
        items = self._rank_search(rows, matched)
        result = {
            "list": items,
            "page": 1,
            "pagecount": 1 if items else 0,
            "limit": len(items),
            "total": len(items),
        }
        if items:
            _CACHE.set(cache_key, result, 300)
        return result

    def searchContentPage(self, key, quick=False, pg="1"):
        return self.searchContent(key, quick, pg)

    def _detail_info(self, vod_id):
        cache_key = "detail:" + _s(vod_id)
        cached = _CACHE.get(cache_key)
        if cached is not None:
            return cached
        if "://" in _s(vod_id):
            root = _decode_payload(_http_get(_s(vod_id), timeout=20))
        else:
            root = self._api_get("/vod/play", {"id": _s(vod_id)}, timeout=20)
        rows = _unpack_array(root.get("list") or root.get("data"))
        if not rows or not isinstance(rows[0], dict):
            raise ValueError("empty detail")
        info = rows[0]
        _CACHE.set(cache_key, info, 1800)
        return info

    def detailContent(self, ids):
        try:
            vod_id = _s(ids[0]).strip()
            info = self._detail_info(vod_id)
            from_list = _s(info.get("vod_play_from")).split("$$$")
            url_list = _s(info.get("vod_play_url")).split("$$$")
            names = []
            playlists = []
            for index, route_name in enumerate(from_list):
                route_name = _clean(route_name) or ("线路%d" % (index + 1))
                line = url_list[index] if index < len(url_list) else ""
                episodes = []
                for part in line.split("#"):
                    if not part:
                        continue
                    if "$" in part:
                        title, play_url = part.split("$", 1)
                        title = _clean(title) or "播放"
                    else:
                        title, play_url = "播放", part
                    if not play_url:
                        continue
                    # 把影片 ID 带回 playerContent，防止同名线路串用其他影片的解析器。
                    episodes.append(title + "$" + vod_id + "@" + play_url)
                if episodes:
                    names.append(route_name)
                    playlists.append("#".join(episodes))
            vod = {
                "vod_id": vod_id,
                "vod_name": _clean(info.get("vod_name")),
                "vod_pic": _picture(info.get("vod_pic") or info.get("vod_pic_thumb")),
                "vod_remarks": _clean(info.get("vod_remarks")),
                "vod_year": _s(info.get("vod_year")),
                "vod_area": _s(info.get("vod_area")),
                "vod_class": _s(info.get("vod_class") or info.get("vod_type")),
                "vod_actor": _s(info.get("vod_actor")),
                "vod_director": _s(info.get("vod_director")),
                "vod_content": _clean(info.get("vod_content") or info.get("vod_blurb")),
                "type_name": _s(info.get("type_name")),
                "vod_play_from": "$$$".join(names),
                "vod_play_url": "$$$".join(playlists),
            }
            return {"list": [vod]}
        except Exception:
            return {"list": []}

    @staticmethod
    def _split_play_id(raw_id):
        raw_id = _s(raw_id)
        if "@" in raw_id:
            vod_id, play_url = raw_id.split("@", 1)
            if vod_id.isdigit() and play_url:
                return vod_id, play_url
        return "", raw_id

    @staticmethod
    def _route_parsers(info, flag):
        from_list = _s(info.get("vod_play_from")).split("$$$")
        groups = info.get("play_from_parsers") or []
        if not isinstance(groups, list):
            groups = _unpack_array(groups)
        for index, name in enumerate(from_list):
            if _clean(name) == _clean(flag) and index < len(groups):
                group = groups[index]
                return group if isinstance(group, list) else []
        return []

    @staticmethod
    def _json_path(root, path):
        current = root
        for part in _s(path or "url").split("."):
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return ""
        return _s(current).strip()

    @staticmethod
    def _direct_video(url):
        lower = url.lower()
        return (re.search(r"\.m3u8(?:$|\?)", lower) is not None
                or re.search(r"\.mp4(?:$|\?)", lower) is not None
                or "mime_type=video_mp4" in lower)

    def playerContent(self, flag, id, vipFlags):
        vod_id, play_url = self._split_play_id(id)
        play_url = _s(play_url).strip()
        if not play_url:
            return {"parse": 0, "url": ""}
        if play_url.startswith(("http://", "https://")) and self._direct_video(play_url):
            return {"parse": 0, "url": play_url,
                    "header": {"User-Agent": USER_AGENT}}
        try:
            info = self._detail_info(vod_id) if vod_id else {}
            parsers = self._route_parsers(info, flag)
        except Exception:
            parsers = []
        if not parsers:
            is_web_page = play_url.startswith(("http://", "https://")) and not self._direct_video(play_url)
            return {"parse": 1 if is_web_page else 0,
                    "url": play_url, "header": {"User-Agent": USER_AGENT}}
        for parser in parsers:
            if not isinstance(parser, dict) or not parser.get("url"):
                continue
            try:
                template = _s(parser.get("url"))
                encoded = quote(_bytes(play_url), safe="")
                parser_url = (template.replace("{url}", encoded)
                              if "{url}" in template else template + encoded)
                parser_type = _s(parser.get("type") or "json").lower()
                if parser_type != "json":
                    return {"parse": 1, "url": parser_url,
                            "header": {"User-Agent": USER_AGENT}}
                headers = parser.get("header") or parser.get("headers") or {}
                root = None
                for attempt in range(2):
                    try:
                        root = json.loads(_http_get(parser_url, timeout=20, headers=headers))
                        break
                    except Exception:
                        if attempt == 0:
                            time.sleep(0.2)
                if not isinstance(root, dict):
                    continue
                final_url = self._json_path(root, parser.get("jsonPlayUrl") or "url")
                if final_url.startswith("//"):
                    final_url = "https:" + final_url
                elif final_url and not final_url.startswith(("http://", "https://")):
                    final_url = urljoin(parser_url, final_url)
                if final_url.startswith(("http://", "https://")):
                    return {"parse": 0, "url": final_url,
                            "header": {"User-Agent": USER_AGENT}}
            except Exception:
                continue
        # 解析失败时不伪造视频地址；网页源交给 TVBox 嗅探，令牌源原样返回报错。
        return {"parse": 1 if play_url.startswith(("http://", "https://")) else 0,
                "url": play_url, "header": {"User-Agent": USER_AGENT}}

    def isVideoFormat(self, url):
        return self._direct_video(_s(url))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        # 本插件不走本地代理，保留空实现供部分 TVBox 版本调用。
        return None
