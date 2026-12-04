#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# 站点：酷影聚（聚合搜索站，站点自身提供 4 个资源源 + 2 条解析通道）
# 类型：标准 TVBox Python 插件（from base.spider import Spider）
# 接口：getName / init / homeContent / homeVideoContent / categoryContent /
#       detailContent / searchContent / playerContent / localProxy
# 依赖：requests（没装则自动退回 urllib），无 lxml / bs4
#
# vod_id 协议：
#   hd|<id>          高清解析源（外部 MacCMS JSON 接口）
#   bd|<id>          蓝光路线（站点 api/fuyingapi.php）
#   kj|<src>|<id>    站点聚合接口（搜索结果用的就是这套）
#
# 播放链路：
#   资源接口给的集地址有两种：直链（m3u8/mp4）和平台页（v.qq.com / v.youku.com …）。
#   平台页先用站点解析换成直链；直链先本机探活，能拉就直给播放器；
#   被 CDN 挡（403/418/空播放列表）时走站点中转（ac=sign → ac=proxy）救回来；
#   两条都不行才交给壳端自己解析（parse:1），不把死链塞给播放器。
#
# 用法：文件放 /sdcard/py/酷影聚.py，站点 api 填 file:///sdcard/py/酷影聚.py
#      ext 可选：{"host":"https://新域名","backup":["https://备用域名"],"proxy":"http://127.0.0.1:7890"}
#
import json
import re
import time
from urllib.parse import quote, urlparse

from base.spider import Spider

try:
    import requests
except Exception:
    requests = None

try:
    import threading
except Exception:
    threading = None

try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')

SITE = 'https://kyj1.cc'
DOMS = ['https://feikuju.com', SITE, 'https://kuyingju.cc', 'https://www.kyj1.cc']

HD_API = 'https://zy.jinchanjiexi.net/api.php/provide/vod/'   # 高清解析源
BD_PATH = '/api/fuyingapi.php'                               # 站内蓝光源 / 换链接口
KJ_PATH = '/api/kyj.php'                                     # 站点聚合接口（首页/搜索/详情/中转）
FY_PATH = '/api/fy.php'                                      # 站点签名接口

SEG = 1900          # 单条 vod_play_url 的壳端上限 2048B，蓝光详情实测 3786B，必须分段
TTL = 180           # 列表缓存 3 分钟
DET_TTL = 600       # 详情缓存 10 分钟
RES_TTL = 900       # 换链结果缓存 15 分钟（平台直链一般带 1~5 小时有效期）
DEAD_TTL = 120      # 判死的地址冷却 2 分钟，避免反复试
COOL = 30           # 域级失败冷却
GAP = 0.8           # 单域最小请求间隔，站点按频次限流
GAP_LAST = [0.0]

# 播放链路的时间预算（秒）：宁可早点交给壳端解析，也不让播放器干等
RES_TO = 8.0        # 单次换链请求超时（腾讯页实测要 7~8s 才换得出来）
PEEK_TO = 4.0       # 探活超时
PLAY_BUDGET = 12.0  # 整条播放链路预算


def _gap():
    d = GAP - (time.time() - GAP_LAST[0])
    if d > 0:
        time.sleep(d)
    GAP_LAST[0] = time.time()


def _decode(r):
    """正文解码：先认 zstd 魔数（CF 前置站偶发只给 zstd），否则按声明编码走。"""
    raw = getattr(r, 'content', b'') or b''
    if not raw:
        return ''
    if raw[:4] == b'\x28\xb5\x2f\xfd':
        try:
            import zstandard as _zstd
            return _zstd.ZstdDecompressor().decompress(raw).decode('utf-8', 'ignore')
        except Exception:
            return ''
    try:
        r.encoding = r.encoding or 'utf-8'
        return r.text
    except Exception:
        return raw.decode('utf-8', 'ignore')


def _g(d, k, dv=''):
    """字典取值兜底。"""
    return d[k] if isinstance(d, dict) and k in d and d[k] not in (None, '') else dv


def _dur(sec):
    """秒数转 12:34 / 1:02:03；非数字原样返回。"""
    s = str(sec or '').strip()
    if not s.isdigit():
        return s
    n = int(s)
    h, m, q = n // 3600, (n % 3600) // 60, n % 60
    return ('%d:%02d:%02d' % (h, m, q)) if h else ('%d:%02d' % (m, q))


def _clean(s):
    """资源接口的 content 带 HTML 片段，去掉标签再给壳端。"""
    return re.sub(r'<[^>]+>', '', str(s or '')).strip()


def _abs(u, host):
    u = str(u or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http'):
        return u
    return host.rstrip('/') + '/' + u.lstrip('/')


def _seg(froms, urls):
    """按 UTF-8 字节给播放串分段，超长线拆成 名称(1)/(2)，否则壳端会截断后半部剧集。"""
    out_f, out_u = [], []
    for f, u in zip(froms, urls):
        parts, cur, cur_b = [], [], 0
        for line in str(u).split('#'):
            b = len(line.encode('utf-8')) + 1
            if cur and cur_b + b > SEG:
                parts.append('#'.join(cur))
                cur, cur_b = [], 0
            cur.append(line)
            cur_b += b
        if cur:
            parts.append('#'.join(cur))
        if len(parts) <= 1:
            out_f.append(f)
            out_u.append(parts[0] if parts else '')
        else:
            for i, p in enumerate(parts, 1):
                out_f.append('%s(%d)' % (f, i))
                out_u.append(p)
    return out_f, out_u


class Spider(Spider):
    BAD = {}        # 冷却表：域 -> 到期时间
    LIST = {}       # 列表缓存
    DET = {}        # 详情缓存
    RES = {}        # 换链缓存
    DEAD = {}       # 死链缓存
    HOST = {'host': ''}

    # ------------------------------------------------------------ 基础
    def getName(self):
        return '酷影聚'

    def init(self, extend=''):
        # 不联网、不建线程：进站点先出界面
        self.conf = self._parse_ext(extend)
        self.host = str(self.conf.get('host') or type(self).HOST.get('host') or SITE).rstrip('/')
        self.proxies = None
        p = self.conf.get('proxy')
        if p:
            self.proxies = {'http': str(p), 'https': str(p)}
        self.headers = {'User-Agent': UA, 'Referer': self.host + '/'}
        if requests is not None:
            self.session = requests.Session()
            self.session.headers.update(self.headers)
        else:
            self.session = None
        type(self).HOST['host'] = self.host

    @staticmethod
    def _parse_ext(extend):
        if isinstance(extend, dict):
            return dict(extend)
        s = str(extend or '').strip()
        if s.startswith('{'):
            try:
                d = json.loads(s)
                return d if isinstance(d, dict) else {}
            except Exception:
                return {}
        if '://' in s:
            return {'host': s.rstrip('/')}
        return {}

    # ------------------------------------------------------------ 网络
    def _get(self, url, timeout=8, stream=False, headers=None):
        """返回 (status, headers, body_bytes)；stream=True 时 status/headers 有效、body 为前 32KB。"""
        hd = dict(self.headers)
        if headers:
            hd.update(headers)
        if self.session is not None:
            try:
                _gap()
                r = self.session.get(url, headers=hd, timeout=timeout, verify=False,
                                     stream=stream, proxies=self.proxies or None)
                if stream:
                    head = b''
                    try:
                        for chunk in r.iter_content(16384):
                            head += chunk
                            if len(head) >= 32768:
                                break
                    except Exception:
                        pass
                    finally:
                        r.close()
                    return r.status_code, r.headers, head
                return r.status_code, r.headers, _decode(r)
            except Exception:
                if not stream:
                    return 0, {}, b''
        # urllib 兜底
        try:
            import urllib.request
            import gzip
            req = urllib.request.Request(url, headers=hd)
            _gap()
            resp = urllib.request.urlopen(req, timeout=timeout)
            raw = resp.read(32768) if stream else resp.read()
            if resp.headers.get('Content-Encoding') == 'gzip':
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            return resp.getcode(), dict(resp.headers), raw
        except Exception:
            return 0, {}, b''

    def _json(self, url, timeout=8, headers=None):
        st, _, body = self._get(url, timeout=timeout, headers=headers)
        if st != 200 or not body:
            return {}
        txt = body if isinstance(body, str) else body.decode('utf-8', 'ignore')
        txt = txt.strip()
        if not txt:
            return {}
        try:
            d = json.loads(txt)
        except Exception:
            return {}
        return d if isinstance(d, dict) else {}

    # ------------------------------------------------------------ 域池与冷却
    def _hosts(self):
        hs = [self.host] + list(DOMS)
        for x in (self.conf.get('backup') or []):
            hs.append(str(x))
        out = []
        for h in hs:
            h = str(h or '').rstrip('/')
            if h and h not in out:
                out.append(h)
        return out[:6]

    def _switch(self, h):
        self.host = h.rstrip('/')
        type(self).HOST['host'] = self.host
        self.headers['Referer'] = self.host + '/'
        if self.session is not None:
            self.session.headers.update(self.headers)

    def _bad(self, key):
        return type(self).BAD.get(key, 0) > time.time()

    def _mark(self, key, sec=COOL):
        type(self).BAD[key] = time.time() + sec

    # ------------------------------------------------------------ 资源源
    def _item(self, v, tid):
        pic = _abs(_g(v, 'vod_pic'), self.host)
        return {
            'vod_id': '%s|%s' % (tid, _g(v, 'vod_id')),
            'vod_name': _g(v, 'vod_name'),
            'vod_pic': pic,
            'vod_remarks': _g(v, 'vod_remarks') or _dur(_g(v, 'vod_duration')),
            'vod_year': _g(v, 'vod_year'),
        }

    def _list(self, tid, pg, wd=''):
        if tid == 'hd':
            qs = '?ac=detail&pg=%d' % pg
        else:
            qs = '?ac=collect&pg=%d' % pg
        if wd:
            qs += '&wd=' + quote(str(wd))
        key = '%s|%s' % (tid, qs)
        if not wd and key in type(self).LIST:
            ts, val = type(self).LIST[key]
            if time.time() - ts < TTL:
                return val
        d = {}
        if tid == 'hd':
            d = self._json(HD_API + qs, timeout=8)
        else:
            # 站内接口偶发十几秒不返回：整体限时 8 秒，超了就换域并放弃这一页，不让整页卡住
            end = time.time() + 8.0
            for h in self._hosts()[:3]:
                left = end - time.time()
                if left < 2 or self._bad('h|' + urlparse(h).netloc):
                    continue
                d = self._json(h + BD_PATH + qs, timeout=min(8.0, left))
                if 'list' in d:
                    if h != self.host:
                        self._switch(h)
                    break
                self._mark('h|' + urlparse(h).netloc)
        items = d.get('list') or []
        pc = d.get('pagecount')
        pc = int(pc) if str(pc).isdigit() and int(pc) > 0 else (pg if items else 1)
        if not items:
            pc = 1
        total = int(d.get('total') or len(items) * pc)
        val = (items, pc, total)
        if items and not wd:
            type(self).LIST[key] = (time.time(), val)
        return val

    def _both(self, pg, wd=''):
        """两个源并发取数，串行实测翻页 7s，并发后≈最慢那个源。"""
        if threading is None:
            return self._list('hd', pg, wd), self._list('bd', pg, wd)
        out = {}

        def run(tid):
            try:
                out[tid] = self._list(tid, pg, wd)
            except Exception:
                out[tid] = ([], 1, 0)

        ths = [threading.Thread(target=run, args=(t,)) for t in ('hd', 'bd')]
        for t in ths:
            t.start()
        for t in ths:
            t.join(9)
        return out.get('hd', ([], 1, 0)), out.get('bd', ([], 1, 0))

    # ------------------------------------------------------------ 站点聚合接口
    def _kj(self, params, timeout=8, tries=2):
        """站点 api/kyj.php：ac=home / search / detail / proxy。"""
        for h in self._hosts()[:tries]:
            if self._bad('h|' + urlparse(h).netloc):
                continue
            q = []
            for k in params:
                q.append('%s=%s' % (k, quote(str(params[k]), safe='')))
            d = self._json(h + KJ_PATH + '?' + '&'.join(q), timeout=timeout)
            if d:
                if h != self.host:
                    self._switch(h)
                return d
        return {}

    def _kj_item(self, v):
        pic = _abs(_g(v, 'pic'), self.host)
        rem = _g(v, 'remarks') or ''
        if not rem and _g(v, 'score'):
            rem = '评分 %s' % _g(v, 'score')
        return {
            'vod_id': 'kj|%s|%s' % (_g(v, 'src'), _g(v, 'id')),
            'vod_name': _g(v, 'name'),
            'vod_pic': pic,
            'vod_remarks': rem,
            'vod_year': _g(v, 'year'),
        }

    def _kj_search(self, wd, pg=1):
        # 聚合搜索由站点并发查 4 个源，慢是常态；只等一个域，超时就交给资源源结果
        d = self._kj({'ac': 'search', 'wd': wd, 'pg': pg}, timeout=4.5, tries=1)
        out = []
        for v in (d.get('list') or []):
            if not isinstance(v, dict):
                continue
            if _g(v, 'src') in ('', 'douban'):
                continue
            out.append(self._kj_item(v))
        return out

    # ------------------------------------------------------------ 六接口
    def homeContent(self, filter):
        items, pc, total = self._list('hd', 1)
        if not items:
            items, pc, total = self._list('bd', 1)
            hd_items = [self._item(v, 'bd') for v in items]
        else:
            hd_items = [self._item(v, 'hd') for v in items]
        cls = [
            {'type_id': 'all', 'type_name': '全部'},
            {'type_id': 'hd', 'type_name': '高清解析'},
            {'type_id': 'bd', 'type_name': '蓝光路线'},
        ]
        return {'class': cls, 'list': hd_items, 'filters': {}}

    def homeVideoContent(self):
        items, pc, total = self._list('hd', 1)
        if not items:
            items, pc, total = self._list('bd', 1)
            return {'list': [self._item(v, 'bd') for v in items]}
        return {'list': [self._item(v, 'hd') for v in items]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        tid = str(tid or 'all')
        if tid in ('hd', 'bd'):
            items, pc, total = self._list(tid, pg)
            return {'page': pg, 'pagecount': pc, 'limit': len(items) or 30,
                    'total': total, 'list': [self._item(v, tid) for v in items]}
        (a, pc1, t1), (b, pc2, t2) = self._both(pg)
        if not a and not b:
            return {'page': pg, 'pagecount': 1, 'limit': 30, 'total': 0, 'list': []}
        return {'page': pg, 'pagecount': max(pc1, pc2), 'limit': len(a) + len(b),
                'total': t1 + t2,
                'list': [self._item(v, 'hd') for v in a] + [self._item(v, 'bd') for v in b]}

    def searchContent(self, key, quick, pg='1'):
        pg = int(pg) if str(pg).isdigit() else 1
        wd = str(key or '').strip()
        if not wd:
            return {'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0, 'list': []}
        box = {'hd': [], 'bd': [], 'kj': []}
        deadline = time.time() + 5.0

        def grab(name, fn):
            try:
                box[name] = fn()
            except Exception:
                box[name] = []

        tasks = [
            ('hd', lambda: self._list('hd', pg, wd)[0]),
            ('bd', lambda: self._list('bd', pg, wd)[0]),
            ('kj', lambda: self._kj_search(wd, pg)),
        ]
        if threading is None:
            for name, fn in tasks:
                grab(name, fn)
        else:
            ths = []
            for name, fn in tasks:
                th = threading.Thread(target=grab, args=(name, fn))
                th.start()
                ths.append(th)
            for th in ths:
                th.join(max(0.2, deadline - time.time()))
        out, seen = [], set()
        rows = [self._item(v, 'hd') for v in (box['hd'] or [])]
        rows += [self._item(v, 'bd') for v in (box['bd'] or [])]
        for it in (box['kj'] or []) + rows:
            if not it.get('vod_name') or not it.get('vod_id'):
                continue
            k = (str(it['vod_name']).replace(' ', '').lower(), str(it.get('vod_year') or ''))
            if k in seen:
                continue
            seen.add(k)
            out.append(it)
        if not out:
            return {'page': pg, 'pagecount': 1, 'limit': 0, 'total': 0, 'list': []}
        return {'page': pg, 'pagecount': 20, 'limit': len(out), 'total': len(out), 'list': out}

    def detailContent(self, ids):
        key = str(ids[0] if isinstance(ids, list) and ids else ids or '').strip()
        if not key:
            return {'list': []}
        item = None
        if key.startswith('kj|'):
            parts = key.split('|')
            if len(parts) >= 3:
                item = self._detail_kj(parts[1], parts[2])
        elif key.startswith('hd|') or key.startswith('bd|'):
            tid, vid = key.split('|', 1)
            item = self._detail_res(tid, vid)
        return {'list': [item] if item else []}

    def _detail_res(self, tid, vid):
        ck = '%s|%s' % (tid, vid)
        c = type(self).DET.get(ck)
        if c and time.time() - c[0] < DET_TTL:
            return c[1]
        qs = '?ac=detail&ids=' + quote(str(vid))
        if tid == 'hd':
            d = self._json(HD_API + qs, timeout=10)
        else:
            d = {}
            end = time.time() + 9.0
            for h in self._hosts()[:2]:
                left = end - time.time()
                if left < 2:
                    break
                d = self._json(h + BD_PATH + qs, timeout=min(9.0, left))
                if d.get('list'):
                    break
        items = d.get('list') or []
        if not items:
            return None
        v = items[0]
        fraw = str(_g(v, 'vod_play_from'))
        uraw = str(_g(v, 'vod_play_url'))
        froms = [x for x in fraw.split('$$$') if x.strip()]
        urls = [x for x in uraw.split('$$$') if x.strip()]
        if not froms or not urls or len(froms) != len(urls):
            return None
        froms, urls = _seg(froms, urls)
        item = {
            'vod_id': '%s|%s' % (tid, _g(v, 'vod_id')),
            'vod_name': _g(v, 'vod_name'),
            'vod_pic': _abs(_g(v, 'vod_pic'), self.host),
            'vod_type': _g(v, 'type_name'),
            'vod_year': _g(v, 'vod_year'),
            'vod_area': _g(v, 'vod_area'),
            'vod_remarks': _g(v, 'vod_remarks'),
            'vod_actor': _g(v, 'vod_actor'),
            'vod_director': _g(v, 'vod_director'),
            'vod_content': _clean(_g(v, 'vod_content') or _g(v, 'vod_blurb')),
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        type(self).DET[ck] = (time.time(), item)
        return item

    def _detail_kj(self, src, vid):
        ck = 'kj|%s|%s' % (src, vid)
        c = type(self).DET.get(ck)
        if c and time.time() - c[0] < DET_TTL:
            return c[1]
        d = self._kj({'ac': 'detail', 'src': src, 'id': vid}, timeout=10)
        v = d.get('vod') or {}
        lines = d.get('lines') or []
        froms, urls = [], []
        for ln in lines:
            eps = ln.get('eps') or []
            if not eps:
                continue
            parts = []
            for ep in eps:
                name = str(_g(ep, 'name') or '').strip() or '正片'
                url = str(_g(ep, 'url') or '').strip()
                if url:
                    parts.append('%s$%s' % (name, url))
            if parts:
                froms.append(str(_g(ln, 'name') or '线路'))
                urls.append('#'.join(parts))
        if not froms:
            return None
        froms, urls = _seg(froms, urls)
        item = {
            'vod_id': 'kj|%s|%s' % (src, vid),
            'vod_name': _g(v, 'name'),
            'vod_pic': _abs(_g(v, 'pic'), self.host),
            'vod_type': _g(v, 'type'),
            'vod_year': _g(v, 'year'),
            'vod_area': _g(v, 'area'),
            'vod_remarks': _g(v, 'remarks'),
            'vod_actor': _g(v, 'actor'),
            'vod_director': _g(v, 'director'),
            'vod_content': _clean(_g(v, 'content') or _g(v, 'blurb')),
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        type(self).DET[ck] = (time.time(), item)
        return item

    # ------------------------------------------------------------ 播放
    def playerContent(self, flag, id, vipFlags):
        pid = str(id or '').strip()
        if '$' in pid:
            pid = pid.split('$')[-1]
        pid = pid.strip()
        hd = {'User-Agent': UA}
        if not pid:
            return {'parse': 1, 'url': '', 'header': json.dumps(hd)}
        if pid.startswith('http') and ('.m3u8' in pid or '.mp4' in pid or '.mpd' in pid):
            url = self._ensure(pid)
            if url:
                return {'parse': 0, 'url': url, 'header': json.dumps(hd)}
            return {'parse': 1, 'url': pid, 'header': json.dumps(hd)}
        url = self._ensure(pid)
        if url:
            return {'parse': 0, 'url': url, 'header': json.dumps(hd)}
        return {'parse': 1, 'url': pid, 'header': json.dumps(hd)}

    def _ensure(self, target):
        """集地址 → 能播的直链：直链探活 → 平台页换链（超清/高清两档）→ 站点中转。"""
        if target in type(self).RES:
            ts, u = type(self).RES[target]
            if time.time() - ts < RES_TTL:
                return u
        if type(self).DEAD.get(target, 0) > time.time():
            return ''
        deadline = time.time() + PLAY_BUDGET
        direct = ('.m3u8' in target) or ('.mp4' in target) or ('.mpd' in target)
        if direct:
            u = self._try([target], deadline)
            if u:
                type(self).RES[target] = (time.time(), u)
                return u
        else:
            # 站点两条解析档位：超清(fy=4k) 快、高清(fy=hd) 稳，前者失败再上后者
            for fy in ('4k', 'hd'):
                u = self._try(self._resolve(target, fy, deadline), deadline)
                if u:
                    type(self).RES[target] = (time.time(), u)
                    return u
                if time.time() > deadline - 3:
                    break
            u = self._try(self._resolve_raw(target, deadline), deadline)
            if u:
                type(self).RES[target] = (time.time(), u)
                return u
        type(self).DEAD[target] = time.time() + DEAD_TTL
        return ''

    def _try(self, cands, deadline):
        """对候选直链逐个探活，探不过就试站点中转。"""
        for u in cands:
            if time.time() > deadline:
                return ''
            ok, why = self._probe(u)
            if ok:
                return u
            if why == 'empty' and u.startswith('https://pl-ali.youku.com'):
                return ''
            # 这几个 CDN 走站点中转也没用（站点自己的播放器对 tc.qq.com 也直接判失败），省掉这一跳
            if any(k in u for k in ('tc.qq.com', 'wxs.qq.com', 'pl-ali.youku.com')):
                continue
            p = self._relay(u, deadline)
            if p:
                ok2, _ = self._probe(p)
                if ok2:
                    return p
        return ''

    def _resolve(self, page, fy='4k', deadline=None):
        """平台页 → 直链（超清/高清两档）。三个镜像同时问，谁先回用谁。"""
        q = quote(page, safe='')
        hosts = [h for h in self._hosts()[:3] if not self._bad('h|' + urlparse(h).netloc)]
        box = {}
        end = min(time.time() + RES_TO, deadline or time.time() + RES_TO)

        def go(h):
            if 'u' in box:
                return
            d = self._json(h + BD_PATH + '?fy=%s&url=%s' % (fy, q), timeout=RES_TO)
            u = str(d.get('url') or '')
            if str(d.get('code')) in ('200', '1') and u.startswith('http'):
                box['u'] = u

        if threading is None:
            for h in hosts:
                go(h)
        else:
            ths = [threading.Thread(target=go, args=(h,)) for h in hosts]
            for t in ths:
                t.start()
            for t in ths:
                t.join(max(0.2, end - time.time()))
        return [box['u']] if 'u' in box else []

    def _resolve_raw(self, page, deadline):
        """最后一条通道：?url=，慢（6~17s），只在前两档都空的时候用。"""
        q = quote(page, safe='')
        left = max(2.0, min(6.0, deadline - time.time()))
        for h in self._hosts()[:2]:
            if time.time() > deadline:
                break
            d = self._json(h + BD_PATH + '?url=' + q, timeout=left)
            u = str(d.get('url') or '')
            if str(d.get('code')) in ('200', '1') and u.startswith('http'):
                return [u]
        return []

    def _relay(self, url, deadline):
        """站点中转：ac=sign 拿签名地址，ac=proxy 回源，能救 403 / 418 / 空播放列表。"""
        box = {}
        hosts = self._hosts()[:2]

        def go(h):
            if 'p' in box:
                return
            d = self._json(h + FY_PATH + '?ac=sign&u=' + quote(url, safe=''), timeout=3.0)
            p = str(d.get('src') or '')
            if p.startswith('http'):
                box['p'] = p

        if threading is None:
            for h in hosts:
                go(h)
        else:
            ths = [threading.Thread(target=go, args=(h,)) for h in hosts]
            for t in ths:
                t.start()
            for t in ths:
                t.join(3.0)
        return box.get('p', '')

    def _probe(self, url):
        """探活：只读前 32KB，返回 (能不能播, 原因)。空播放列表单独标出来。"""
        if not url:
            return False, 'empty-url'
        if type(self).DEAD.get(url, 0) > time.time():
            return False, 'dead-cache'
        st, hd, head = self._get(url, timeout=PEEK_TO, stream=True, headers={'User-Agent': UA})
        if st != 200 or not head:
            return False, 'http-%s' % st
        ct = str(hd.get('Content-Type') or hd.get('content-type') or '').lower()
        if head[:7] == b'#EXTM3U':
            if b'#EXTINF' in head or b'#EXT-X-STREAM-INF' in head:
                return True, 'ok'
            return False, 'empty'
        if head[:5] == b'<?xml' and b'<MPD' in head[:4096]:
            return True, 'ok'
        low = head[:512].lower()
        if low.startswith(b'<html') or low.startswith(b'<!doctype'):
            return False, 'html'
        if ('video/' in ct) or ('octet-stream' in ct) or ('mp2t' in ct):
            return True, 'ok'
        return False, 'unknown'

    def _alive(self, url):
        return self._probe(url)[0]

    # ------------------------------------------------------------ 封面代理
    def _bytes(self, url, timeout=12):
        """取二进制内容。不带 Referer，图床会按防盗链回 403。"""
        hd = {'User-Agent': UA}
        try:
            if self.session is not None:
                _gap()
                r = self.session.get(url, headers=hd, timeout=timeout, verify=False,
                                     proxies=self.proxies or None)
                return r.status_code, r.headers.get('Content-Type', 'image/jpeg'), r.content
            import urllib.request
            req = urllib.request.Request(url, headers=hd)
            _gap()
            resp = urllib.request.urlopen(req, timeout=timeout)
            return resp.getcode(), resp.headers.get('Content-Type', 'image/jpeg'), resp.read()
        except Exception:
            return 0, 'text/plain', b''

    def localProxy(self, param):
        try:
            d = json.loads(param) if str(param).strip().startswith('{') else {'url': str(param)}
            u = str(d.get('url', '') or '')
            if not u.startswith('http'):
                return [404, 'text/plain', b'']
            st, ct, body = self._bytes(u)
            if st != 200 or not body:
                return [404, 'text/plain', b'']
            return [200, ct, body]
        except Exception:
            return [404, 'text/plain', b'']

    def isVideoFormat(self, url):
        u = str(url or '')
        return ('.m3u8' in u) or ('.mp4' in u) or ('.mpd' in u)

    def manualVideoCheck(self):
        return False
