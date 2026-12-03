# -*- coding: utf-8 -*-
# 秒看4K（初忆┃秒看4K）：由 csp_MiaoKan4K（spider.jar）移植的 TVBox / 鱼壳 / OK影视 Python 插件。
# 用法：文件放到手机 /sdcard/py/MiaoKan4K.py，站点配置 api 填 file:///sdcard/py/MiaoKan4K.py
#
# v5（修「搜索点进去播不了 / 分类点进去能播」）：
#   1. 解析回来的地址先验真伪：后缀写着 m3u8 但内容不是播放列表、或拿回来的是一堆非媒体内容，
#      一律判死换线，不再当可播地址交给播放器
#   2. 站点对部分片会回一段几十秒的广告片当播放地址：读完整播放列表判断总时长/分片数，
#      疑似广告就换下一条线路；全站都在回广告时才退而用它，别黑屏
#   3. 换线候选从 6 条放宽到 14 条、最多探 8 条（原来只探 3 条，搜索结果线路多、前几条失效就卡死）
#   4. 详情缓存过期时，播放前补拉一次详情，保证还有其它线路可换
#   5. 第三方解析/探活的超时收紧，播放请求更快返回，不把客户端拖到超时
#
# v4（修「播放慢 / 播放失败」）：
#   1. 解析结果必须是真的 http 地址才算成功——以前站点回「无权/解析失败」时，
#      插件把一串线路令牌当播放地址丢给播放器，播放器只能转圈到失败
#   2. 解析出来的地址先探第一个切片：403/404/401、返回网页冒充的，一律不交给播放器；
#      死链/慢线自动换同集的其它线路，点的那条线路优先尊重
#   3. 线路按实测健康度排序：能播且快的靠前，判死的排最后；4K 码率太挑带宽，默认不排第一
#   4. 播放地址按「线路+集地址」缓存 15 分钟，同一线路连播多集不再重复解析
#   5. 站点解析额度是按线路单独算的：某条线路回「无权」只停那条，其它线路照试
#   6. 整条播放链路限时 8 秒，最坏情况也不会把播放器卡死
#
# v3（修「OK影视里进站点看不到内容」）：
#   1. 网络层改成优先走 requests（这个客户端里懂片、南瓜这些能正常用的插件都是 requests），
#      requests 不可用时才退回 urllib；两者都取不到也不让模块挂掉
#   2. 顶层不再硬依赖 urllib.request / threading / gzip —— 这几个模块只要缺一个，
#      整个插件在 import 阶段就会失败，客户端表现就是进站点一片空白
#   3. 去掉后台线程登录：进站点不联网，登录改成用到时再同步做（0.1 秒级）
#   4. 所有请求都有连接/读取两段超时 + 总时间预算，站点慢就按时间返回，不拖客户端
#   5. 首页拿不到数据时仍返回 7 个分类，并且换一条接口再试，不会整页空白
#   6. 主机连续失败会短暂静默，避免每进一次页面都干等
#
# 移植说明：
#   原版是 Java 爬虫（com.github.catvod.spider.MiaoKan4K），接口走 App 那一套：
#   POST {host}/api.php/getappapi.index/{方法}，请求体与响应体都是 AES/CBC/PKCS5 + Base64。
#   这里换成标准 Python Spider（from base.spider import Spider），接口、加密、字段一一对应。
#   AES 用纯 Python 实现，不依赖 pycryptodome，TVBox 自带环境直接能跑。
#
# 可选 ext（不填就用内置默认值）：
#   {"host":"http://mksp1080.top:1688/api.php","key":"...","iv":"...",
#    "user":"123451","pwd":"123456","device":"..."}
import base64
import json
import re
import time

# ---------------------------------------------------------------- 网络后端探测
# requests 优先：这个客户端里能正常跑的插件都是 requests
_SESSION = None
_URLOPEN = None
_NET_BACKEND = 'none'

try:
    import requests as _requests
    try:
        _SESSION = _requests.Session()
    except Exception:
        _SESSION = None
    if _SESSION is not None:
        _NET_BACKEND = 'requests'
except Exception:
    _requests = None

if _NET_BACKEND == 'none':
    try:
        import urllib.request as _urllib_request
        import urllib.parse as _urllib_parse
        _URLOPEN = _urllib_request.urlopen
        _NET_BACKEND = 'urllib'
    except Exception:
        _urllib_request = None
        _urllib_parse = None
        _URLOPEN = None

_GZIP = None
try:
    import gzip as _gzip_mod
    _GZIP = _gzip_mod
except Exception:
    _GZIP = None

try:
    from base.spider import Spider as _SpiderBase
except Exception:
    try:
        import sys as _sys
        _sys.path.append('..')
        from base.spider import Spider as _SpiderBase
    except Exception:
        class _SpiderBase(object):
            def init(self, extend=''):
                return None


# ---------------------------------------------------------------- 基础配置
DEFAULT_HOST = 'http://mksp1080.top:1688/api.php'
DEFAULT_KEY = 'c60d88b2eep53za8'
DEFAULT_IV = 'c60d88b2eep53za8'
DEFAULT_PREFIX = 'getappapi.index'
DEFAULT_UA = 'okhttp/3.10.0'
DEFAULT_VERSION = '220'
DEFAULT_DEVICE = '291b226282010337c9443590d6457be15'
DEFAULT_USER = '123451'
DEFAULT_PWD = '123456'

CONNECT_TIMEOUT = 3.5     # 建连超时：网络不通时快速失败，不拖客户端
READ_TIMEOUT = 5.5        # 读取超时
RETRY = 2
RETRY_BACKOFF = 0.25
TOTAL_BUDGET = 8

HOME_TTL = 1800
CATEGORY_TTL = 120
SEARCH_TTL = 180
DETAIL_TTL = 600
EMPTY_TTL = 20
DEAD_HOST_TTL = 30        # 主机连续失败后的静默时间

# ---- 播放链路 ----
PROBE_CONNECT = 2.0       # 探活建连超时
PROBE_READ = 2.5          # 探活读取超时
PROBE_BYTES = 8192        # 探活只取开头这么多，看到 #EXTM3U 就停
PLAY_TTL = 900            # 解析出来的播放地址缓存多久
PLAY_BUDGET = 8.0         # 一次播放最多花多久（含换线）
MAX_CANDIDATES = 14       # 最多试几条线路
MAX_PROBES = 8            # 最多探活几次
AD_LINE_TTL = 180         # 某条线路回广告/占位后的静默时间
PARSE_BLOCK_TTL = 60      # 连续多条线路都回「无权」时的短暂静默
LINE_DEAD_TTL = 300       # 单条线路解析失败的静默时间
QUOTA_TTL = 300           # 单条线路被限流/额度用光后的静默时间
CDN_DEAD_TTL = 600        # 线路解析出来但拉不到流的静默时间

FALLBACK_CLASSES = [
    {'type_id': '1', 'type_name': '电影'},
    {'type_id': '2', 'type_name': '剧集'},
    {'type_id': '3', 'type_name': '综艺'},
    {'type_id': '4', 'type_name': '动漫'},
    {'type_id': '5', 'type_name': '记录片'},
    {'type_id': '6', 'type_name': '短剧'},
    {'type_id': '7', 'type_name': '少儿'},
]

VIDEO_RE = re.compile(r'\.(m3u8|m3u|mp4|flv|mkv|ts|mov)(\?|$)', re.I)

# 广告/占位播放列表的判定：站点对部分版权片会回一段几十秒的广告 HLS
AD_MAX_DURATION = 100.0   # 播放列表总时长低于这个值，基本是广告/预告
AD_MAX_SEGS = 12          # 分片数也少
AD_HOST_HINTS = ('wxsnsencsvp.wxs.qq.com', 'wxs.qlogo.cn', 'res.wx.qq.com')

_cache = {}
_STATE = {'token': '', 'ts': 0.0, 'fail': 0, 'dead_until': 0.0, 'public_parse': ''}
_PROVIDER = {}            # 线路健康：from -> {speed, dead_until, ts}
_PARSE_GATE = {'blocked_until': 0.0, 'msg': ''}
_PLAY_CACHE = {}          # 播放地址缓存：key -> (url, ts)


# ---------------------------------------------------------------- 不依赖 urllib 的编码
def _quote(value):
    raw = value.encode('utf-8') if not isinstance(value, bytes) else value
    out = []
    for byte in raw:
        ch = chr(byte)
        if byte < 128 and (ch.isalnum() or ch in '-_.~'):
            out.append(ch)
        else:
            out.append('%%%02X' % byte)
    return ''.join(out)


def _urlencode(data):
    parts = []
    for key, value in (data or {}).items():
        if value is None:
            continue
        parts.append('%s=%s' % (_quote(str(key)), _quote(str(value))))
    return '&'.join(parts)


# ---------------------------------------------------------------- 纯 Python AES
# 说明：站点把响应体整体 AES-CBC 加密后返回，首页 280KB、详情 440KB+。
# 逐字节查表的老写法在手机上要 8~20 秒，客户端早超时了，所以解密走 32 位字查表，快十几倍。
def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11B
    return a & 0xFF


def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _build_tables():
    sbox = [0] * 256
    inv = [0] * 256
    p = 1
    q = 1
    while True:
        p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4))
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    for i in range(256):
        inv[sbox[i]] = i
    td0, td1, td2, td3 = [], [], [], []
    for i in range(256):
        v = inv[i]
        td0.append((_gmul(v, 14) << 24) | (_gmul(v, 9) << 16) | (_gmul(v, 13) << 8) | _gmul(v, 11))
        td1.append((_gmul(v, 11) << 24) | (_gmul(v, 14) << 16) | (_gmul(v, 9) << 8) | _gmul(v, 13))
        td2.append((_gmul(v, 13) << 24) | (_gmul(v, 11) << 16) | (_gmul(v, 14) << 8) | _gmul(v, 9))
        td3.append((_gmul(v, 9) << 24) | (_gmul(v, 13) << 16) | (_gmul(v, 11) << 8) | _gmul(v, 14))
    return sbox, inv, td0, td1, td2, td3


_SBOX, _INV_SBOX, _TD0, _TD1, _TD2, _TD3 = _build_tables()


class _AES(object):
    def __init__(self, key):
        self.key = key
        self.nk = len(key) // 4
        self.nr = self.nk + 6
        self.rk = self._expand(key)
        self.w = []
        for round_index in range(self.nr + 1):
            block = self.rk[round_index]
            self.w.append((block[0] << 24) | (block[1] << 16) | (block[2] << 8) | block[3])
            self.w.append((block[4] << 24) | (block[5] << 16) | (block[6] << 8) | block[7])
            self.w.append((block[8] << 24) | (block[9] << 16) | (block[10] << 8) | block[11])
            self.w.append((block[12] << 24) | (block[13] << 16) | (block[14] << 8) | block[15])
        # 解密轮密钥：中间轮要先过一轮 InvMixColumns，表驱动解密才对得上
        for r in range(1, self.nr):
            base = 4 * r
            for j in range(4):
                x = self.w[base + j]
                self.w[base + j] = (
                    _TD0[_SBOX[(x >> 24) & 0xFF]] ^ _TD1[_SBOX[(x >> 16) & 0xFF]]
                    ^ _TD2[_SBOX[(x >> 8) & 0xFF]] ^ _TD3[_SBOX[x & 0xFF]]
                )

    def _expand(self, key):
        nk, nr = self.nk, self.nr
        w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (nr + 1)):
            tmp = list(w[i - 1])
            if i % nk == 0:
                tmp = tmp[1:] + tmp[:1]
                tmp = [_SBOX[b] for b in tmp]
                tmp[0] ^= rcon
                rcon = _gmul(rcon, 2)
            elif nk > 6 and i % nk == 4:
                tmp = [_SBOX[b] for b in tmp]
            w.append([w[i - nk][j] ^ tmp[j] for j in range(4)])
        rk = []
        for r in range(nr + 1):
            block = []
            for c in range(4):
                block.extend(w[r * 4 + c])
            rk.append(block)
        return rk

    # ---- 加密（请求体很小，走直观实现即可）
    def encrypt_block(self, block):
        s = list(block)
        rk = self.rk[0]
        for i in range(16):
            s[i] ^= rk[i]
        for r in range(1, self.nr):
            s = [_SBOX[b] for b in s]
            s[1], s[5], s[9], s[13] = s[5], s[9], s[13], s[1]
            s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
            s[3], s[7], s[11], s[15] = s[15], s[3], s[7], s[11]
            for c in range(4):
                i = 4 * c
                a0, a1, a2, a3 = s[i], s[i + 1], s[i + 2], s[i + 3]
                s[i] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
                s[i + 1] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
                s[i + 2] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
                s[i + 3] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
            rk = self.rk[r]
            for i in range(16):
                s[i] ^= rk[i]
        s = [_SBOX[b] for b in s]
        s[1], s[5], s[9], s[13] = s[5], s[9], s[13], s[1]
        s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
        s[3], s[7], s[11], s[15] = s[15], s[3], s[7], s[11]
        rk = self.rk[self.nr]
        for i in range(16):
            s[i] ^= rk[i]
        return bytes(s)

    # ---- 解密（32 位字查表）
    def decrypt_int(self, value):
        w = self.w
        nr = self.nr
        base = 4 * nr
        s0 = (value >> 96) ^ w[base]
        s1 = ((value >> 64) & 0xFFFFFFFF) ^ w[base + 1]
        s2 = ((value >> 32) & 0xFFFFFFFF) ^ w[base + 2]
        s3 = (value & 0xFFFFFFFF) ^ w[base + 3]
        for r in range(nr - 1, 0, -1):
            b = 4 * r
            t0 = _TD0[(s0 >> 24) & 0xFF] ^ _TD1[(s3 >> 16) & 0xFF] ^ _TD2[(s2 >> 8) & 0xFF] ^ _TD3[s1 & 0xFF] ^ w[b]
            t1 = _TD0[(s1 >> 24) & 0xFF] ^ _TD1[(s0 >> 16) & 0xFF] ^ _TD2[(s3 >> 8) & 0xFF] ^ _TD3[s2 & 0xFF] ^ w[b + 1]
            t2 = _TD0[(s2 >> 24) & 0xFF] ^ _TD1[(s1 >> 16) & 0xFF] ^ _TD2[(s0 >> 8) & 0xFF] ^ _TD3[s3 & 0xFF] ^ w[b + 2]
            t3 = _TD0[(s3 >> 24) & 0xFF] ^ _TD1[(s2 >> 16) & 0xFF] ^ _TD2[(s1 >> 8) & 0xFF] ^ _TD3[s0 & 0xFF] ^ w[b + 3]
            s0, s1, s2, s3 = t0, t1, t2, t3
        o0 = (_INV_SBOX[(s0 >> 24) & 0xFF] << 24) | (_INV_SBOX[(s3 >> 16) & 0xFF] << 16) | (_INV_SBOX[(s2 >> 8) & 0xFF] << 8) | _INV_SBOX[s1 & 0xFF]
        o1 = (_INV_SBOX[(s1 >> 24) & 0xFF] << 24) | (_INV_SBOX[(s0 >> 16) & 0xFF] << 16) | (_INV_SBOX[(s3 >> 8) & 0xFF] << 8) | _INV_SBOX[s2 & 0xFF]
        o2 = (_INV_SBOX[(s2 >> 24) & 0xFF] << 24) | (_INV_SBOX[(s1 >> 16) & 0xFF] << 16) | (_INV_SBOX[(s0 >> 8) & 0xFF] << 8) | _INV_SBOX[s3 & 0xFF]
        o3 = (_INV_SBOX[(s3 >> 24) & 0xFF] << 24) | (_INV_SBOX[(s2 >> 16) & 0xFF] << 16) | (_INV_SBOX[(s1 >> 8) & 0xFF] << 8) | _INV_SBOX[s0 & 0xFF]
        o0 ^= w[0]
        o1 ^= w[1]
        o2 ^= w[2]
        o3 ^= w[3]
        return (o0 << 96) | (o1 << 64) | (o2 << 32) | o3

    def decrypt_block(self, block):
        return self.decrypt_int(int.from_bytes(block, 'big')).to_bytes(16, 'big')

    def decrypt_cbc(self, raw, iv):
        """整段 CBC 解密，返回字节串（已去 PKCS7 填充）。"""
        total = len(raw)
        if not total or total % 16:
            return b''
        out = bytearray(total)
        prev = int.from_bytes(iv, 'big')
        decrypt = self.decrypt_int
        for offset in range(0, total, 16):
            chunk = int.from_bytes(raw[offset:offset + 16], 'big')
            plain = decrypt(chunk) ^ prev
            out[offset:offset + 16] = plain.to_bytes(16, 'big')
            prev = chunk
        if out:
            pad_len = out[-1]
            if 1 <= pad_len <= 16 and pad_len <= total:
                out = out[:-pad_len]
        return bytes(out)


# ---------------------------------------------------------------- 小工具
def text(value):
    return '' if value is None else str(value).strip()


def page_of(value):
    match = re.match(r'\s*[+-]?\d+', text(value))
    return max(1, int(match.group(0))) if match else 1


def as_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            out = json.loads(value)
            return out if isinstance(out, list) else []
        except Exception:
            return []
    return []


def cached(key, ttl, loader, empty=None):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < hit[1]:
        return hit[2]
    try:
        value = loader()
    except Exception:
        value = None
    if value:
        _cache[key] = (now, ttl, value)
        return value
    _cache[key] = (now, EMPTY_TTL, value if value is not None else empty)
    return value if value is not None else empty


def clean_html(value):
    s = text(value)
    if not s:
        return ''
    s = re.sub(r'<[^>]+>', '', s)
    s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    return s.strip()


# ---------------------------------------------------------------- 主体
class Spider(_SpiderBase):
    def getName(self):
        return '秒看'

    def init(self, extend=''):
        self.host = DEFAULT_HOST
        self.key = DEFAULT_KEY
        self.iv = DEFAULT_IV
        self.prefix = DEFAULT_PREFIX
        self.ua = DEFAULT_UA
        self.version = DEFAULT_VERSION
        self.device = DEFAULT_DEVICE
        self.user = DEFAULT_USER
        self.pwd = DEFAULT_PWD
        self.token = _STATE.get('token') or ''
        self.filters = {}
        self.classes = []

        ext = {}
        if isinstance(extend, dict):
            ext = extend
        else:
            raw = text(extend)
            if raw.startswith('{') and raw.endswith('}'):
                try:
                    parsed = json.loads(raw)
                    ext = parsed if isinstance(parsed, dict) else {}
                except Exception:
                    ext = {}

        if ext.get('host'):
            host = text(ext.get('host'))
            if not host.endswith('/api.php'):
                host = host.rstrip('/') + '/api.php'
            self.host = host
        if ext.get('key'):
            self.key = text(ext.get('key'))
        if ext.get('iv'):
            self.iv = text(ext.get('iv'))
        if ext.get('device'):
            self.device = text(ext.get('device'))
        if ext.get('user') and ext.get('pwd'):
            self.user, self.pwd = text(ext.get('user')), text(ext.get('pwd'))

        # 进站点这一步不联网，只把密码学对象准备好（毫秒级）
        self._init_cipher()
        self._cache_clear_on_init = False
        return None

    def _init_cipher(self):
        key = self.key.encode('utf-8')[:32]
        iv = self.iv.encode('utf-8')[:16]
        if len(key) not in (16, 24, 32) or len(iv) != 16:
            key = DEFAULT_KEY.encode('utf-8')
            iv = DEFAULT_IV.encode('utf-8')
        self._key = key
        self._iv = iv
        self._enc = _AES(key)
        self._dec = _AES(key)

    # ------------------------------------------------------------ AES 封装
    def _encrypt(self, plain):
        raw = plain.encode('utf-8')
        pad_len = 16 - len(raw) % 16
        raw = raw + bytes([pad_len]) * pad_len
        out = b''
        prev = self._iv
        for i in range(0, len(raw), 16):
            block = bytes(a ^ b for a, b in zip(raw[i:i + 16], prev))
            prev = self._enc.encrypt_block(block)
            out += prev
        return base64.b64encode(out).decode('ascii')

    def _decrypt(self, cipher):
        s = text(cipher)
        if not s:
            return ''
        s = s.replace('\\/', '/').replace('-', '+').replace('_', '/')
        s += '=' * (-len(s) % 4)
        try:
            raw = base64.b64decode(s)
        except Exception:
            return ''
        if not raw or len(raw) % 16:
            return ''
        try:
            out = self._dec.decrypt_cbc(raw, self._iv)
        except Exception:
            return ''
        if not out:
            return ''
        try:
            return out.decode('utf-8')
        except Exception:
            return out.decode('utf-8', 'ignore')

    # ------------------------------------------------------------ 网络
    def _headers(self, extra=None, with_token=True):
        hdrs = {
            'User-Agent': self.ua,
            'app-version-code': self.version,
            'app-user-device-id': self.device,
            'Accept-Encoding': 'gzip',
        }
        if with_token and self.token:
            hdrs['app-user-token'] = self.token
        if extra:
            for key, value in extra.items():
                if key and value is not None:
                    hdrs[text(key)] = text(value)
        return hdrs

    def _http(self, url, body=None, headers=None, retry=RETRY, budget=None):
        if _NET_BACKEND == 'none':
            return '{"_err":"no http backend"}'
        now = time.time()
        if _STATE.get('dead_until', 0) > now:
            return '{"_err":"host cooling down"}'
        deadline = now + float(budget or TOTAL_BUDGET)
        hdrs = {'User-Agent': self.ua}
        hdrs.update(headers or {})
        data = body.encode('utf-8') if isinstance(body, str) else body
        last = ''
        for i in range(max(1, int(retry))):
            left = deadline - time.time()
            if left <= 0.8:
                break
            wait = min(READ_TIMEOUT, left)
            conn = min(CONNECT_TIMEOUT, left)
            try:
                if _NET_BACKEND == 'requests':
                    resp = _SESSION.post(url, data=data, headers=hdrs, timeout=(conn, wait))
                    try:
                        # requests 会自动解 gzip
                        payload = resp.text
                    finally:
                        try:
                            resp.close()
                        except Exception:
                            pass
                    _STATE['fail'] = 0
                    return payload or ''
                req = _urllib_request.Request(url, data=data, headers=hdrs)
                resp = _URLOPEN(req, timeout=wait)
                try:
                    raw = resp.read()
                    encoding = ''
                    try:
                        encoding = text(resp.headers.get('Content-Encoding')).lower()
                    except Exception:
                        encoding = ''
                finally:
                    try:
                        resp.close()
                    except Exception:
                        pass
                if _GZIP is not None and (encoding == 'gzip' or raw[:2] == b'\x1f\x8b'):
                    try:
                        raw = _GZIP.decompress(raw)
                    except Exception:
                        pass
                _STATE['fail'] = 0
                return raw.decode('utf-8', 'ignore')
            except Exception as exc:
                last = str(exc)
                if i + 1 < retry:
                    time.sleep(RETRY_BACKOFF * (i + 1))
        _STATE['fail'] = int(_STATE.get('fail', 0) or 0) + 1
        if _STATE['fail'] >= 3:
            _STATE['dead_until'] = time.time() + DEAD_HOST_TTL
            _STATE['fail'] = 0
        return '{"_err":"%s"}' % last.replace('"', "'").replace('\\', '/')

    def _get(self, url, headers=None, timeout=(3.0, 6.0), max_bytes=262144, full=False):
        """普通 GET：取网页/解析接口/探活都用它，bytes 或 None 返回。
        full=True 时读完整个（最多 max_bytes），用于把 m3u8 整份读下来判断是不是广告。"""
        hdrs = {'User-Agent': self.ua}
        hdrs.update(headers or {})
        if _NET_BACKEND == 'requests':
            try:
                resp = _SESSION.get(url, headers=hdrs, timeout=timeout, stream=True, allow_redirects=True)
            except Exception:
                return None, 0, 0.0
            code = int(getattr(resp, 'status_code', 0) or 0)
            start = time.time()
            buf = b''
            try:
                for chunk in resp.iter_content(2048):
                    buf += chunk
                    if len(buf) >= max_bytes or (not full and b'#EXTM3U' in buf[:1024]):
                        break
            except Exception:
                pass
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
            return buf, code, time.time() - start
        if _URLOPEN is not None:
            try:
                req = _urllib_request.Request(url, headers=hdrs)
                start = time.time()
                resp = _URLOPEN(req, timeout=max(timeout))
                try:
                    code = int(getattr(resp, 'code', 0) or 0)
                    buf = resp.read(max_bytes)
                finally:
                    try:
                        resp.close()
                    except Exception:
                        pass
                return buf, code, time.time() - start
            except Exception:
                return None, 0, 0.0
        return None, 0, 0.0

    def _url(self, path, query=None):
        url = self.host + '/' + self.prefix + '/' + path.lstrip('/')
        if query:
            params = {}
            for key, value in query.items():
                if value is None:
                    continue
                params[key] = value
            if params:
                url += '?' + _urlencode(params)
        return url

    def _decode_body(self, raw):
        txt = text(raw)
        if not txt:
            return {}
        try:
            obj = json.loads(txt)
        except Exception:
            return {}
        if not isinstance(obj, dict):
            return {}
        if 'data' in obj and isinstance(obj['data'], str):
            plain = self._decrypt(obj['data'])
            if plain:
                try:
                    out = json.loads(plain)
                    return out if isinstance(out, dict) else {'data': out}
                except Exception:
                    return {}
            return {}
        return obj

    def _api(self, path, params=None, query=None, form=None, retry=RETRY, budget=None):
        if form is not None:
            body = _urlencode(form)
        else:
            payload = json.dumps(params or {}, ensure_ascii=False, separators=(',', ':'))
            body = 'data=' + _quote(self._encrypt(payload))
        hdrs = self._headers({'Content-Type': 'application/x-www-form-urlencoded'})
        raw = self._http(self._url(path, query), body, hdrs, retry=retry, budget=budget)
        return self._decode_body(raw)

    # ------------------------------------------------------------ 登录（用到时才做）
    def _ensure_token(self):
        if self.token:
            return self.token
        if _STATE.get('token') and time.time() - _STATE.get('ts', 0) < 900:
            self.token = _STATE['token']
            return self.token
        token = ''
        try:
            token = self._do_login()
        except Exception:
            token = ''
        if not token:
            try:
                token = self._do_register()
            except Exception:
                token = ''
        if token:
            self.token = token
            _STATE['token'] = token
            _STATE['ts'] = time.time()
        return token

    def _do_login(self):
        body = _urlencode({'user_name': self.user, 'password': self.pwd})
        hdrs = self._headers({'Content-Type': 'application/x-www-form-urlencoded'}, with_token=False)
        raw = self._http(self._url('appLogin'), body, hdrs, retry=1, budget=5)
        obj = self._decode_body(raw)
        user = obj.get('user') if isinstance(obj, dict) else None
        if isinstance(user, dict):
            token = text(user.get('auth_token') or user.get('token'))
            if token:
                return token
        return text(obj.get('token') or obj.get('auth_token')) if isinstance(obj, dict) else ''

    def _do_register(self):
        name = 'mk%06d' % (int(time.time()) % 1000000)
        pwd = 'a123456'
        body = _urlencode({'user_name': name, 'password': pwd})
        hdrs = self._headers({'Content-Type': 'application/x-www-form-urlencoded'}, with_token=False)
        raw = self._http(self._url('appRegister'), body, hdrs, retry=1, budget=5)
        obj = self._decode_body(raw)
        user = obj.get('user') if isinstance(obj, dict) else None
        if isinstance(user, dict):
            token = text(user.get('auth_token') or user.get('token'))
            if token:
                self.user, self.pwd = name, pwd
                return token
        return ''

    # ------------------------------------------------------------ 首页
    def _home_data(self):
        def load():
            data = self._api('init', {}, retry=2, budget=6)
            if isinstance(data, dict) and (data.get('type_list') or data.get('recommend_list')):
                return data
            # init 不通或没数据：换分类列表接口再试一次
            extra = self._api('typeFilterVodList', {}, query={'type_id': 0, 'page': 1}, retry=1, budget=5)
            if isinstance(extra, dict) and (extra.get('recommend_list') or extra.get('list')):
                merged = dict(data) if isinstance(data, dict) else {}
                merged['recommend_list'] = extra.get('recommend_list') or extra.get('list')
                return merged
            return {}

        data = cached('home', HOME_TTL, load, empty={})
        return data if isinstance(data, dict) else {}

    def _ensure_classes(self):
        if self.classes:
            return self.classes
        data = self._home_data()
        classes, filters = [], {}
        for row in as_list(data.get('type_list')):
            if not isinstance(row, dict):
                continue
            tid = row.get('type_id')
            name = text(row.get('type_name'))
            if tid is None or not name or str(tid) == '0':
                continue
            classes.append({'type_id': str(tid), 'type_name': name})
            ext = row.get('type_extend')
            if isinstance(ext, str):
                try:
                    ext = json.loads(ext)
                except Exception:
                    ext = {}
            if not isinstance(ext, dict):
                continue
            group = []
            for key, label in (('class', '类型'), ('area', '地区'), ('lang', '语言'), ('year', '年份')):
                values = [v.strip() for v in text(ext.get(key)).split(',') if v.strip()]
                if not values:
                    continue
                group.append({
                    'key': key,
                    'name': label,
                    'value': [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in values],
                })
            group.append({'key': 'sort', 'name': '排序', 'value': [
                {'n': '最新', 'v': '1'}, {'n': '最热', 'v': '2'}, {'n': '好评', 'v': '3'}]})
            if group:
                filters[str(tid)] = group
        if not classes:
            classes = [dict(c) for c in FALLBACK_CLASSES]
        self.classes, self.filters = classes, filters
        return classes

    def _vod_item(self, row):
        if not isinstance(row, dict):
            return None
        vid = text(row.get('vod_id'))
        name = text(row.get('vod_name'))
        if not vid or not name:
            return None
        year = text(row.get('vod_year'))
        remarks = text(row.get('vod_remarks'))
        if not remarks and year:
            remarks = year
        return {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': text(row.get('vod_pic')) or text(row.get('vod_pic_slide')),
            'vod_remarks': remarks,
        }

    def _home_videos(self):
        videos, seen = [], set()
        rows = []
        data = self._home_data()
        rows.extend(as_list(data.get('banner_list')))
        rows.extend(as_list(data.get('recommend_list')))
        for row in as_list(data.get('week_list')):
            if isinstance(row, dict):
                rows.extend(as_list(row.get('week_list')))
        for row in rows:
            item = self._vod_item(row)
            if item and item['vod_id'] not in seen:
                seen.add(item['vod_id'])
                videos.append(item)
        if len(videos) < 20:
            extra = cached(
                'home:extra',
                HOME_TTL,
                lambda: self._api('typeFilterVodList', {}, query={'type_id': 1, 'page': 1}, retry=1, budget=5),
                empty={},
            )
            for row in as_list(extra.get('recommend_list')) or as_list(extra.get('list')):
                item = self._vod_item(row)
                if item and item['vod_id'] not in seen:
                    seen.add(item['vod_id'])
                    videos.append(item)
        return videos

    def homeContent(self, filter=False):
        classes, videos = [], []
        try:
            classes = self._ensure_classes()
        except Exception:
            classes = [dict(c) for c in FALLBACK_CLASSES]
        try:
            videos = self._home_videos()
        except Exception:
            videos = []
        return {
            'class': classes or [dict(c) for c in FALLBACK_CLASSES],
            'filters': self.filters or {},
            'list': videos,
        }

    def homeVideoContent(self):
        try:
            return {'list': self._home_videos()}
        except Exception:
            return {'list': []}

    # ------------------------------------------------------------ 分类
    def categoryContent(self, tid, pg, filter, extend):
        tid = text(tid) or '1'
        page = page_of(pg)
        videos = []
        try:
            if isinstance(extend, str):
                try:
                    extend = json.loads(extend) if extend.strip().startswith('{') else {}
                except Exception:
                    extend = {}
            ext = extend if isinstance(extend, dict) else {}
            query = {'type_id': tid, 'page': page}
            for key in ('class', 'area', 'lang', 'year', 'sort'):
                value = text(ext.get(key))
                if value and value != '全部':
                    query[key] = value

            data = cached(
                'cat:%s:%s:%s' % (tid, page, json.dumps(query, sort_keys=True)),
                CATEGORY_TTL,
                lambda: self._api('typeFilterVodList', {}, query=query, retry=2, budget=7),
                empty={},
            )
            rows = as_list(data.get('recommend_list')) or as_list(data.get('list'))
            videos = [v for v in (self._vod_item(r) for r in rows) if v]
        except Exception:
            videos = []
        pagecount = page + 1 if len(videos) >= 20 else page
        return {
            'list': videos,
            'page': page,
            'pagecount': pagecount,
            'limit': len(videos) or 20,
            'total': pagecount * 20,
        }

    # ------------------------------------------------------------ 搜索
    def searchContent(self, key, quick, pg='1'):
        word = text(key)
        if not word:
            return {'list': []}
        page = page_of(pg)
        videos = []
        try:
            for attempt, term in enumerate(self._keywords(word)):
                if attempt:
                    time.sleep(0.2)
                data = cached(
                    'search:%s:%s' % (term, page),
                    SEARCH_TTL,
                    lambda t=term: self._api('searchList', {'page': page}, query={'keywords': t, 'page': page}, retry=2, budget=7),
                    empty={},
                )
                rows = as_list(data.get('search_list')) or as_list(data.get('list'))
                videos = [v for v in (self._vod_item(r) for r in rows) if v]
                if videos:
                    break
        except Exception:
            videos = []
        return {'list': self._rank(videos, word)}

    @staticmethod
    def _keywords(word):
        out = [word]
        base = word
        for a, b in (('《', ''), ('》', ''), ('“', ''), ('”', ''), ('"', ''), (' ', '')):
            base = base.replace(a, b)
        if base and base != word:
            out.append(base)
        trimmed = re.sub(r'(第[0-9一二三四五六七八九十]+季|在线观看|完整版|高清|4K|1080[Pp]?|国语|粤语|中字|全集).*$', '', base).strip()
        if trimmed and trimmed not in out and len(trimmed) >= 2:
            out.append(trimmed)
        if len(base) >= 4:
            head = base[:4]
            if head not in out:
                out.append(head)
        return out

    @staticmethod
    def _rank(videos, word):
        if not videos:
            return videos

        def score(item):
            name = text(item.get('vod_name')).lower()
            target = word.lower()
            if name == target:
                return 0
            if name.startswith(target):
                return 1
            if target in name:
                return 2
            return 3

        order = sorted(range(len(videos)), key=lambda i: (score(videos[i]), i))
        return [videos[i] for i in order]

    # ------------------------------------------------------------ 详情
    @staticmethod
    def _encode_id(payload):
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')

    @staticmethod
    def _decode_id(value):
        s = text(value)
        s += '=' * (-len(s) % 4)
        try:
            return json.loads(base64.urlsafe_b64decode(s.encode('ascii')).decode('utf-8'))
        except Exception:
            return {}

    @staticmethod
    def _line_weight(name):
        """名字排序：蓝光/1080 这类常规码率靠前，4K 码率最高、对带宽最挑，默认往后放。"""
        low = text(name).lower()
        if '4k' in low or '2160' in low:
            return 3
        if '蓝光' in name or 'blu' in low or '1080' in low:
            return 1
        if '720' in low:
            return 2
        return 2

    def _line_rank(self, line):
        """线路排序：本进程里实测能播且快的排前面，判死/出广告的排后面。"""
        now = time.time()
        st = _PROVIDER.get(text(line.get('from'))) or {}
        if st.get('dead_until', 0) > now:
            return (5, 0, 0)
        if st.get('speed'):
            return (0, -st['speed'], 0)
        if line.get('free'):
            return (1, self._line_weight(line.get('name')), 0)
        return (2, self._line_weight(line.get('name')), 0)

    def detailContent(self, ids):
        try:
            return self._detailContent(ids)
        except Exception:
            return {'list': []}

    def _detailContent(self, ids):
        vid = ''
        if isinstance(ids, (list, tuple)) and ids:
            vid = text(ids[0])
        elif ids:
            vid = text(ids)
        vid = vid.split('|')[0].strip()
        if not vid:
            return {'list': []}

        data = cached(
            'detail:%s' % vid,
            DETAIL_TTL,
            lambda: self._api('vodDetail', {}, query={'vod_id': vid}, retry=2, budget=8),
            empty={},
        )
        vod = data.get('vod') if isinstance(data, dict) else None
        if not isinstance(vod, dict):
            return {'list': []}

        self._remember_parse_base(data)

        lines = []
        for row in as_list(data.get('vod_play_list')):
            if not isinstance(row, dict):
                continue
            info = row.get('player_info') if isinstance(row.get('player_info'), dict) else {}
            show = text(info.get('show')) or '线路'
            parse_api = text(info.get('parse'))
            from_code = ''
            headers = info.get('headers') if isinstance(info.get('headers'), dict) else {}
            ua = text(info.get('user_agent'))
            if ua:
                headers = dict(headers)
                headers['User-Agent'] = ua
            eps = []
            free = False
            kind = 1
            for index, ep in enumerate(as_list(row.get('urls'))):
                if not isinstance(ep, dict):
                    continue
                url = text(ep.get('url'))
                if not url:
                    continue
                name = text(ep.get('name')) or ('第%d集' % (index + 1))
                client_parse = text(ep.get('client_parse_url'))
                from_code = from_code or text(ep.get('from'))
                if not index:
                    # 0=直链（最稳）；1=站点自带解析；2=第三方/公共解析（这类最容易回广告）
                    if VIDEO_RE.search(url) and not parse_api:
                        kind = 0
                    elif client_parse or (url.startswith('http') and not parse_api):
                        kind = 2
                    else:
                        kind = 1
                if client_parse or not parse_api or (url.startswith('http') and not parse_api):
                    free = True
                payload = {
                    'p': parse_api,
                    'u': url,
                    't': text(ep.get('token')),
                    'h': headers,
                    'f': text(ep.get('from')),
                    'c': client_parse,
                    'i': index,
                    'v': vid,
                }
                eps.append({'name': name, 'id': self._encode_id(payload)})
            if eps:
                lines.append({
                    'name': show,
                    'from': from_code,
                    'free': free,
                    'kind': kind,
                    'eps': eps,
                    'weight': self._line_weight(show),
                })

        if not lines:
            return {'list': []}

        lines.sort(key=self._line_rank)
        used = {}
        names, urls = [], []
        for line in lines:
            name = line['name']
            used[name] = used.get(name, 0) + 1
            if used[name] > 1:
                name = '%s-%d' % (name, used[name])
            names.append(name)
            urls.append('#'.join('%s$%s' % (ep['name'].replace('$', ' ').replace('#', ' '), ep['id'])
                                 for ep in line['eps']))

        vod_item = {
            'vod_id': vid,
            'vod_name': text(vod.get('vod_name')),
            'vod_pic': text(vod.get('vod_pic')) or text(vod.get('vod_pic_thumb')),
            'type_name': text(vod.get('type_name')) or text(vod.get('vod_class')),
            'vod_year': text(vod.get('vod_year')),
            'vod_area': text(vod.get('vod_area')),
            'vod_lang': text(vod.get('vod_lang')),
            'vod_remarks': text(vod.get('vod_remarks')),
            'vod_actor': text(vod.get('vod_actor')),
            'vod_director': text(vod.get('vod_director')),
            'vod_content': clean_html(vod.get('vod_content') or vod.get('vod_blurb') or ''),
            'vod_play_from': '$$$'.join(names),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod_item]}

    # ------------------------------------------------------------ 播放
    @staticmethod
    def _ep_number(name):
        m = re.search(r'(\d+)', text(name))
        return int(m.group(1)) if m else None

    @staticmethod
    def _is_direct(url, parse_api=''):
        return bool(text(url).startswith('http') and VIDEO_RE.search(text(url)) and not text(parse_api))

    def _remember_parse_base(self, data):
        """从详情里学一个公共解析口，账号额度用完时兜底用。"""
        for row in as_list((data or {}).get('vod_play_list')):
            for ep in as_list((row or {}).get('urls')):
                cpu = text((ep or {}).get('client_parse_url'))
                if not cpu.startswith('http'):
                    continue
                head, _, tail = cpu.partition('=')
                if tail:
                    _STATE['public_parse'] = head + '='
                    return

    def _play_key(self, from_code, url):
        return '%s|%s' % (text(from_code), text(url))

    @staticmethod
    def _play_result(url, headers):
        hdrs = dict(headers or {})
        hdrs.setdefault('User-Agent', DEFAULT_UA)
        return {'parse': 0, 'playUrl': '', 'url': url, 'header': hdrs}

    def _mark_provider(self, from_code, msg='', kbps=0):
        from_code = text(from_code)
        if not from_code:
            return
        now = time.time()
        st = _PROVIDER.setdefault(from_code, {})
        if kbps:
            st['speed'] = float(kbps)
            st['dead_until'] = 0.0
            st['ts'] = now
            _PARSE_GATE['fails'] = 0
            return
        if msg == 'ad':
            # 站点对这条线路回了广告/占位列表：短期排到后面去
            st['ad'] = int(st.get('ad', 0) or 0) + 1
            st['dead_until'] = now + AD_LINE_TTL
            st['ts'] = now
            return
        st['ts'] = now
        low = text(msg).lower()
        if '无权' in low or '登录' in low or '欠费' in low or '额度' in low or '鉴权' in low:
            # 站点对单条线路的解析额度用完了：只停这条，其它线路照试
            st['dead_until'] = now + QUOTA_TTL
            _PARSE_GATE['fails'] = int(_PARSE_GATE.get('fails', 0) or 0) + 1
            if _PARSE_GATE['fails'] >= 4:
                _PARSE_GATE['blocked_until'] = now + PARSE_BLOCK_TTL
                _PARSE_GATE['fails'] = 0
            return
        if text(msg).startswith('cdn:'):
            st['dead_until'] = now + CDN_DEAD_TTL
        else:
            st['dead_until'] = now + LINE_DEAD_TTL

    def _public_parse(self, url, headers, deadline):
        """站点自己的公共解析口：不花账号额度，网页线路用得上。"""
        base = text(_STATE.get('public_parse'))
        if not base or not text(url).startswith('http'):
            return '', ''
        got, msg = self._get_json_url(base + _quote(url), headers, deadline)
        return (got, 'public') if got else ('', msg)

    def _resolve_candidate(self, cand, deadline):
        """把一条线路解析成可播地址；返回 (url, msg)。"""
        url = text(cand.get('url'))
        parse_api = text(cand.get('parse'))
        headers = cand.get('headers') if isinstance(cand.get('headers'), dict) else {}
        if self._is_direct(url, parse_api):
            return url, 'direct'

        client_parse = text(cand.get('client'))
        if client_parse.startswith('http'):
            got, msg = self._get_json_url(client_parse, headers, deadline)
            if got:
                return got, 'client'
            if msg:
                return '', msg

        if url.startswith('http') and not parse_api:
            got, kind = self._public_parse(url, headers, deadline)
            if got:
                return got, kind
            return '', 'page-no-parse'

        if not parse_api:
            return '', 'parse-blocked'

        left = max(1.0, min(5.0, deadline - time.time()))
        token = text(cand.get('token')) or self._ensure_token()
        form = {'parse_api': parse_api, 'url': self._encrypt(url), 'token': token}
        data = self._api('vodParse', form=form, retry=1, budget=left)
        inner = data.get('json') if isinstance(data, dict) else None
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except Exception:
                inner = None
        if not isinstance(inner, dict):
            inner = data if isinstance(data, dict) else {}
        play = text(inner.get('url'))
        msg = text(inner.get('msg') or inner.get('message') or (data.get('msg') if isinstance(data, dict) else ''))
        if play.startswith('http'):
            return play, 'app'
        # 站点解析额度用完/线路失效时，网页线路改走公共解析再试一次
        if url.startswith('http') and not VIDEO_RE.search(url):
            got, kind = self._public_parse(url, headers, min(deadline, time.time() + 2.5))
            if got:
                return got, kind
        if play and not play.startswith('http'):
            return '', '解析失败:%s' % msg if msg else '解析失败'
        return '', (msg or '解析失败')

    def _get_json_url(self, url, headers, deadline):
        left = deadline - time.time()
        timeout = (PROBE_CONNECT, max(1.2, min(3.0, left)))
        buf, code, _ = self._get(url, headers, timeout=timeout, max_bytes=65536)
        if not buf:
            return '', 'no-response'
        txt = buf.decode('utf-8', 'ignore')
        try:
            obj = json.loads(txt)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            got = text(obj.get('url') or obj.get('playUrl'))
            if got.startswith('http'):
                return got, ''
            return '', text(obj.get('msg') or obj.get('message') or '解析失败')
        m = re.search(r'https?://[^\s"\'<>]+', txt)
        if m:
            return m.group(0).replace('\\/', '/'), ''
        return '', '解析失败'

    def _is_ad_playlist(self, url, headers, deadline=None):
        """读完整 m3u8，判断是不是站点回的广告/占位列表。
        返回 (is_ad, 总时长秒, 分片数)。"""
        left = 1.5 if deadline is None else max(0.8, min(1.5, deadline - time.time()))
        buf, code, _ = self._get(url, headers, timeout=(PROBE_CONNECT, left), max_bytes=98304, full=True)
        if code in (0, None) or not buf:
            return False, 0.0, 0
        txt = buf.decode('utf-8', 'ignore')
        if '#EXT-X-STREAM-INF' in txt:
            # 主播放列表（多码率），不是分片表，判不出来也不当广告
            return False, 0.0, 0
        durs = [float(x) for x in re.findall(r'#EXTINF:\s*([\d.]+)', txt)]
        total = sum(durs)
        segs = len(durs)
        if not segs:
            return False, 0.0, 0
        low = txt.lower()
        for hint in AD_HOST_HINTS:
            if hint in low and total <= 240:
                return True, total, segs
        if total <= AD_MAX_DURATION and segs <= AD_MAX_SEGS:
            return True, total, segs
        return False, total, segs

    def _probe_media(self, url, headers, quick=False):
        """探第一条切片：返回 (ok|ad|dead|unknown, KB/s)。"""
        if not text(url).startswith('http'):
            return 'dead', 0
        hdrs = dict(headers or {})
        read = 1.2 if quick else PROBE_READ
        buf, code, cost = self._get(url, hdrs, timeout=(PROBE_CONNECT, read), max_bytes=PROBE_BYTES)
        if code in (0, None):
            if quick:
                # 这条线路刚播成功过，只是首包慢：当作可播，别再拖时间换线
                return 'ok', 0
            return 'unknown', 0
        if code >= 400:
            return 'dead', 0
        if not buf:
            return 'unknown', 0
        head = buf[:1024].lstrip().lower()
        if b'#extm3u' in head:
            kbps = round(len(buf) / 1024.0 / max(cost, 0.05), 1)
            if not quick:
                is_ad, _dur, _segs = self._is_ad_playlist(url, hdrs)
                if is_ad:
                    return 'ad', kbps
            return 'ok', kbps
        if head[:5] == b'<!doc' or head[:5] == b'<html' or head[:1] == b'<':
            return 'dead', 0
        kbps = round(len(buf) / 1024.0 / max(cost, 0.05), 1)
        low_url = text(url).lower().split('?')[0]
        if low_url.endswith(('.mp4', '.flv', '.mkv', '.mov')):
            return 'ok', kbps
        if buf[:1] == b'\x47' or buf[4:8] == b'ftyp':
            # TS 分片 / MP4 头：真视频
            return 'ok', kbps
        if low_url.endswith(('.m3u', '.m3u8')):
            # 后缀写着播放列表，内容却不是：假的，别交给播放器
            return 'dead', 0
        if len(buf) >= 300:
            # 拿到一堆内容但不是媒体：伪地址
            return 'dead', 0
        return 'unknown', 0

    def _candidates(self, payload, flag):
        """点的那条线路排第一，其后是同集的其它线路。"""
        url = text(payload.get('u'))
        parse_api = text(payload.get('p'))
        headers = payload.get('h') if isinstance(payload.get('h'), dict) else {}
        headers = {text(k): text(v) for k, v in headers.items() if text(v)}
        from_code = text(payload.get('f'))
        client_parse0 = text(payload.get('c'))
        if self._is_direct(url, parse_api):
            kind0 = 0
        elif client_parse0 or (url.startswith('http') and not parse_api):
            kind0 = 2
        else:
            kind0 = 1
        first = {
            'from': from_code,
            'name': text(flag),
            'url': url,
            'parse': parse_api,
            'token': text(payload.get('t')),
            'client': client_parse0,
            'headers': headers,
            'kind': kind0,
            'free': bool(client_parse0) or not parse_api or self._is_direct(url, parse_api),
        }
        out = [first]

        vid = text(payload.get('v'))
        idx = payload.get('i')
        if not vid:
            return out
        hit = _cache.get('detail:%s' % vid)
        if not hit or time.time() - hit[0] >= hit[1]:
            # 详情缓存没了（比如从搜索页隔一会儿才点播放）：补拉一次，才有换线的资本
            try:
                data = self._api('vodDetail', {}, query={'vod_id': vid}, retry=1, budget=3)
            except Exception:
                data = {}
            if isinstance(data, dict) and data.get('vod_play_list'):
                _cache['detail:%s' % vid] = (time.time(), DETAIL_TTL, data)
                hit = _cache['detail:%s' % vid]
        if not hit or time.time() - hit[0] >= hit[1]:
            return out
        data = hit[2]
        others = []
        for row in as_list((data or {}).get('vod_play_list')):
            if not isinstance(row, dict):
                continue
            info = row.get('player_info') if isinstance(row.get('player_info'), dict) else {}
            show = text(info.get('show')) or '线路'
            if show == text(flag):
                continue
            hdrs = info.get('headers') if isinstance(info.get('headers'), dict) else {}
            hdrs = {text(k): text(v) for k, v in hdrs.items() if text(v)}
            eps = as_list(row.get('urls'))
            target = None
            if isinstance(idx, int) and 0 <= idx < len(eps):
                target = eps[idx]
            if target is None:
                num = self._ep_number(flag)
                for ep in eps:
                    if num is not None and self._ep_number((ep or {}).get('name')) == num:
                        target = ep
                        break
            if not isinstance(target, dict):
                continue
            eu = text(target.get('url'))
            if not eu:
                continue
            pa = text(info.get('parse'))
            cp = text(target.get('client_parse_url'))
            if self._is_direct(eu, pa):
                kd = 0
            elif cp or (eu.startswith('http') and not pa):
                kd = 2
            else:
                kd = 1
            others.append({
                'from': text(target.get('from')) or show,
                'name': show,
                'url': eu,
                'parse': pa,
                'token': text(target.get('token')),
                'client': cp,
                'headers': hdrs,
                'kind': kd,
                'free': bool(cp) or not pa or self._is_direct(eu, pa),
            })
        now = time.time()
        def rank(c):
            st = _PROVIDER.get(c['from']) or {}
            dead = 1 if st.get('dead_until', 0) > now else 0
            known = 0 if st.get('speed') else 1
            return (dead, known, 0 if c['free'] else 1, -st.get('speed', 0), self._line_weight(c['name']))
        others.sort(key=rank)
        out.extend(others)
        return out

    def playerContent(self, flag, id, vipFlags=None):
        try:
            return self._playerContent(flag, id)
        except Exception:
            return {'parse': 1, 'playUrl': '', 'url': '', 'header': {'User-Agent': self.ua}}

    def _playerContent(self, flag, id):
        raw_id = text(id)
        if raw_id.startswith('http') and VIDEO_RE.search(raw_id):
            return self._play_result(raw_id, {'User-Agent': self.ua})
        payload = self._decode_id(id)
        if not isinstance(payload, dict):
            payload = {}
        url = text(payload.get('u'))
        headers = payload.get('h') if isinstance(payload.get('h'), dict) else {}
        headers = {text(k): text(v) for k, v in headers.items() if text(v)}
        headers.setdefault('User-Agent', self.ua)

        key = self._play_key(payload.get('f'), url)
        hit = _PLAY_CACHE.get(key)
        if hit and time.time() - hit[1] < PLAY_TTL:
            return self._play_result(hit[0], headers)

        cands = self._candidates(payload, flag)
        if len(cands) > MAX_CANDIDATES:
            cands = cands[:MAX_CANDIDATES]

        deadline = time.time() + PLAY_BUDGET
        fallback = ('', {})
        ad_fallback = ('', {})
        ad_hits = 0
        probes = 0
        for i, cand in enumerate(cands):
            if deadline - time.time() < 1.0:
                break
            now = time.time()
            st = _PROVIDER.get(text(cand.get('from'))) or {}
            if i > 0 and st.get('dead_until', 0) > now:
                continue
            if i > 0 and not cand.get('free') and _PARSE_GATE['blocked_until'] > now:
                continue
            got, msg = self._resolve_candidate(cand, deadline)
            if not got:
                self._mark_provider(cand.get('from'), msg)
                continue
            trust = (_PROVIDER.get(text(cand.get('from'))) or {}).get('speed', 0) and i == 0
            state, kbps = self._probe_media(got, cand.get('headers'), quick=bool(trust))
            probes += 1
            if state == 'ok':
                low = text(cand.get('name')).lower()
                slow4k = ('4k' in low or '2160' in low) and kbps and kbps < 30
                if slow4k and len(cands) > 1:
                    # 4K 码率这么点带宽喂不住，留作备份，先换能流畅播的
                    if not fallback[0]:
                        fallback = (got, cand.get('headers') or headers)
                    continue
                _PLAY_CACHE[key] = (got, time.time())
                if kbps:
                    self._mark_provider(cand.get('from'), '', kbps)
                return self._play_result(got, cand.get('headers') or headers)
            if state == 'ad':
                # 站点回的是广告/占位片：这条不缓存，先换别的线路试
                self._mark_provider(cand.get('from'), 'ad')
                if not ad_fallback[0]:
                    ad_fallback = (got, cand.get('headers') or headers)
                ad_hits += 1
                if ad_hits >= 3:
                    # 连着几条都这样，多半是短剧片源本来就短，别把时间耗光
                    break
                continue
            if state == 'unknown':
                if not fallback[0]:
                    fallback = (got, cand.get('headers') or headers)
            else:
                self._mark_provider(cand.get('from'), 'cdn:dead')
            if probes >= MAX_PROBES:
                break

        if fallback[0]:
            return self._play_result(fallback[0], fallback[1])
        if ad_fallback[0]:
            # 全站都在回广告：至少给一个能开的，别黑屏
            return self._play_result(ad_fallback[0], ad_fallback[1])
        if url.startswith('http'):
            # 实在拿不到直链：把网页交给客户端自己的解析器，只给一次机会
            return {'parse': 1, 'playUrl': '', 'url': url, 'header': headers}
        return {'parse': 0, 'playUrl': '', 'url': '', 'header': headers}

    # ------------------------------------------------------------ 杂项
    def isVideoFormat(self, url):
        return bool(VIDEO_RE.search(text(url)))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        # 缓存留着：播放换线要用详情，线路健康度也要跨次复用
        return None
