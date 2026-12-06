import re, sys, json, base64
import urllib.parse
from urllib.parse import urljoin, quote
from base.spider import Spider

sys.path.append('..')


def _gmul(a, b):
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


def _build_sbox():
    inv = [0] * 256
    for i in range(1, 256):
        r, base, e = 1, i, 254
        while e:
            if e & 1:
                r = _gmul(r, base)
            base = _gmul(base, base)
            e >>= 1
        inv[i] = r

    def rotl(x, n):
        return ((x << n) | (x >> (8 - n))) & 0xFF

    return [inv[i] ^ rotl(inv[i], 1) ^ rotl(inv[i], 2) ^ rotl(inv[i], 3) ^ rotl(inv[i], 4) ^ 0x63
            for i in range(256)]


SBOX = _build_sbox()
INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36, 0x6C, 0xD8, 0xAB, 0x4D]


class _AES(object):
    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise ValueError("bad key")
        self.nk = len(key) // 4
        self.nr = self.nk + 6
        self.rk = self._expand(key)

    def _expand(self, key):
        w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
        for i in range(self.nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % self.nk == 0:
                t = t[1:] + t[:1]
                t = [SBOX[b] for b in t]
                t[0] ^= RCON[i // self.nk - 1]
            elif self.nk > 6 and i % self.nk == 4:
                t = [SBOX[b] for b in t]
            w.append([w[i - self.nk][j] ^ t[j] for j in range(4)])
        return w

    def _add(self, s, rnd):
        for c in range(4):
            for r in range(4):
                s[r][c] ^= self.rk[rnd * 4 + c][r]

    def enc(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._add(s, 0)
        for rnd in range(1, self.nr + 1):
            for r in range(4):
                for c in range(4):
                    s[r][c] = SBOX[s[r][c]]
            for r in range(1, 4):
                s[r] = s[r][r:] + s[r][:r]
            if rnd != self.nr:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
                    s[1][c] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
                    s[2][c] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
                    s[3][c] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
            self._add(s, rnd)
        return bytes(s[r][c] for c in range(4) for r in range(4))

    def dec(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._add(s, self.nr)
        for rnd in range(self.nr - 1, -1, -1):
            for r in range(1, 4):
                s[r] = s[r][-r:] + s[r][:-r]
            for r in range(4):
                for c in range(4):
                    s[r][c] = INV_SBOX[s[r][c]]
            self._add(s, rnd)
            if rnd != 0:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
                    s[1][c] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
                    s[2][c] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
                    s[3][c] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
        return bytes(s[r][c] for c in range(4) for r in range(4))


def _pkcs7_unpad(raw):
    if not raw:
        return b""
    n = raw[-1]
    if 1 <= n <= 16 and n <= len(raw) and raw[-n:] == bytes([n]) * n:
        return bytes(raw[:-n])
    return bytes(raw)


def _aes_cbc_dec(data, key, iv):
    if not data or len(data) % 16:
        raise ValueError("ciphertext length must be a positive multiple of 16")
    aes = _AES(key)
    out, prev = bytearray(), iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = aes.dec(blk)
        out += bytes(dec[j] ^ prev[j] for j in range(16))
        prev = blk
    return _pkcs7_unpad(out)


def _b64d(s):
    s = urllib.parse.unquote(str(s or "")).strip()
    s = re.sub(r"\s+", "", s)
    if not s:
        return b""
    s = s.replace("-", "+").replace("_", "/").rstrip("=")
    s += "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s)
    except Exception:
        return b""


def _decrypt_baidu(url):
    url = str(url or "").strip()
    if url.startswith("//"):
        url = "http:" + url
    m = re.match(r"^https?://baidu\.con/(.+)$", url, re.I)
    if not m:
        return ""
    body = urllib.parse.unquote(m.group(1)).strip()
    if len(body) <= 16:
        return ""
    key = body[:16].encode("utf-8", "ignore")
    if len(key) != 16:
        return ""
    raw = _b64d(body[16:])
    if not raw or len(raw) % 16:
        return ""
    try:
        text = _aes_cbc_dec(raw, key, key).decode("utf-8", "ignore").strip()
    except Exception:
        return ""
    return text if text.startswith("http") else ""


_COVER_FIX = {
    '87172': 'https://media.themoviedb.org/t/p/w300_and_h450_face/p4kokL6AEomeAmqBeHcvAkijqGC.jpg',
    '87134': 'https://media.themoviedb.org/t/p/w300_and_h450_face/fAbq9BIAipy7NrxX6nPJS0zGNbI.jpg',
    '87205': 'https://media.themoviedb.org/t/p/w300_and_h450_face/3TbEPaiI4GvSwsAzvgGPc0ceS6r.jpg',
    '87113': 'https://media.themoviedb.org/t/p/w300_and_h450_face/f3NfaHrYoLlPpMMIoI5DkPdtkhY.jpg',
    '87081': 'https://media.themoviedb.org/t/p/w300_and_h450_face/yWHIxYJII7fRpbgZZVEUk7uxDZs.jpg',
    '87124': 'https://media.themoviedb.org/t/p/w300_and_h450_face/RpTtrk34ilDtu5kYKlcJACfl0k.jpg',
    '87119': 'https://media.themoviedb.org/t/p/w300_and_h450_face/hE0F8gAafaNWadntvcnkWFt6SFj.jpg',
    '87095': 'https://media.themoviedb.org/t/p/w300_and_h450_face/pIsss4EXuo4vmnhiXHRgxWSwHBF.jpg',
    '87100': 'https://media.themoviedb.org/t/p/w300_and_h450_face/tIxwFaqFjdfVFlUrNCviSzwWPLP.jpg',
    '87130': 'https://media.themoviedb.org/t/p/w300_and_h450_face/u0OI3mZPgcGGYOOZls6lPARHmFR.jpg',
    '20182': 'https://media.themoviedb.org/t/p/w300_and_h450_face/uWWmqeC1jEAGl9Nj3W65PL7Bvon.jpg',
    '87186': 'https://media.themoviedb.org/t/p/w300_and_h450_face/nwyAslOZFTrrvHyEYcJljGwmNkB.jpg',
    '87080': 'https://media.themoviedb.org/t/p/w300_and_h450_face/hfrj0p93U9vswFfoWQbxpr9b6Mk.jpg',
    '87206': 'https://media.themoviedb.org/t/p/w300_and_h450_face/zyJ1a6kY4VatxhwBOOmxKurCwKv.jpg',
    '87121': 'https://media.themoviedb.org/t/p/w300_and_h450_face/1eqr1WHioGz42NQoAtV5e1Fc3NB.jpg',
}


def _fix_cover(vod):
    try:
        if isinstance(vod, dict):
            rep_pic = _COVER_FIX.get(str(vod.get('vod_id') or ''))
            if rep_pic:
                vod['vod_pic'] = rep_pic
    except Exception:
        pass
    return vod


class Spider(Spider):
    headers = {'User-Agent': 'okhttp/4.12.0'}
    parse_headers = {'User-Agent': 'okhttp-okgo/jeasonlzy'}

    FIXED_CONFIG = {
        'host': 'http://cms.lyyytv.cn',
        'cmskey': 'wP5bvxoc3yv7FoBQENFZuAF0EUYr4LTy',
        'RawPlayUrl': 0,
        'parse_ids': [10, 9, 15, 14, 11, 8, 7, 6, 5, 1, 2, 3, 4, 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40],
        'page_ids': [9, 10, 16, 12, 8, 6, 7, 11, 5, 1, 2, 3, 4, 14, 15, 13, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40]
    }

    def init(self, extend=''):
        self.host = self.FIXED_CONFIG['host']
        self.cmskey = self.FIXED_CONFIG.get('cmskey', '')
        self.parse_ids = self.FIXED_CONFIG.get('parse_ids', [10])
        self.page_ids = self.FIXED_CONFIG.get('page_ids', [9])
        self._last_parse_ok = None
        self._last_page_ok = None
        raw_play_url = self.FIXED_CONFIG.get('RawPlayUrl', 0)
        if raw_play_url == 1:
            self.raw_play_url = 1
        else:
            self.raw_play_url = 0

    def _fys_api_url(self, pid):
        return 'http://4kzj.lyyytv.cn/api/index?parsesId=%s&appid=10001&videoUrl=' % pid

    def ldmax_decrypt(self, encrypted_base64, depth=0):
        if depth > 5:
            return None
        cleaned = re.sub(r'\s+', '', encrypted_base64)
        try:
            decoded = base64.b64decode(cleaned, validate=True).decode('utf-8', errors='ignore')
        except Exception:
            return encrypted_base64
        url = re.sub(r'\s+', '', decoded)
        if 'ldmax.cooom' not in url:
            return url
        path = re.sub(r'https?://ldmax\.cooom/', '', url)
        if len(path) < 16:
            return None
        key = path[:16][::-1].encode('utf-8')
        ciphertext_b64 = re.sub(r'\s+', '', path[16:])
        try:
            ciphertext = base64.b64decode(ciphertext_b64, validate=True)
        except Exception:
            return None
        try:
            decrypted = _aes_cbc_dec(ciphertext, key, key)
        except Exception:
            return None
        result = decrypted.decode('utf-8', errors='ignore').strip()
        if 'ldmax.cooom' in result:
            return self.ldmax_decrypt(base64.b64encode(result.encode('utf-8')).decode('utf-8'), depth + 1)
        return result

    def _fys_race(self, ids, url, timeout=20):
        def _seq():
            for pid in ids:
                try:
                    resp = self.fetch(self._fys_api_url(pid) + quote(url, safe=''), headers=self.parse_headers, timeout=25).json()
                except Exception:
                    continue
                if resp and resp.get('url'):
                    return pid, resp
            return None, None
        try:
            import threading
            import queue
        except Exception:
            return _seq()
        q = queue.Queue()
        for pid in ids:
            q.put(pid)
        done = threading.Event()
        holder = {}
        lock = threading.Lock()

        def _work():
            while not done.is_set():
                try:
                    pid = q.get_nowait()
                except Exception:
                    return
                try:
                    resp = self.fetch(self._fys_api_url(pid) + quote(url, safe=''), headers=self.parse_headers, timeout=25).json()
                except Exception:
                    resp = None
                if resp and resp.get('url'):
                    with lock:
                        if 'pid' not in holder:
                            holder['pid'] = pid
                            holder['resp'] = resp
                    done.set()
                    return

        try:
            for _ in range(min(20, len(ids))):
                threading.Thread(target=_work, daemon=True).start()
        except Exception:
            return _seq()
        done.wait(timeout)
        if 'pid' in holder:
            return holder['pid'], holder['resp']
        return None, None

    def ldmax_parse(self, video_url):
        decrypted = self.ldmax_decrypt(video_url)
        if not decrypted or not re.match(r'^https?://', decrypted):
            return None
        decrypted = re.sub(r'(lyyytv\.cn/d/file/)[0-9a-fA-F]*([0-9a-fA-F]{32})(?=/|$)', r'\1\2', decrypted, count=1)
        _ids = list(getattr(self, 'parse_ids', [16]))
        resp = None
        pid = None
        _last = getattr(self, '_last_parse_ok', None)
        if _last in _ids:
            try:
                _r = self.fetch(self._fys_api_url(_last) + quote(decrypted, safe=''), headers=self.parse_headers, timeout=30).json()
            except Exception:
                _r = None
            if _r and _r.get('url'):
                pid, resp = _last, _r
        if resp is None:
            pid, resp = self._fys_race(_ids, decrypted)
        if not resp or not resp.get('url'):
            return None
        self._last_parse_ok = pid
        raw = resp['url']
        final_url = self.ldmax_decrypt(raw)
        if not final_url or not re.match(r'^https?://', final_url or ''):
            final_url = raw
        if 'baidu.con/' in str(final_url):
            dec = _decrypt_baidu(final_url)
            if dec:
                final_url = dec
        if 'pan.wo.cn' in str(final_url) and '?fid=' in str(final_url):
            _head, _, _fid = str(final_url).partition('?fid=')
            final_url = _head + '?fid=' + quote(urllib.parse.unquote(_fid), safe='')
        if final_url and re.match(r'^https?://', final_url):
            return {'url': final_url, 'type': resp.get('type', 'video')}
        return None

    def _fys_page(self, page_url):
        def _ok(resp):
            if not resp or not resp.get('url'):
                return ''
            u = resp['url']
            if 'baidu.con/' in str(u):
                u = _decrypt_baidu(u) or u
            return u if (u and re.match(r'^https?://', u)) else ''
        _ids = list(getattr(self, 'page_ids', [13]))
        _last = getattr(self, '_last_page_ok', None)
        if _last in _ids:
            try:
                resp = self.fetch(self._fys_api_url(_last) + quote(page_url, safe=''), headers=self.parse_headers, timeout=25).json()
            except Exception:
                resp = None
            u = _ok(resp)
            if u:
                return u
        pid, resp = self._fys_race(_ids, page_url)
        u = _ok(resp)
        if u:
            self._last_page_ok = pid
            return u
        return ''

    def homeVideoContent(self):
        data = self.fetch(f"{self.host}/api.php/app/index_video?token=", headers=self.headers).json()
        videos = []
        for item in data['list']:
            videos.extend(item['vlist'])
        for _v in videos:
            _fix_cover(_v)
        return {'list': videos}

    def homeContent(self, filter):
        data = self.fetch(f"{self.host}/api.php/app/nav?token=", headers=self.headers).json()
        keys = ["class", "area", "lang", "year", "letter", "by", "sort"]
        filters = {}
        classes = []

        for item in data['list']:
            has_non_empty_field = False
            jsontype_extend = item["type_extend"]
            classes.append({"type_name": item["type_name"], "type_id": item["type_id"]})

            for key in keys:
                if key in jsontype_extend and jsontype_extend[key].strip() != "":
                    has_non_empty_field = True
                    break

            if has_non_empty_field:
                filters[str(item["type_id"])] = []

            for dkey in jsontype_extend:
                if dkey in keys and jsontype_extend[dkey].strip() != "":
                    values = jsontype_extend[dkey].split(",")
                    value_array = []
                    for value in values:
                        if value.strip() != "":
                            value_array.append({"n": value.strip(), "v": value.strip()})
                    filters[str(item["type_id"])].append({"key": dkey, "name": dkey, "value": value_array})

        return {"class": classes, "filters": filters}

    def categoryContent(self, tid, pg, filter, extend):
        query_params = [
            f"tid={tid}",
            f"pg={pg}",
            f"limit=18"
        ]
        if extend.get('class'):
            query_params.append(f"class={extend.get('class')}")
        if extend.get('area'):
            query_params.append(f"area={extend.get('area')}")
        if extend.get('lang'):
            query_params.append(f"lang={extend.get('lang')}")
        if extend.get('year'):
            query_params.append(f"year={extend.get('year')}")

        url = f"{self.host}/api.php/app/video?" + "&".join(query_params)
        data = self.fetch(url, headers=self.headers).json()
        try:
            for _v in (data.get('list') or []):
                _fix_cover(_v)
        except Exception:
            pass
        return data

    def searchContent(self, key, quick, pg="1"):
        data = self.fetch(f"{self.host}/api.php/app/search?text={key}&pg={pg}", headers=self.headers).json()
        videos = data['list']
        for item in data['list']:
            item.pop('type', None)
            _fix_cover(item)
        return {'list': videos, 'page': pg}

    def detailContent(self, ids):
        data = self.fetch(f"{self.host}/api.php/app/video_detail?id={ids[0]}", headers=self.headers).json()['data']
        show, paly_urls = [], []

        for i in data['vod_url_with_player']:
            urls = i['url'].split('#')
            urls2 = []
            for j in urls:
                if j:
                    url = j.split('$', 1)
                    urls2.append(f"{url[0]}${self.lvdou(url[1])}")
            paly_urls.append('#'.join(urls2))

            show.append(i['name'].strip())

        data.pop('vod_url_with_player')
        data['vod_play_from'] = '$$$'.join(show)
        data['vod_play_url'] = '$$$'.join(paly_urls)
        _fix_cover(data)
        return {'list': [data]}

    def playerContent(self, flag, video_id, vipFlags):
        video_id = urllib.parse.unquote(video_id)
        is_plain_url = video_id.startswith(('http://', 'https://'))
        if is_plain_url and 'lyyytv.cn' not in video_id and re.search(r'\.(mp4|m3u8|flv|avi|mkv|ts|mov|wmv|webm)(\?|#|$)', video_id, re.IGNORECASE):
            return {'jx': 0, 'parse': 0, 'playUrl': '', 'url': video_id, 'header': self.headers}
        if (not is_plain_url) or (is_plain_url and 'lyyytv.cn' in video_id):
            parsed = self.ldmax_parse(video_id)
            if parsed:
                return {'jx': 0, 'parse': 0, 'playUrl': '', 'url': parsed['url'], 'header': self.headers}
        if self.check_paly_url(video_id):
            return {'jx': 0, 'parse': 0, 'playUrl': '', 'url': video_id, 'header': self.headers}
        if is_plain_url:
            real = self._fys_page(video_id)
            if real:
                return {'jx': 0, 'parse': 0, 'playUrl': '', 'url': real, 'header': self.headers}
        return {'jx': 1, 'playUrl': '', 'parse': 1, 'url': video_id, 'header': self.headers}

    def lvdou(self, text):
        key = self.cmskey[:16].encode("utf-8")
        iv = self.cmskey[-16:].encode("utf-8")
        original_text = text
        url_prefix = "lvdou+"

        if original_text.startswith(url_prefix):
            ciphertext_b64 = original_text[len(url_prefix):]
            try:
                ct_bytes = base64.b64decode(ciphertext_b64)
                pt_bytes = _aes_cbc_dec(ct_bytes, key, iv)
                return pt_bytes.decode('utf-8')
            except Exception:
                return original_text
        else:
            return original_text

    def raw_url(self, original_url):
        try:
            response = self.fetch(original_url, allow_redirects=False, stream=True, timeout=20)
            if 300 <= response.status_code < 400:
                redirect_location = response.headers.get('Location')
                if redirect_location:
                    real_url = urljoin(original_url, redirect_location)
                    return real_url
            return original_url
        except Exception:
            return original_url

    def check_paly_url(self, content):
        pattern = r"https?://.*(?:\.(?:mp4|m3u8|flv|avi|mkv|ts|mov|wmv|webm)|lyyytv\.cn/)"
        return bool(re.search(pattern, content, re.IGNORECASE))

    def getName(self):
        pass

    def localProxy(self, param):
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass