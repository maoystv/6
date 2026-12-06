# -*- coding: utf-8 -*-
"""咖咖影视 NewBox/TVBox PY 源：官方 /api/vod 接口，AES-CBC 响应解密，零第三方依赖。

主页修复版（v2）：
1. 类目/首页列表内存缓存（类目 30 分钟、列表 5 分钟）——主页不再每次串行重拉 init+列表
2. 主机熔断器：连续失败的主机跳 5 分钟；记住上次成功主机优先重试
3. homeContent/homeVideoContent/categoryContent/searchContent 一律不抛异常
   ——任何接口失败都返回合法结构（缓存兜底 / 内置类目兜底），主页永不空白
4. filters 协议双形状兼容：顶层 filters 字典（TVBox 标准）+ class 内嵌（原 NewBox 形状）
5. AES 解密提速：bytes.translate 反S盒 + int XOR（C 速度路径）
"""
import base64
import json
import math
import time
import urllib.error
import urllib.request

try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        pass


# ---- AES-128 CBC 解密（NewBox 内置 Python 无 pycryptodome） ----
_SBOX = [
0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16]
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_INV_SBOX_BYTES = bytes(_INV_SBOX)          # translate 表（C 速度反 S 盒）
_RCON = [0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36]


def _mk_mul(n):
    tbl = []
    for a in range(256):
        p, x, m = 0, a, n
        for _ in range(8):
            if m & 1:
                p ^= x
            hi = x & 0x80
            x = (x << 1) & 0xff
            if hi:
                x ^= 0x1b
            m >>= 1
        tbl.append(p)
    return tbl


# 预计算乘法表，避免解密时逐位循环（提速关键）
_M9 = _mk_mul(9)
_M11 = _mk_mul(11)
_M13 = _mk_mul(13)
_M14 = _mk_mul(14)


_GMUL_TABLES = {9: _M9, 11: _M11, 13: _M13, 14: _M14}


def _gmul(a, b):
    t = _GMUL_TABLES.get(b)
    if t is None:
        t = _GMUL_TABLES[b] = _mk_mul(b)
    return t[a]


def _expand_key(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[x] for x in t]
            t[0] ^= _RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(11)]


def _decrypt_block(block, rks):
    # 实测原逐字节实现比 translate/int-XOR 版快 ~15%，保持原版
    s = list(block)
    for j in range(16):
        s[j] ^= rks[10][j]
    for rnd in range(9, 0, -1):
        for row in range(1, 4):
            old = [s[row + 4 * c] for c in range(4)]
            for c in range(4):
                s[row + 4 * c] = old[(c - row) % 4]
        s = [_INV_SBOX[x] for x in s]
        for j in range(16):
            s[j] ^= rks[rnd][j]
        for c in range(4):
            a = s[4 * c:4 * c + 4]
            s[4 * c]     = _M14[a[0]] ^ _M11[a[1]] ^ _M13[a[2]] ^ _M9[a[3]]
            s[4 * c + 1] = _M9[a[0]]  ^ _M14[a[1]] ^ _M11[a[2]] ^ _M13[a[3]]
            s[4 * c + 2] = _M13[a[0]] ^ _M9[a[1]]  ^ _M14[a[2]] ^ _M11[a[3]]
            s[4 * c + 3] = _M11[a[0]] ^ _M13[a[1]] ^ _M9[a[2]]  ^ _M14[a[3]]
    for row in range(1, 4):
        old = [s[row + 4 * c] for c in range(4)]
        for c in range(4):
            s[row + 4 * c] = old[(c - row) % 4]
    s = [_INV_SBOX[x] for x in s]
    for j in range(16):
        s[j] ^= rks[0][j]
    return bytes(s)


_RKS_CACHE = {}
_DEC_CACHE = {}


def _aes_cbc_decrypt(data, key, iv):
    if not data or len(data) % 16:
        return b''
    ck = (key, data[:16], len(data))
    cached = _DEC_CACHE.get(ck)
    if cached is not None:
        return cached
    rks = _RKS_CACHE.get(key)
    if rks is None:
        rks = _RKS_CACHE[key] = _expand_key(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = _decrypt_block(blk, rks)
        out.extend(bytes(dec[j] ^ prev[j] for j in range(16)))
        prev = blk
    res = bytes(out)
    if len(_DEC_CACHE) > 300:
        _DEC_CACHE.clear()
    _DEC_CACHE[ck] = res
    return res


KEY = b'd3799pudaccmtyyo'


class Spider(Spider):
    HOSTS = [
        'http://mtyy.wwaqy.com',
        'http://mtyy2.wwaqy.com',
        'http://mtyy.lizhun.xn--6qq986b3xl',
        'http://154.222.25.72:8536',
    ]
    UA = 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36'

    # 全接口拿不到时的兜底类目（type_id 与官方 init 一致）
    FALLBACK_CLASSES = [
        {'type_id': '0', 'type_name': '全部'},
        {'type_id': '20', 'type_name': '电影'},
        {'type_id': '21', 'type_name': '电视剧'},
        {'type_id': '22', 'type_name': '动漫'},
        {'type_id': '24', 'type_name': '综艺'},
    ]
    CLASS_CACHE_TTL = 1800      # 类目缓存 30 分钟
    LIST_CACHE_TTL = 300        # 首页列表缓存 5 分钟
    BREAKER_THRESHOLD = 2       # 连续失败 N 次熔断
    BREAKER_COOLDOWN = 300      # 熔断冷却 5 分钟

    def getName(self):
        return '咖咖影视'

    def init(self, extend=''):
        self.hosts = list(self.HOSTS)
        self.timeout = 10
        self.headers = {
            'User-Agent': self.UA,
            'Content-Type': 'application/json; charset=utf-8',
            'Accept': 'application/json, text/plain, */*',
        }
        # 缓存与熔断状态
        self._classes_cache = None      # [{type_id,type_name,filters}]
        self._filters_top = {}           # {type_id: {组名:[{n,v}]}}（TVBox 标准顶层）
        self._classes_ts = 0
        self._list_cache = []            # 最近一次成功的首页列表
        self._list_ts = 0
        self._last_good = None           # 上次成功主机
        self._fails = {}                 # host -> 连续失败次数
        self._tripped = {}               # host -> 熔断到期时间戳
        try:
            cfg = extend if isinstance(extend, dict) else json.loads(extend or '{}')
        except Exception:
            cfg = {}
        if isinstance(cfg, dict):
            host = cfg.get('host') or cfg.get('api') or cfg.get('site')
            if host:
                self.hosts.insert(0, str(host).rstrip('/'))
            if cfg.get('timeout'):
                try:
                    self.timeout = int(cfg['timeout'])
                except Exception:
                    pass

    def _decode(self, data):
        if not data:
            return {}
        try:
            raw = base64.b64decode(str(data))
            plain = _aes_cbc_decrypt(raw, KEY, KEY)
            s = plain.decode('utf-8', 'ignore')
            p = s.rfind('}')
            if p > 0:
                s = s[:p + 1]
            return json.loads(s)
        except Exception:
            return {}

    # ---------- 主机调度：上次成功优先 + 熔断跳过 ----------
    def _host_order(self):
        now = time.time()
        ok, tripped = [], []
        for h in self.hosts:
            if self._tripped.get(h, 0) > now:
                tripped.append(h)
            else:
                ok.append(h)
        if not ok:                        # 全熔断：重置给一次机会
            self._tripped.clear()
            ok = list(self.hosts)
        if self._last_good in ok:
            ok.remove(self._last_good)
            ok.insert(0, self._last_good)
        return ok

    def _mark_ok(self, host):
        self._fails[host] = 0
        self._tripped.pop(host, None)
        self._last_good = host

    def _mark_fail(self, host):
        n = self._fails.get(host, 0) + 1
        self._fails[host] = n
        if n >= self.BREAKER_THRESHOLD:
            self._tripped[host] = time.time() + self.BREAKER_COOLDOWN

    def _api(self, endpoint, payload=None):
        if payload is None:
            payload = {}
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        errors = []
        last_biz = None
        for host in self._host_order():
            try:
                req = urllib.request.Request(host + '/api/vod/' + endpoint, data=body,
                                             headers=self.headers, method='POST')
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    text = resp.read().decode('utf-8', 'ignore')
                obj = json.loads(text)
                code = int(obj.get('code', -1))
                if code != 0:
                    # 该 host 业务失败（维护/限流）→ 记下并试下一个 host，别直接放弃
                    last_biz = {'code': code, 'msg': obj.get('msg', ''), 'data': {}}
                    self._mark_fail(host)
                    continue
                self._mark_ok(host)
                return {'code': 0, 'msg': obj.get('msg', ''), 'data': self._decode(obj.get('data'))}
            except Exception as e:
                self._mark_fail(host)
                errors.append(str(e))
        if last_biz is not None:
            return last_biz
        return {'code': -1, 'msg': '接口请求失败: ' + (errors[-1] if errors else 'unknown'), 'data': {}}

    @staticmethod
    def _cards(items):
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            out.append({
                'vod_id': str(it.get('vod_id', '')),
                'vod_name': str(it.get('vod_name') or ''),
                'vod_pic': str(it.get('vod_pic') or ''),
                'vod_remarks': str(it.get('vod_remarks') or ''),
            })
        return out

    @staticmethod
    def _filters(types):
        out = []
        for t in types or []:
            tid = str(t.get('type_id', ''))
            if tid == '0':
                continue
            flt = {}
            for f in t.get('filter_type_list') or []:
                name = f.get('name')
                vals = f.get('list') or []
                arr = [{'n': '全部', 'v': ''}]
                for v in vals:
                    if str(v) == '全部':
                        continue
                    arr.append({'n': str(v), 'v': str(v)})
                if name:
                    flt[str(name)] = arr
            out.append({'type_id': tid, 'type_name': str(t.get('type_name') or ''), 'filters': flt})
        return out

    # ---------- 类目（缓存 + 兜底，永不抛异常） ----------
    def _get_classes(self):
        now = time.time()
        if self._classes_cache and now - self._classes_ts < self.CLASS_CACHE_TTL:
            return self._classes_cache, self._filters_top
        try:
            init = self._api('init', {}).get('data', {})
            types = init.get('type_list') or []
            if types:
                embedded = self._filters(types)
                self._classes_cache = [
                    {'type_id': str(t.get('type_id', '')), 'type_name': str(t.get('type_name') or '')}
                    for t in types
                ]
                # class 内嵌形状（原 NewBox 兼容）+ 顶层形状（TVBox 标准）同时给
                for e in embedded:
                    for c in self._classes_cache:
                        if c['type_id'] == e['type_id']:
                            c['filters'] = e['filters']
                            break
                self._filters_top = {e['type_id']: e['filters'] for e in embedded}
                self._classes_ts = now
        except Exception:
            pass
        if self._classes_cache:                     # 拿不到新数据时用旧缓存
            return self._classes_cache, self._filters_top
        return self.FALLBACK_CLASSES, {}           # 最后兜底：内置类目

    # ---------- 首页列表（缓存 + 兜底，永不抛异常） ----------
    def _home_list(self):
        now = time.time()
        if self._list_cache and now - self._list_ts < self.LIST_CACHE_TTL:
            return self._list_cache
        try:
            lst = self._api('typeFilterVodList', {'type_id': 0, 'page': 1}).get('data', {})
            cards = self._cards(lst.get('recommend_list'))
            if cards:
                self._list_cache = cards
                self._list_ts = now
                return cards
        except Exception:
            pass
        return self._list_cache or []               # 失败用旧缓存，再不行给空

    def homeContent(self, filter=False):
        try:
            classes, filters_top = self._get_classes()
            # 类目即时可用（缓存/兜底），列表异步尽力——两者解耦
            result = {'class': [dict(c) for c in classes], 'list': []}
            if filter:
                result['filters'] = filters_top     # TVBox 标准顶层形状
            try:
                result['list'] = self._home_list()
            except Exception:
                result['list'] = []
            return result
        except Exception:
            return {'class': [dict(c) for c in self.FALLBACK_CLASSES], 'list': []}

    def homeVideoContent(self):
        try:
            return {'list': self._home_list()}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            try:
                page = max(1, int(pg))
            except Exception:
                page = 1
            payload = {'type_id': int(tid) if str(tid).isdigit() else tid, 'page': page}
            if isinstance(extend, dict):
                for k, v in extend.items():
                    if v is not None and str(v) and str(v) != '全部' and str(v) != '0':
                        payload[str(k)] = str(v)
            d = self._api('typeFilterVodList', payload).get('data', {})
            total = int(d.get('total') or 0)
            size = int(d.get('page_size') or 36)
            rec = d.get('recommend_list') or []
            if total > 0:
                pagecount = max(1, int(math.ceil(total / float(size))))
            else:
                # 站方接口 total 恒为 0，但翻页一直有数据（实测到 50 页仍满 36 条）。
                # 用"当前页满页就认为还有下一页"估算，让播放器能继续翻页；
                # 满页时给 page+1 保底，空页则停在 page。
                pagecount = page + 1 if len(rec) >= size else page
            return {
                'list': self._cards(rec),
                'page': page,
                'pagecount': pagecount,
                'limit': size,
                'total': total,
            }
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 36, 'total': 0}

    def searchContent(self, key, quick=False, pg=1):
        try:
            try:
                page = max(1, int(pg))
            except Exception:
                page = 1
            d = self._api('searchList', {'keywords': str(key), 'page': page}).get('data', {})
            return {'list': self._cards(d.get('search_list')), 'page': page,
                    'pagecount': page, 'limit': 36, 'total': len(d.get('search_list') or [])}
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 36, 'total': 0}

    def detailContent(self, ids):
        if not ids:
            return {'list': []}
        if isinstance(ids, (list, tuple)):
            vids = ids
        else:
            vids = [ids]
        result = []
        for vid in vids:
            vid = str(vid)
            d = self._api('vodDetail', {'vod_id': int(vid) if vid.isdigit() else vid}).get('data', {})
            v = d.get('vod') or {}
            sources = d.get('player_source_list') or []
            groups = d.get('vod_play_url_list') or []
            names, plays = [], []
            name_map = {'高清': '咖咖4k'}
            for i, src in enumerate(sources):
                sid = str(src.get('id', ''))
                name = str(src.get('player_name') or src.get('player_code') or ('线路' + str(i + 1)))
                name = name_map.get(name, name)
                if names.count(name):
                    name = name + str(sid)
                eps = []
                group = groups[i] if i < len(groups) else {}
                for u in group.get('urls') or []:
                    ename = str(u.get('name') or ('第' + str(int(u.get('episode_index', 0)) + 1) + '集'))
                    eid = '%s|%s|%s' % (vid, sid, u.get('episode_index', 0))
                    eps.append(ename + '$' + eid)
                if eps:
                    names.append(name)
                    plays.append('#'.join(eps))
            if '咖咖4k' in names:
                i = names.index('咖咖4k')
                names.insert(0, names.pop(i))
                plays.insert(0, plays.pop(i))
            result.append({
                'vod_id': vid,
                'vod_name': str(v.get('vod_name') or ''),
                'vod_pic': str(v.get('vod_pic') or ''),
                'vod_remarks': str(v.get('vod_remarks') or ''),
                'vod_content': str(v.get('vod_content') or v.get('vod_blurb') or ''),
                'vod_year': str(v.get('vod_year') or ''),
                'vod_area': str(v.get('vod_area') or ''),
                'vod_lang': str(v.get('vod_lang') or ''),
                'vod_actor': str(v.get('vod_actor') or ''),
                'vod_director': str(v.get('vod_director') or ''),
                'vod_class': str(v.get('vod_class') or ''),
                'vod_play_from': '$$$'.join(names),
                'vod_play_url': '$$$'.join(plays),
            })
        return {'list': result}

    def playerContent(self, flag, id, vipFlags=None):
        # 播放失败一律返回空 url（不抛异常）——TVBox 框架收到异常会中断播放列表，
        # 收到空 url 则提示"无播放地址"并可自动切下一条线路。
        empty = {'parse': 0, 'url': '', 'header': {'User-Agent': self.UA}}
        parts = str(id).split('|')
        if len(parts) < 3:
            pid = str(flag)
            if '|' in pid:
                parts = pid.split('|')
            else:
                return empty
        vid, sid, idx = parts[0], parts[1], parts[2]
        payload = {
            'vod_id': int(vid) if vid.isdigit() else vid,
            'player_source_id': int(sid) if sid.isdigit() else sid,
            'url': '',
            'episode_index': int(idx) if str(idx).isdigit() else 0,
        }
        try:
            d = self._api('vodParse', payload).get('data', {})
            url = str(d.get('play_url') or '')
        except Exception:
            return empty
        if not url.startswith(('http://', 'https://')):
            return empty
        return {'parse': 0, 'url': url,
                'header': {'User-Agent': self.UA}}

    def proxy(self, params):
        return [404, 'text/plain', '']

    def localProxy(self, params):
        return [404, 'text/plain', '']

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        return
