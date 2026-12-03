# -*- coding: utf-8 -*-
# 看剧ai（kanju.ai）：由 fongmi / ok 壳 JS 爬虫移植的 TVBox / 影视仓 / OK影视 Python 插件。
# 用法：文件放到手机 /sdcard/py/看剧ai.py，站点配置 api 填 file:///sdcard/py/看剧ai.py
#
# 接口是 App 那一套 REST，请求头做 HMAC-SHA256 动态签名：
#   payload = METHOD \n path?query \n 毫秒时间戳 \n 32位随机nonce
#   x-ai-movie-signature = HMAC-SHA256(payload, SECRET) 的十六进制
# 关键细节：query 必须先 URL 编码、再用编码后的整串参与签名，顺序也要一致，
#          否则服务端回 401 Invalid request signature（原版 JS 的搜索就踩过这个坑）。
#
# 相对原 JS 的改动：
#   1. 搜索不再强依赖 /v1/threads 建会话，直接 q= 走目录搜索，少一次请求、也不会 401；
#      thread 流程留作兜底。
#   2. 原版 detail 只拿第一集的线路列表当所有集的线路，某集没有该线路时 play 直接抛错。
#      这里线路列表取并集，play 时按 flag 找，找不到就按偏好逐条试。
#   3. 播放先探活再交给播放器：master playlist 会跟一层子列表确认真有分段，
#      死链 / 404 / 网页冒充自动换下一条，不会让播放器转圈到超时。
#   4. resolve_ticket 线路走 POST /v1/playback/resolve-line 二次解析，拿到直链。
#   5. 全局时间预算，任何一步卡住都不会把客户端拖死。
#   6. 网络层 requests 优先、urllib 兜底，顶层不硬依赖任何第三方库。
#
# 可选 ext（不填就用内置默认值）：
#   {"host":"https://kanju.ai", "cookie":"xxxx", "webp":"jpg"}
#   host   站点换域名时改这里，不用改文件
#   cookie 需要登录态时才填（本插件不登录也能用）
#   webp   填 jpg 时把 webp 海报换成 jpg 参数，老客户端不支持 webp 时用
import hashlib
import hmac
import json
import random
import re
import time

# ---------------------------------------------------------------- 网络后端探测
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
        _URLOPEN = _urllib_request.urlopen
        _NET_BACKEND = 'urllib'
    except Exception:
        _urllib_request = None
        _URLOPEN = None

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
DEFAULT_HOST = 'https://kanju.ai'
SIGN_SECRET = '557d0e4ae929f438da6bd84412374e6086b8af09b3fed54bf22601d5bf8c54a0'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/153.0.0.0 Safari/537.36')
BUILD_VERSION = 'dianyingtiantang-v2026.09.15.3-774bcc0013f5-web'
PROTOCOL_VERSION = '2026-07-05.library-v2.playback-v1'

CONNECT_TIMEOUT = 3.5
READ_TIMEOUT = 6.0
RETRY = 1
TOTAL_BUDGET = 9.0

HOME_TTL = 300
CATEGORY_TTL = 120
SEARCH_TTL = 180
DETAIL_TTL = 300
EMPTY_TTL = 15

PROBE_CONNECT = 2.0
PROBE_READ = 2.0
PROBE_BYTES = 12288
PLAY_TTL = 150          # 播放地址缓存（部分线路带时效签名，不宜久存）
PLAY_BUDGET = 10.0      # 一次播放最多花多久
MAX_CANDIDATES = 8      # 最多试几条线路
MAX_SECTIONS = 2        # 首页最多合并几轮

CLASSES = [
    {'type_id': 'sort', 'type_name': '大家都在看(榜单)'},
    {'type_id': 'tv_animation', 'type_name': '动漫新番'},
    {'type_id': 'tv_domestic', 'type_name': '国产新剧'},
    {'type_id': 'movie_high_score', 'type_name': '高分电影'},
    {'type_id': 'movie_hot', 'type_name': '电影热播'},
    {'type_id': 'movie_upcoming', 'type_name': '即将上映(仅展示)'},
    {'type_id': 'movie_hidden_gems', 'type_name': '冷门好片'},
    {'type_id': 'tv_korean', 'type_name': '韩剧在追'},
    {'type_id': 'tv_japanese', 'type_name': '日剧上新'},
    {'type_id': 'tv_american', 'type_name': '美剧续看'},
    {'type_id': 'movie_nowplaying', 'type_name': '院线热映'},
    {'type_id': 'show', 'type_name': '综艺下饭'},
]

FILTERS = {
    'sort': [
        {'key': 'window', 'name': '榜单', 'value': [
            {'n': '日榜', 'v': 'day'}, {'n': '周榜', 'v': 'week'},
            {'n': '月榜', 'v': 'month'}, {'n': '总榜', 'v': 'total'}]},
        {'key': 'kind', 'name': '内容', 'value': [
            {'n': '全部', 'v': ''}, {'n': '电影', 'v': 'movie'},
            {'n': '剧集', 'v': 'series'}, {'n': '短剧', 'v': 'short_drama'},
            {'n': '动漫', 'v': 'anime'}, {'n': '综艺', 'v': 'variety'}]},
    ]
}

_cache = {}
_LINE_TTL = {}
_PLAY_CACHE = {}
_DEAD = {}          # 线路/域名短暂静默


# ---------------------------------------------------------------- 基础工具
def _quote(value):
    """URL 编码，不依赖 urllib，TVBox 环境里最稳。"""
    raw = value.encode('utf-8') if not isinstance(value, bytes) else value
    out = []
    for byte in raw:
        if byte < 128 and (chr(byte).isalnum() or chr(byte) in '-_.~'):
            out.append(chr(byte))
        else:
            out.append('%%%02X' % byte)
    return ''.join(out)


def _query(pairs):
    parts = []
    for key, value in (pairs or []):
        if value is None:
            continue
        parts.append('%s=%s' % (_quote(str(key)), _quote(str(value))))
    return '&'.join(parts)


def text(value):
    if value is None:
        return ''
    if isinstance(value, bytes):
        try:
            return value.decode('utf-8', 'ignore')
        except Exception:
            return ''
    return str(value).strip()


def as_list(value):
    return value if isinstance(value, list) else []


def as_dict(value):
    return value if isinstance(value, dict) else {}


def page_of(value):
    try:
        n = int(float(text(value)))
        return n if n > 0 else 1
    except Exception:
        return 1


def now():
    return time.time()


def cached(key, ttl, loader, empty=None):
    item = _cache.get(key)
    ts = now()
    if item and ts - item[1] < ttl:
        return item[0]
    try:
        value = loader()
    except Exception:
        value = None
    if value:
        _cache[key] = (value, ts)
        return value
    if item:
        return item[0]
    return empty if empty is not None else None


def clean_html(value):
    raw = text(value)
    if not raw:
        return ''
    raw = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', raw)
    raw = re.sub(r'(?s)<[^>]+>', '', raw)
    raw = raw.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<')
    raw = raw.replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
    return re.sub(r'\s+', ' ', raw).strip()


def norm_key(keyword):
    """搜索词清洗：全角转半角、去书名号、去常见后缀。"""
    raw = text(keyword)
    if not raw:
        return ''
    out = []
    for ch in raw:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            out.append(' ')
        else:
            out.append(ch)
    raw = ''.join(out).replace('《', '').replace('》', '').replace('"', '').replace("'", '')
    raw = re.sub(r'\s+', ' ', raw).strip()
    for tail in ('在线观看', '完整版', '免费观看', '高清版', 'HD中字', '国语版', '第一季', '第二季',
                 '第三季', '第四季', '4K', '蓝光'):
        if raw.endswith(tail) and len(raw) > len(tail) + 1:
            raw = raw[:-len(tail)].strip()
    return raw


def relevance(title, keyword):
    """标题与搜索词的相关度，用来把明显无关的结果排到后面。"""
    t = text(title).lower()
    k = text(keyword).lower()
    if not t or not k:
        return 0
    if t == k:
        return 100
    if t.startswith(k):
        return 80
    if k in t:
        return 60
    # 去掉季数、年份、标点再比一次
    t2 = re.sub(r'[^0-9a-z\u4e00-\u9fa5]+', '', t)
    k2 = re.sub(r'[^0-9a-z\u4e00-\u9fa5]+', '', k)
    if k2 and k2 in t2:
        return 50
    if t2 and t2 in k2:
        return 30
    if not k2:
        return 0
    # 双向覆盖：搜「庆余年2」时标题「庆余年」也算相关（标题字都在关键词里），
    # 但搜「不存在的片子xyz」命中「不存在的国度」这种只沾几个字的，直接判无关
    cover_k = sum(1 for ch in k2 if ch in t2) / float(len(k2))
    cover_t = sum(1 for ch in t2 if ch in k2) / float(len(t2))
    if max(cover_k, cover_t) >= 0.7:
        return 20
    return 0


def fix_pic(url, want_jpg=False):
    pic = text(url)
    if not pic:
        return ''
    if pic.startswith('//'):
        pic = 'https:' + pic
    if want_jpg and 'fmt=webp' in pic:
        pic = pic.replace('fmt=webp', 'fmt=jpeg')
    return pic


# ---------------------------------------------------------------- 主体
class Spider(_SpiderBase):
    def getName(self):
        return '看剧ai'

    def init(self, extend=''):
        self.host = DEFAULT_HOST
        self.cookie = ''
        self.want_jpg = False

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
            host = text(ext.get('host')).rstrip('/')
            if not host.startswith('http'):
                host = 'https://' + host
            self.host = host
        if ext.get('cookie'):
            self.cookie = text(ext.get('cookie'))
        if text(ext.get('webp')).lower() in ('jpg', 'jpeg'):
            self.want_jpg = True
        # 进站点不联网
        return None

    # ------------------------------------------------------------ 签名与请求
    def _nonce(self):
        chars = '0123456789abcdef'
        return ''.join(chars[int(random.random() * 16) % 16] for _ in range(32))

    def _headers(self, method, path_query, ts, nonce):
        payload = '%s\n%s\n%s\n%s' % (method, path_query, ts, nonce)
        try:
            sig = hmac.new(SIGN_SECRET.encode('utf-8'),
                           payload.encode('utf-8'),
                           hashlib.sha256).hexdigest()
        except Exception:
            sig = ''
        headers = {
            'accept': 'application/json',
            'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'user-agent': UA,
            'x-ai-movie-build-version': BUILD_VERSION,
            'x-ai-movie-client-name': 'dianyingtiantang-frontend',
            'x-ai-movie-client-version': '1.0.0',
            'x-ai-movie-protocol-version': PROTOCOL_VERSION,
            'x-ai-movie-timestamp': ts,
            'x-ai-movie-nonce': nonce,
            'x-ai-movie-signature': sig,
        }
        if self.cookie:
            headers['cookie'] = self.cookie
        return headers

    def _http(self, url, method='GET', body=None, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)):
        """只负责把请求发出去，返回 (status, text)；失败返回 (0, '')。"""
        method = method.upper()
        data = None
        if body is not None:
            try:
                data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            except Exception:
                data = b'{}'

        if _NET_BACKEND == 'requests':
            headers = {'content-type': 'application/json; charset=utf-8'} if data else {}
            try:
                resp = _SESSION.request(method, url, data=data, headers=headers,
                                        timeout=timeout, allow_redirects=True)
                content = resp.text if hasattr(resp, 'text') else ''
                return resp.status_code, content
            except Exception:
                return 0, ''
        if _NET_BACKEND == 'urllib':
            try:
                req = _urllib_request.Request(url, data=data, method=method)
                req.add_header('content-type', 'application/json; charset=utf-8')
                resp = _URLOPEN(req, timeout=timeout[1] if isinstance(timeout, tuple) else timeout)
                raw = resp.read()
                return getattr(resp, 'status', 200), raw.decode('utf-8', 'ignore')
            except Exception:
                return 0, ''
        return 0, ''

    def _api(self, path, query=None, method='GET', body=None, retry=RETRY):
        """带签名的业务请求。path 不带 host，query 传 (key, value) 列表保证顺序。"""
        url = self.host + path
        if query:
            qs = _query(query)
            if qs:
                url += ('&' if '?' in path else '?') + qs
        path_query = url[len(self.host):]
        method = method.upper()

        attempt = 0
        while True:
            ts = str(int(now() * 1000))
            nonce = self._nonce()
            headers = self._headers(method, path_query, ts, nonce)
            headers['content-type'] = 'application/json; charset=utf-8'
            data = None
            if body is not None:
                try:
                    data = json.dumps(body, ensure_ascii=False).encode('utf-8')
                except Exception:
                    data = b'{}'

            status, content = 0, ''
            if _NET_BACKEND == 'requests':
                try:
                    resp = _SESSION.request(method, url, data=data, headers=headers,
                                            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
                    status, content = resp.status_code, resp.text
                except Exception:
                    status, content = 0, ''
            elif _NET_BACKEND == 'urllib':
                try:
                    req = _urllib_request.Request(url, data=data, headers=headers, method=method)
                    resp = _URLOPEN(req, timeout=READ_TIMEOUT)
                    status = getattr(resp, 'status', 200)
                    content = resp.read().decode('utf-8', 'ignore')
                except Exception:
                    status, content = 0, ''

            if status in (200, 201, 202, 204):
                if not content:
                    return {}
                try:
                    return json.loads(content)
                except Exception:
                    return {}
            if status == 401 and attempt < 1:
                attempt += 1          # 签名/时间戳抖动，换一组再试一次
                continue
            if status == 0 and attempt < retry:
                attempt += 1
                time.sleep(0.15)
                continue
            return {}

    # ------------------------------------------------------------ 条目映射
    def _item(self, card):
        card = as_dict(card)
        av = as_dict(card.get('availability'))
        playable = av.get('playable')
        if playable is None:
            playable = True
        cid = text(card.get('id'))

        if not playable or not cid:
            # 仅展示的条目：id 加前缀，detail 里给占位信息，不会亮红灯
            label = text(av.get('label')) or '暂无资源'
            return {
                'vod_id': 'x|' + (cid or '') + '|' + text(card.get('title')),
                'vod_name': text(card.get('title')),
                'vod_pic': fix_pic(card.get('poster_url'), self.want_jpg),
                'vod_year': text(card.get('year')),
                'vod_remarks': label,
            }

        remarks = text(card.get('remarks')) or text(card.get('updated_at')) or text(card.get('language'))
        if remarks.endswith('T') or 'Z' in remarks and '-' in remarks:
            remarks = remarks[:10]
        return {
            'vod_id': cid,
            'vod_name': text(card.get('title')),
            'vod_pic': fix_pic(card.get('poster_url'), self.want_jpg),
            'vod_year': text(card.get('year')),
            'vod_remarks': remarks,
        }

    def _items(self, cards, keyword=''):
        out = []
        seen = {}
        for card in as_list(cards):
            item = self._item(card)
            name = item.get('vod_name')
            if not name:
                continue
            key = name + '|' + text(item.get('vod_year'))
            if key in seen:
                continue
            seen[key] = 1
            if keyword:
                item['_score'] = relevance(name, keyword)
            out.append(item)
        if keyword:
            matched = [x for x in out if x.get('_score')]
            matched.sort(key=lambda x: -x['_score'])
            if matched:
                out = matched
            else:
                # 一条都对不上就返回空，别把不相干的结果硬塞给用户
                out = []
            for x in out:
                x.pop('_score', None)
        return out

    # ------------------------------------------------------------ 分类 / 首页
    def homeContent(self, filter=False):
        return {'class': CLASSES, 'filters': FILTERS}

    def _home_cards(self):
        def load():
            videos = []
            cursor = ''
            rounds = 0
            while rounds < MAX_SECTIONS:
                if rounds == 0:
                    query = [('scope', 'public'), ('mode', 'preview'),
                             ('sections', '3'), ('cards', '10')]
                else:
                    if not cursor:
                        break
                    query = [('scope', 'public'), ('mode', 'page'), ('sections', '3'),
                             ('cards', '12'), ('cursor', cursor)]
                data = self._api('/v1/feed/home', query)
                sections = as_list(as_dict(data).get('sections'))
                if not sections:
                    break
                for sec in sections:
                    for card in as_list(as_dict(sec).get('cards')):
                        videos.append(self._item(card))
                cursor = text(as_dict(data).get('next_cursor'))
                rounds += 1
            return videos or None

        rows = cached('home:%s' % self.host, HOME_TTL, load) or []
        if not rows:
            # 兜底：首页接口异常时用分类首页顶上，别让用户看到空白
            rows = cached('home_fb:%s' % self.host, CATEGORY_TTL,
                          lambda: self._category_rows('tv_domestic', 1, {})) or []
        return rows

    def homeVideoContent(self):
        return {'list': self._home_cards()}

    def _category_rows(self, tid, pg, ext):
        ext = as_dict(ext)
        if tid == 'sort':
            window = text(ext.get('window')) or 'day'
            kind = text(ext.get('kind'))
            query = [('sort', 'trending'), ('window', window), ('page', pg),
                     ('limit', '20'), ('kind', kind)]
        else:
            query = [('hot_list_key', tid), ('page', pg), ('limit', '20')]
            if tid == 'movie_upcoming':
                query.append(('include_unavailable', 'true'))

        data = self._api('/v1/browse/catalog', query)
        cards = as_list(as_dict(data).get('cards'))
        rows = [self._item(card) for card in cards]
        return [r for r in rows if r.get('vod_name')]

    def categoryContent(self, tid, pg, filter, extend):
        tid = text(tid) or 'tv_domestic'
        pg = page_of(pg)
        ext = extend if isinstance(extend, dict) else {}
        if isinstance(extend, str):
            try:
                parsed = json.loads(extend) if extend.strip().startswith('{') else {}
                ext = parsed if isinstance(parsed, dict) else {}
            except Exception:
                ext = {}

        key = 'cat:%s:%s:%s:%s:%s' % (self.host, tid, pg, text(ext.get('window')), text(ext.get('kind')))
        rows = cached(key, CATEGORY_TTL, lambda: self._category_rows(tid, pg, ext))
        rows = rows or []
        # 不满一页基本就是最后一页了，别让用户一直往后翻空页
        pagecount = pg + 1 if len(rows) >= 10 else pg
        return {'list': rows, 'page': pg, 'pagecount': pagecount,
                'limit': 20, 'total': 9999 if rows else 0}

    # ------------------------------------------------------------ 搜索
    def _search_thread(self, keyword):
        """原版走的会话流程，作为兜底。"""
        body = {
            'title': keyword,
            'metadata': {
                'search_fields': 'title',
                'search_scope_label': '影片名',
                'search_mode': 'fast',
                'source': 'movie_composer_route',
                'submission_id': '64d8a1a6-598e-4ec1-90c0-faf61a68dde1',
            },
        }
        data = self._api('/v1/threads', method='POST', body=body)
        tid = text(as_dict(data).get('id'))
        if not tid:
            return []
        q = [('page', 1), ('limit', 20), ('query_mode', 'fast_v3'), ('thread_id', tid),
             ('search_fields', 'title'), ('q', keyword)]
        data = self._api('/v1/browse/catalog', q)
        return as_list(as_dict(data).get('cards'))

    def _search_rows(self, keyword):
        q = [('page', 1), ('limit', 20), ('query_mode', 'fast_v3'),
             ('search_fields', 'title'), ('q', keyword)]
        data = self._api('/v1/browse/catalog', q)
        cards = as_list(as_dict(data).get('cards'))
        if not cards:
            cards = self._search_thread(keyword)
        return cards

    def searchContent(self, key, quick=False, pg='1'):
        raw = text(key)
        keyword = norm_key(raw) or raw
        if not keyword:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20, 'total': 0}

        rows = cached('search:%s:%s' % (self.host, keyword), SEARCH_TTL,
                      lambda: self._items(self._search_rows(keyword), keyword))
        rows = rows or []

        # 完全搜不到时，用原始词（没清洗过）再打一次
        if not rows and keyword != raw:
            rows = self._items(self._search_rows(raw), raw)

        return {'list': rows, 'page': 1, 'pagecount': 1,
                'limit': 20, 'total': len(rows)}

    # ------------------------------------------------------------ 详情
    def _detail_data(self, vid):
        def load():
            detail = self._api('/v1/catalog/%s/detail' % vid)
            eps = self._api('/v1/catalog/%s/episodes' % vid,
                            [('limit', '9999'), ('offset', '0')])
            return {'detail': as_dict(detail), 'eps': as_list(as_dict(eps).get('episodes'))}

        return cached('detail:%s' % vid, DETAIL_TTL, load) or {}

    def _line_score(self, line):
        line = as_dict(line)
        label = text(line.get('display_label') or line.get('provider_name')).lower()
        if '4k' in label or '超清' in label:
            base = 5
        elif '官方' in label and '1080' in label:
            base = 4
        elif '1080' in label:
            base = 3
        elif '资源' in label:
            base = 2
        else:
            base = 1
        try:
            weight = float(line.get('preference_weight') or 0)
        except Exception:
            weight = 0.0
        return base * 10000 + weight

    def _lines_of(self, token):
        """取某集的可选线路，按站点偏好 + 名称权重排序。"""
        key = 'lines:%s' % token
        hit = _cache.get(key)
        if hit and now() - hit[1] < 90:
            return hit[0]

        data = self._api('/v1/playback/resolve/%s' % token)
        data = as_dict(data)
        if data.get('message'):
            return []
        lines = as_list(data.get('line_options'))
        lines = [line for line in lines if isinstance(line, dict) and text(line.get('url'))]
        lines.sort(key=lambda x: -self._line_score(x))
        if lines:
            _cache[key] = (lines, now())
        return lines

    def detailContent(self, ids):
        vid_list = ids if isinstance(ids, list) else [ids]
        vid = text(vid_list[0]) if vid_list else ''

        # 仅展示的条目
        if vid.startswith('x|'):
            parts = vid.split('|')
            name = parts[2] if len(parts) > 2 else '该片'
            return {'list': [{
                'vod_id': vid, 'vod_name': name, 'vod_remarks': '暂无资源',
                'vod_content': '这个条目站点只做展示，目前没有可播放的源。',
            }]}

        if not vid.startswith('av_'):
            return {'list': []}

        pack = self._detail_data(vid)
        info = as_dict(pack.get('detail'))
        eps = as_list(pack.get('eps'))
        if not info and not eps:
            return {'list': []}

        if not eps:
            return {'list': [{
                'vod_id': vid,
                'vod_name': text(info.get('title')),
                'vod_pic': fix_pic(info.get('poster_url'), self.want_jpg),
                'vod_remarks': '暂无剧集',
                'vod_content': clean_html(info.get('description')),
            }]}

        # 线路列表：抽前几集的并集，避免「某集没有这条线路」导致播放直接报错
        labels = []
        probe_eps = eps[:3]
        for ep in probe_eps:
            for line in self._lines_of(text(as_dict(ep).get('token'))):
                label = text(line.get('display_label')) or text(line.get('provider_name'))
                if label and label not in labels:
                    labels.append(label)
        labels = labels[:10]

        ep_names = []
        for idx, ep in enumerate(eps):
            ep = as_dict(ep)
            title = text(ep.get('title')) or ('第%d集' % (idx + 1))
            token = text(ep.get('token'))
            if token:
                ep_names.append('%s$%s' % (title, token))

        if not labels:
            labels = ['自动']

        play_url_single = '#'.join(ep_names)
        play_url = '$$$'.join([play_url_single for _ in labels])

        vod = {
            'vod_id': text(info.get('id')) or vid,
            'vod_name': text(info.get('title')),
            'vod_pic': fix_pic(info.get('poster_url'), self.want_jpg),
            'type_name': ','.join([text(x) for x in as_list(info.get('genres')) if text(x)]),
            'vod_remarks': text(info.get('remarks')),
            'vod_year': text(info.get('year')),
            'vod_area': text(info.get('area')),
            'vod_actor': ','.join([text(x) for x in as_list(info.get('actors')) if text(x)]),
            'vod_director': ','.join([text(x) for x in as_list(info.get('directors')) if text(x)]),
            'vod_content': clean_html(info.get('description')),
            'vod_play_from': '$$$'.join(labels),
            'vod_play_url': play_url,
        }
        return {'list': [vod]}

    # ------------------------------------------------------------ 播放
    def _probe(self, url):
        """探活：返回 True 表示这个地址真能拉流。"""
        if not url:
            return False
        if '.m3u8' not in url.lower() and not text(url).startswith('http'):
            return True
        status, body = self._fetch_head(url)
        if status in (404, 403, 401, 410):
            return False
        if status == 0:
            return False
        if '#EXTM3U' not in body:
            # 直链 mp4 / flv：只要能连上就放行
            low = body[:200].lower()
            if '<html' in low or 'not found' in low:
                return False
            return True
        # master playlist：跟一层子列表确认真有分段
        if '#EXTINF' in body:
            return True
        sub = ''
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                sub = line
                break
        if not sub:
            return False
        status2, body2 = self._fetch_head(sub if sub.startswith('http') else self._join(url, sub))
        if status2 in (404, 403, 410, 0):
            return False
        return '#EXTM3U' in body2 or '#EXTINF' in body2

    def _join(self, base, rel):
        try:
            if '://' not in rel and '/' in base:
                head, _, _ = base.rpartition('/')
                if rel.startswith('/'):
                    parts = base.split('/')
                    if len(parts) >= 3:
                        return parts[0] + '//' + parts[2] + rel
                return head + '/' + rel
        except Exception:
            pass
        return rel

    def _fetch_head(self, url):
        headers = {'user-agent': UA, 'accept': '*/*', 'referer': self.host + '/'}
        if _NET_BACKEND == 'requests':
            try:
                resp = _SESSION.get(url, headers=headers, stream=True,
                                    timeout=(PROBE_CONNECT, PROBE_READ))
                status = resp.status_code
                body = ''
                try:
                    chunk = resp.raw.read(PROBE_BYTES, decode_content=True) or b''
                    body = chunk.decode('utf-8', 'ignore')
                except Exception:
                    body = resp.text[:PROBE_BYTES] if hasattr(resp, 'text') else ''
                try:
                    resp.close()
                except Exception:
                    pass
                return status, body
            except Exception:
                return 0, ''
        elif _NET_BACKEND == 'urllib':
            try:
                req = _urllib_request.Request(url, headers=headers)
                resp = _URLOPEN(req, timeout=PROBE_READ)
                return getattr(resp, 'status', 200), resp.read(PROBE_BYTES).decode('utf-8', 'ignore')
            except Exception:
                return 0, ''
        return 0, ''

    def _resolve_line(self, line):
        """把一条线路解析成最终可播地址。"""
        line = as_dict(line)
        url = text(line.get('url'))
        kind = text(line.get('url_kind'))
        need = line.get('resolve_required')

        if kind == 'm3u8' and not need:
            return url
        if kind == 'resolve_ticket' or need:
            ticket = url.replace('resolve://', '')
            data = self._api('/v1/playback/resolve-line', [('view', 'compact')],
                             method='POST', body={'ticket': ticket})
            data = as_dict(data)
            if data.get('message'):
                return ''
            got = text(as_dict(data.get('line')).get('url'))
            if got:
                return got
            return ''
        return url

    def _play_result(self, url):
        headers = json.dumps({'user-agent': UA, 'referer': self.host + '/'})
        return {'parse': 0, 'playUrl': '', 'url': url, 'header': headers}

    def playerContent(self, flag, id, vipFlags):
        token = text(id)
        if not token:
            return {'parse': 0, 'playUrl': '', 'url': '',
                    'header': json.dumps({'user-agent': UA})}

        flag = text(flag)
        cache_key = 'play:%s:%s' % (token, flag)
        hit = _PLAY_CACHE.get(cache_key)
        if hit and now() - hit[1] < PLAY_TTL:
            return self._play_result(hit[0])

        deadline = now() + PLAY_BUDGET
        lines = self._lines_of(token)

        # 1. 用户点的线路优先，其余按偏好顺序跟在后面
        ordered = []
        picked = None
        for line in lines:
            label = text(line.get('display_label')) or text(line.get('provider_name'))
            if flag and label == flag and picked is None:
                picked = line
            else:
                ordered.append(line)
        candidates = ([picked] if picked else []) + ordered
        candidates = candidates[:MAX_CANDIDATES]

        last_http = ''
        for line in candidates:
            if now() > deadline:
                break
            if not line:
                continue
            key = text(line.get('provider_id')) or text(line.get('display_label'))
            if _DEAD.get(key, 0) > now():
                continue
            url = ''
            try:
                url = self._resolve_line(line)
            except Exception:
                url = ''
            if not url or not url.startswith('http'):
                _DEAD[key] = now() + 60
                continue
            if not self._probe(url):
                # 探活没过：记下来，先别给播放器；但留一个兜底地址
                _DEAD[key] = now() + 120
                if not last_http:
                    last_http = url
                continue
            _PLAY_CACHE[cache_key] = (url, now())
            return self._play_result(url)

        # 2. 全部探活失败时，把最后一个 http 地址原样交出去，
        #    交给播放器自己再试一次，总比黑屏强
        if last_http:
            return self._play_result(last_http)

        return {'parse': 0, 'playUrl': '', 'url': '',
                'header': json.dumps({'user-agent': UA})}

    # ------------------------------------------------------------ 其它
    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|m3u|mp4|flv|mkv|ts|mov)(\?|$)', text(url), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [200, 'text/plain', '']
