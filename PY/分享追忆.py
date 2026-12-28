# -*- coding: utf-8 -*-
"""追忆影视 (NOX/com.recall.app) 影视仓/TVBox py 源 - 2026-12-23.5 精简版·领奖收紧

TVBox 配置 ext: "file:///.../py_zhuiyi.py|{"name":"账号","password":"密码"}

弹幕默认 2000 条(约 153KB); ext 加 "danmaku_limit":N 可调(0=不取)。
内置账号为明文口令, 自用勿公开转发; 详见同目录《追忆影视_影视仓配置与排错.md》/《追忆影视_逆向进展报告.md》。

"""
import string
import math
import base64, binascii, hashlib, hmac, json, os, random, re, sys, threading, time
import urllib.parse
import http.server
import html as _html

try:
    import requests
    _SESSION = requests.Session()
    _SESSION.headers.update({
        "User-Agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
                       "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 "
                       "Mobile/15E148 Safari/604.1 NOX/1.0 Mobile/15E148"),
    })
except Exception:
    requests = None
    _SESSION = None
APP_VERSION = "5.8.0"
APP_PACKAGE = "com.recall.app"

APP_VERSION_CODE = "58"
DEVICE_ID = "758c5f90907b7eba"

APP_SIGNATURE = ("EB:19:FD:A7:8F:67:99:CD:6C:F0:6F:A4:72:3F:7A:C7:E9:2E:95:79:6F:5B:"
                 "60:EA:CD:D8:05:CF:3E:06:D9:71")
NOX_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1 NOX/1.0 Mobile/15E148")
RSA_PUBLIC_BODY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAq2wG1LBwIQFUdi4z0i0F"
    "mKpSXtLpfDc5igDLLlfgu6wPWnWkbJbrV+RCcQe/Uud2DzAiLoxXfc82F0Y216bI"
    "078x9c7cqqKibyTig9P36sOe25Zaz+dNg0CfvaANFryz+A51nNamJltY3Ipq2bmR"
    "feKvV8aYc0A8RKvY1rWV5G/9xjKEK4nW6xKG95tCKg8AZDglog3Bn3SnwBJfsKuT"
    "wpRSOun1qqTNKCj2yUZfM/eNuaLSXWrgo83BscV8vF06MuaC23EMOdwL4WZDBLfv"
    "x+V4MdjA5i/wFsMFGeNgw99MhQdiepb7N/8CV9+cEUiNxPRJKyOFeDARqaO85YGO"
    "pwIDAQAB")
RSA_PUBLIC_PEM = ("-----BEGIN PUBLIC KEY-----\n"
                   + "\n".join(RSA_PUBLIC_BODY[i:i + 64]
                                for i in range(0, len(RSA_PUBLIC_BODY), 64))
                   + "\n-----END PUBLIC KEY-----\n")
def _rsa_public_pems():

    return [RSA_PUBLIC_PEM]
_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
_RCON = [0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36,0x6c,0xd8]

def _xtime(a):
    return ((a << 1) ^ 0x1b) & 0xff if a & 0x80 else (a << 1) & 0xff
def _mul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        b >>= 1
        a = _xtime(a)
    return r
def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[x] for x in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[x] for x in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr
def _aes_encrypt_block(block, w, nr):
    s = list(block)
    def ark(rnd):
        for c in range(4):
            for r in range(4):
                s[r + 4 * c] ^= w[rnd * 4 + c][r]
    ark(0)
    for rnd in range(1, nr + 1):
        for i in range(16):
            s[i] = _SBOX[s[i]]
        for r in range(1, 4):
            row = [s[r + 4 * c] for c in range(4)]
            row = row[r:] + row[:r]
            for c in range(4):
                s[r + 4 * c] = row[c]
        if rnd != nr:
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                s[4 * c + 0] = _mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3]
                s[4 * c + 1] = a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3]
                s[4 * c + 2] = a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3)
                s[4 * c + 3] = _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)
        ark(rnd)
    return bytes(s)
def _gf_mul(x, y):
    R = 0xe1 << 120
    z = 0
    v = y
    for i in range(128):
        if (x >> (127 - i)) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ R
        else:
            v >>= 1
    return z
def _ghash(h, data):
    y = 0
    for i in range(0, len(data), 16):
        blk = data[i:i + 16].ljust(16, b"\x00")
        y = _gf_mul(y ^ int.from_bytes(blk, "big"), h)
    return y.to_bytes(16, "big")
def aes_gcm_encrypt(key, plaintext, aad=b"", iv=None):
    if len(key) not in (16, 24, 32):
        raise ValueError("bad key length")
    if iv is None:
        iv = os.urandom(12)
    w, nr = _expand_key(key)
    h = int.from_bytes(_aes_encrypt_block(b"\x00" * 16, w, nr), "big")
    j0 = iv + b"\x00\x00\x00\x01"
    ctr = int.from_bytes(j0, "big")
    ct = bytearray()
    for i in range(0, len(plaintext), 16):
        ctr = (ctr & ~0xffffffff) | ((ctr + 1) & 0xffffffff)
        ks = _aes_encrypt_block(ctr.to_bytes(16, "big"), w, nr)
        ct += bytes(a ^ b for a, b in zip(plaintext[i:i + 16], ks))
    ct = bytes(ct)
    aad_p = aad + b"\x00" * ((-len(aad)) % 16)
    ct_p = ct + b"\x00" * ((-len(ct)) % 16)
    s = _ghash(h, aad_p + ct_p + (len(aad) * 8).to_bytes(8, "big")
               + (len(ct) * 8).to_bytes(8, "big"))
    tag = bytes(a ^ b for a, b in zip(s, _aes_encrypt_block(j0, w, nr)))
    return iv + ct + tag
def aes_gcm_decrypt(key, blob):
    if len(blob) < 28:
        raise ValueError("too short")
    iv, ct, tag = blob[:12], blob[12:-16], blob[-16:]
    w, nr = _expand_key(key)
    h = int.from_bytes(_aes_encrypt_block(b"\x00" * 16, w, nr), "big")
    j0 = iv + b"\x00\x00\x00\x01"
    aad = b""
    s = _ghash(h, aad + ct + b"\x00" * ((-len(ct)) % 16)
               + (0).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big"))
    exp = bytes(a ^ b for a, b in zip(s, _aes_encrypt_block(j0, w, nr)))
    if not hmac.compare_digest(exp, tag):
        raise ValueError("gcm tag mismatch")
    ctr = int.from_bytes(j0, "big")
    pt = bytearray()
    for i in range(0, len(ct), 16):
        ctr = (ctr & ~0xffffffff) | ((ctr + 1) & 0xffffffff)
        ks = _aes_encrypt_block(ctr.to_bytes(16, "big"), w, nr)
        pt += bytes(a ^ b for a, b in zip(ct[i:i + 16], ks))
    return bytes(pt)
def _mgf1(seed, length):
    out = b""
    c = 0
    while len(out) < length:
        out += hashlib.sha256(seed + c.to_bytes(4, "big")).digest()
        c += 1
    return out[:length]
def _der_len(buf, i):
    n = buf[i]
    i += 1
    if n < 0x80:
        return n, i
    k = n & 0x7f
    v = int.from_bytes(buf[i:i + k], "big")
    return v, i + k
def _rsa_pub_from_pem(pem):
    body = "".join(l.strip() for l in pem.splitlines() if "-----" not in l)
    der = base64.b64decode(body)
    _, i = _der_len(der, 1)
    assert der[i] == 0x30, "expect AlgorithmIdentifier"
    alen, i = _der_len(der, i + 1)
    i += alen
    assert der[i] == 0x03, "expect BIT STRING"
    blen, i = _der_len(der, i + 1)
    i += 1
    assert der[i] == 0x30, "expect RSAPublicKey SEQUENCE"
    rlen, i = _der_len(der, i + 1)
    assert der[i] == 0x02, "expect INTEGER n"
    nlen, i = _der_len(der, i + 1)
    n = int.from_bytes(der[i:i + nlen], "big")
    i += nlen
    assert der[i] == 0x02, "expect INTEGER e"
    elen, i = _der_len(der, i + 1)
    e = int.from_bytes(der[i:i + elen], "big")
    return n, e
RSA_PUBLIC_PEMS = _rsa_public_pems()
_RSA_KEYS = [_rsa_pub_from_pem(p) for p in RSA_PUBLIC_PEMS]
_RSA_N, _RSA_E = _RSA_KEYS[0]

def rsa_oaep_encrypt(msg, idx=0):
    n, e = _RSA_KEYS[idx]
    hlen = 32
    k = (n.bit_length() + 7) // 8
    if len(msg) > k - 2 * hlen - 2:
        raise ValueError("message too long")
    lhash = hashlib.sha256(b"").digest()
    ps = b"\x00" * (k - len(msg) - 2 * hlen - 2)
    db = lhash + ps + b"\x01" + msg
    seed = os.urandom(hlen)
    masked_db = bytes(a ^ b for a, b in zip(db, _mgf1(seed, k - hlen - 1)))
    masked_seed = bytes(a ^ b for a, b in zip(seed, _mgf1(masked_db, hlen)))
    em = b"\x00" + masked_seed + masked_db
    return pow(int.from_bytes(em, "big"), e, n).to_bytes(k, "big")
def b64e(b):
    return base64.b64encode(b).decode()
def b64d(s):
    if isinstance(s, str):
        s = s.encode()
    return base64.b64decode(s)
def rand_b64(nbytes):
    return b64e(os.urandom(nbytes))
def hmac_sha256_hex(key_b64, data):
    key = b64d(key_b64)
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hmac.new(key, data, hashlib.sha256).hexdigest()
def build_envelope(aes_key_b64, hmac_key_b64, descriptor):
    plain = json.dumps(descriptor, separators=(",", ":"),
                       ensure_ascii=False).encode("utf-8")
    c = b64e(aes_gcm_encrypt(b64d(aes_key_b64), plain))
    n = rand_b64(16)
    t = str(int(time.time() * 1000))
    s = hmac_sha256_hex(hmac_key_b64, c + t + n)
    return {"c": c, "s": s, "n": n, "t": t}
def evp_bytes_to_key(password, salt, keylen=32, ivlen=16, md="md5"):
    d = b""
    prev = b""
    while len(d) < keylen + ivlen:
        prev = hashlib.new(md, prev + password + salt).digest()
        d += prev
    return d[:keylen], d[keylen:keylen + ivlen]
def pbkdf2_key_iv(password, salt, iterations=1000, keylen=32, ivlen=16, md="sha1"):
    dk = hashlib.pbkdf2_hmac(md, password, salt, iterations, keylen + ivlen)
    return dk[:keylen], dk[keylen:keylen + ivlen]
def openssl_decrypt(blob_b64, password):
    raw = b64d(blob_b64)
    if not raw.startswith(b"Salted__"):
        return None
    salt, ct = raw[8:16], raw[16:]
    pw = password.encode("utf-8") if isinstance(password, str) else password
    tries = []
    for md in ("md5", "sha256"):
        tries.append(evp_bytes_to_key(pw, salt, 32, 16, md))
        tries.append(evp_bytes_to_key(pw, b"", 32, 16, md))
    for md in ("sha1", "sha256"):
        for it in (1, 1000, 10000):
            tries.append(pbkdf2_key_iv(pw, salt, it, 32, 16, md))
            tries.append(pbkdf2_key_iv(pw, b"key_salt", it, 32, 16, md))
    for key, iv in tries:
        try:
            pt = _aes_cbc_decrypt(key, iv, ct)
        except Exception:
            continue
        if pt and _looks_like_plain(pt):
            return pt
    return None
def _aes_cbc_decrypt(key, iv, ct):
    w, nr = _expand_key(key)
    prev = iv
    out = bytearray()
    for i in range(0, len(ct), 16):
        blk = ct[i:i + 16]
        ks = _aes_encrypt_block(blk, w, nr)
        out += bytes(a ^ b for a, b in zip(prev, ks))
        prev = blk
    pad = out[-1]
    if 1 <= pad <= 16 and bytes(out[-pad:]) == bytes([pad]) * pad:
        out = out[:-pad]
    return bytes(out)
def _looks_like_plain(pt):
    if len(pt) < 8:
        return False
    try:
        t = pt.decode("utf-8")
    except Exception:
        return False
    t = t.strip()
    return t.startswith("{") and t.endswith("}") or t.startswith("[") and t.endswith("]")
CONFIG_MIRRORS = [

    "https://recally.oss-cn-chengdu.aliyuncs.com/nox/api.json",
    "https://zy-1253811961.cos.ap-chengdu.myqcloud.com/nox/api.json",
    "https://auroray.cd.bcebos.com/nox/api.json",
]

RESOURCE_BASE = "http://110.42.52.180:6688/app"

CONFIG_PASSWORD_CANDIDATES = [
    os.environ.get("NOX_CONFIG_PASSWORD", ""),
    "nox", "NOX", "com.recall.app", "recall", "1253811961", "zy-1253811961",
    "api.json", "nox/api.json", "key_salt", "Salted__", "U2FsdGVkX1",
    "NOX CINEMA TICKET", "recally", "5.8.0",
    "EB:19:FD:A7:8F:67:99:CD:6C:F0:6F:A4:72:3F:7A:C7:E9:2E:95:79:6F:5B:60:EA:CD:D8:05:CF:3E:06:D9:71",
    "EB19FDA78F6799CD6CF06FA4723F7AC7E92E95796F5B60EACDD805CF3E06D971",
]

RELAY_BASE = "http://110.42.52.180:8167"
AES_KEY = ""
HMAC_KEY = ""

API_ENDPOINTS = [
    "/api/ad-placements", "/api/ad-provider-config", "/api/app/share_text_config",
    "/api/app/theme-config", "/api/auth/logout", "/api/auth/refresh",
    "/api/auth/register", "/api/auth/tv/qrcode/cancel", "/api/auth/tv/qrcode/confirm",
    "/api/auth/tv/qrcode/scan", "/api/captcha/rotate", "/api/captcha/rotate/init",
    "/api/captcha/rotate/verify-search", "/api/danmaku/send", "/api/feature-permissions",
    "/api/feedback/submit", "/api/guest/config", "/api/image-headers",
    "/api/live-rooms/", "/api/navigations/1", "/api/notifications",
    "/api/notifications/read-all", "/api/player-config", "/api/playlist/square",
    "/api/recommend/for-you", "/api/renren/homepage", "/api/search/suggest",
    "/api/sync/favorites", "/api/sync/favorites/clear", "/api/sync/favorites/item",
    "/api/sync/preferences", "/api/sync/watch_history", "/api/sync/watch_history/clear",
    "/api/sync/watch_history/item", "/api/sync/watch_statistics",
    "/api/sync/watch_statistics/increment", "/api/user/avatar",
    "/api/user/default-avatars", "/api/user/feedback/history",
    "/api/user/invite-stats", "/api/user/notifications",
    "/api/user/notifications/read-all", "/api/user/notifications/unread-count",
    "/api/user/password", "/api/user/profile", "/api/user/reset-password/reset",
    "/api/user/reset-password/verify-questions", "/api/user/security/get-questions",
    "/api/user/security/set-questions", "/api/videos/parse-url",
    "/api/vip/reward/check", "/api/vv/callback",
]

PROBE_PATHS = ("/api/guest/config", "/api/navigations/1", "/api/player-config",
               "/api/feature-permissions")
BASE_CANDIDATES = [

]

def _http_get(url, timeout=15):
    try:
        if _SESSION is not None:
            r = _SESSION.get(url, headers={"User-Agent": NOX_UA}, timeout=timeout)
            if r.status_code == 200:
                return r.text
            return None
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": NOX_UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.getcode() == 200:
                return resp.read().decode("utf-8", "replace")
    except Exception:
        pass
    return None
def load_config(verbose=False):
    global RELAY_BASE, AES_KEY, HMAC_KEY
    for url in CONFIG_MIRRORS:
        text = _http_get(url)
        if not text:
            continue
        text = text.strip()
        for pwd in CONFIG_PASSWORD_CANDIDATES:
            if not pwd:
                continue
            pt = openssl_decrypt(text, pwd)
            if not pt:
                continue
            try:
                cfg = json.loads(pt.decode("utf-8"))
            except Exception:
                continue
            bases = (cfg.get("base_urls") or cfg.get("baseUrl") or cfg.get("base_url")
                     or cfg.get("api_base") or [])
            if isinstance(bases, str):
                bases = [bases]
            if bases:
                RELAY_BASE = bases[0].rstrip("/")
            AES_KEY = cfg.get("aes_key") or cfg.get("aesKey") or AES_KEY
            HMAC_KEY = cfg.get("hmac_key") or cfg.get("hmacKey") or HMAC_KEY
            if verbose:
                print("[NOX] config ok:", RELAY_BASE, "aes?", bool(AES_KEY))
            return cfg
    return None
def probe_base(base, timeout=8):
    if requests is None:
        return False
    for p in PROBE_PATHS:
        try:
            r = _SESSION.get(base.rstrip("/") + p, timeout=timeout)
        except Exception:
            continue
        if r.status_code in (200, 401, 403):
            body = r.text[:400]
            if r.status_code == 200 and (body.startswith("{") or body.startswith("[")):
                return True
            if any(k in body for k in ("base_url", "aes_key", "challenge", "code", "msg")):
                return True
    return False
def _fetch_challenge(base):
    for p in ("/api/captcha/rotate/init", "/api/captcha/rotate"):
        t = _http_get(base + p)
        if not t:
            continue
        try:
            j = json.loads(t)
        except Exception:
            continue
        for k in ("challenge", "id"):
            if j.get(k):
                return str(j[k])
        d = j.get("data")
        if isinstance(d, dict):
            for k in ("challenge", "id"):
                if d.get(k):
                    return str(d[k])
    return None
def discover_base(verbose=False, extra=None):
    global RELAY_BASE, AES_KEY, HMAC_KEY
    cands = [c for c in (list(BASE_CANDIDATES) + list(extra or [])) if c]
    for b in cands:
        b = b.strip().rstrip("/")
        if not b:
            continue
        if not probe_base(b):
            if verbose:
                print("[NOX] probe fail:", b)
            continue
        cl = NoXClient(base=b)
        cfg = None
        try:
            cfg = cl.handshake()
        except Exception:
            ch = _fetch_challenge(b)
            if ch:
                try:
                    cr = hmac.new(cl.device_id.encode(), ch.encode(), hashlib.sha256).hexdigest()
                    cfg = cl.handshake(challenge=ch, challenge_response=cr)
                except Exception:
                    cfg = None
        if not cfg:
            if verbose:
                print("[NOX] base fail:", b)
            continue
        RELAY_BASE = b
        AES_KEY = cfg.get("aes_key") or cl.aes_key or AES_KEY
        HMAC_KEY = cfg.get("hmac_key") or cl.hmac_key or HMAC_KEY
        CLIENT.base = b
        CLIENT.aes_key = AES_KEY
        CLIENT.hmac_key = HMAC_KEY
        if verbose:
            print("[NOX] base ok:", b, "aes?", bool(AES_KEY))
        return cfg
    return None
CHALLENGE_RESPONSE_MODE = os.environ.get("NOX_CR_MODE", "native")

CR_HMAC_KEY = (b"5f555918ec7d1f2c93e98bbfc2b65208f8a8b69168e2d7f2528f591c7901ac32")

def make_challenge_response(temp_key, temp_key_b64, challenge, device_id,
                            mode=None):
    mode = mode or CHALLENGE_RESPONSE_MODE
    ch = challenge.encode("utf-8")
    did = device_id.encode("utf-8")
    if mode == "native":
        return hmac.new(CR_HMAC_KEY, ch + b"|" + did, hashlib.sha256).hexdigest()
    if mode == "hmac_device_id":
        return hmac.new(did, ch, hashlib.sha256).hexdigest()
    if mode == "hmac_temp_key":
        return hmac.new(temp_key, ch, hashlib.sha256).hexdigest()
    if mode == "hmac_challenge_device":
        return hmac.new(ch, did, hashlib.sha256).hexdigest()
    if mode == "hmac_challenge_temp_key":
        return hmac.new(ch, temp_key, hashlib.sha256).hexdigest()
    if mode == "sha_challenge_device":
        return hashlib.sha256(ch + did).hexdigest()
    if mode == "sha_device_challenge":
        return hashlib.sha256(did + ch).hexdigest()
    if mode == "hmac_device_id_temp_key":
        return hmac.new(did, temp_key + ch, hashlib.sha256).hexdigest()
    if mode == "hmac_temp_key_device":
        return hmac.new(temp_key, did + ch, hashlib.sha256).hexdigest()
    if mode == "hmac_signature_challenge":
        return hmac.new(bytes.fromhex(APP_SIGNATURE.replace(":", "").lower()),
                        ch, hashlib.sha256).hexdigest()
    raise ValueError("unknown challenge_response mode: %s" % mode)
def selftest(base=None, verbose=True):
    b = (base or RELAY_BASE).rstrip("/")
    out = {}
    cl = NoXClient(base=b)
    try:
        code, body = cl._get("/api/health")
        out["health"] = (code, body[:120])
    except Exception as e:
        out["health"] = ("err", str(e))
    ch = cl.fetch_challenge()
    out["challenge"] = ch
    try:
        cfg = cl.handshake(challenge=ch)
        out["handshake"] = ("ok", cfg)
    except Exception as e:
        out["handshake"] = ("fail", str(e))
    if verbose:
        print("[NOX] base      :", b)
        print("[NOX] health    :", out["health"])
        print("[NOX] challenge :", ch)
        print("[NOX] handshake :", out["handshake"])
    return out
class NoXClient(object):
    def __init__(self, base=None, device_id=None):
        self.base = (base or RELAY_BASE or "").rstrip("/")
        self.device_id = device_id or DEVICE_ID
        self.aes_key = AES_KEY
        self.hmac_key = HMAC_KEY
        self.expires_at = 0
        self._token = ""
        self._key_idx = 0
        self._lock = threading.RLock()
        self._last_req = 0.0
        self.MIN_INTERVAL = float(os.environ.get("NOX_MIN_INTERVAL", "1.2"))
    def _throttle(self):
        wait = self.MIN_INTERVAL - (time.time() - self._last_req)
        if wait > 0:
            time.sleep(wait)
        self._last_req = time.time()
    def _http(self, method, url, data=None, headers=None, timeout=20):
        h = dict(headers or {})
        h.setdefault("User-Agent", NOX_UA)
        h.setdefault("Accept", "*/*")
        if _SESSION is not None:
            try:
                if method == "GET":
                    r = _SESSION.get(url, headers=h, timeout=timeout)
                else:
                    r = _SESSION.post(url, data=data, headers=h, timeout=timeout)
                return r.status_code, r.content
            except Exception as e:
                last = e
        else:
            last = RuntimeError("requests 不可用")
        try:
            import urllib.request
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.getcode(), resp.read()
        except Exception as e:
            raise RuntimeError("HTTP %s %s 失败: %s" % (method, url, e)) from last
    def _post(self, path, body_bytes, headers=None):
        if not self.base:
            raise RuntimeError("RELAY_BASE 未配置")
        url = self.base + path
        h = {"Content-Type": "application/octet-stream"}
        if headers:
            h.update(headers)
        return self._http("POST", url, body_bytes, h, 20)
    def _req_headers(self, env, trace=None):
        ts = env["t"]
        trace = trace or env["n"]
        token = hmac_sha256_hex(self.hmac_key, env["c"] + ts + trace)
        return {
            "X-Req-Id": self.device_id,
            "X-Req-Ts": ts,
            "X-Req-Trace": trace,
            "X-Req-Token": token,
        }
    def _app_headers(self):
        h = {
            "x-device-id": self.device_id,
            "x-app-package": APP_PACKAGE,
            "x-app-signature": APP_SIGNATURE,
            "x-app-version-code": APP_VERSION_CODE,
            "x-app-version-name": APP_VERSION,
            "Content-Type": "application/json",
            "Accept": "*/*",
        }
        if ACCESS_TOKEN:
            h["Authorization"] = "Bearer " + ACCESS_TOKEN
        return h
    def fetch_challenge(self):
        code, body = self._get("/api/captcha/rotate/init")
        if code != 200:
            return None
        try:
            j = json.loads(body.decode("utf-8"))
        except Exception:
            return None
        d = j.get("data") or {}
        if isinstance(d, dict):
            return d.get("id") or d.get("challenge")
        return None
    def _get(self, path, timeout=15):
        url = self.base + path
        try:
            return self._http("GET", url, None, self._app_headers(), timeout)
        except Exception as e:
            return -1, str(e).encode()
    def handshake(self, challenge=None, challenge_response=None):
        if challenge is None:
            challenge = self.fetch_challenge()
        if not challenge:
            raise RuntimeError("取不到 captcha challenge (/api/captcha/rotate/init)")
        temp_key = os.urandom(32)
        tk_b64 = base64.b64encode(temp_key).decode()
        if challenge_response is None:
            challenge_response = make_challenge_response(
                temp_key, tk_b64, challenge, self.device_id)
        plain = json.dumps({
            "temp_key": tk_b64,
            "device_id": self.device_id,
            "challenge": challenge,
            "challenge_response": challenge_response,
        }, separators=(",", ":")).encode("utf-8")
        blob = aes_gcm_encrypt(temp_key, plain)
        rsa_part = b64e(rsa_oaep_encrypt(temp_key))
        body = json.dumps({"data": rsa_part + "|" + b64e(blob)},
                          separators=(",", ":")).encode("utf-8")
        code, resp = self._post("/api/sync/preferences", body, self._app_headers())
        try:
            j = json.loads(resp.decode("utf-8"))
        except Exception:
            if code != 200:
                raise RuntimeError("handshake http %s" % code)
            raise RuntimeError("handshake: 非 JSON 响应 %r" % resp[:120])
        if j.get("code") != 0:
            raise RuntimeError("handshake 被拒: http=%s code=%s msg=%s (4006=结构/长度错, 4007=字段校验失败)"
                               % (code, j.get("code"), j.get("msg")))
        raw = j.get("data")
        if isinstance(raw, str):
            raw = b64d(raw)
        plain_out = aes_gcm_decrypt(temp_key, raw)
        cfg = json.loads(plain_out.decode("utf-8"))
        self.aes_key = cfg.get("aes_key") or self.aes_key
        self.hmac_key = cfg.get("hmac_key") or self.hmac_key
        self.expires_at = cfg.get("expires_at") or 0
        AES_KEY = self.aes_key
        HMAC_KEY = self.hmac_key
        return cfg
    BUSINESS_MODE = os.environ.get("NOX_CALL_MODE", "sync_push")
    def call(self, method, path, query=None, body=None, headers=None):
        if not self.aes_key:
            self.handshake()
        inner_headers = headers or {
            "X-App-Package": APP_PACKAGE,
            "X-App-Signature": APP_SIGNATURE,
            "X-App-Version-Code": APP_VERSION_CODE,
            "X-App-Version-Name": APP_VERSION,
        }
        payload = {"method": method.upper(), "path": path,
                   "query": query or "", "headers": inner_headers,
                   "body": body or ""}
        env = build_envelope(self.aes_key, self.hmac_key, payload)
        body_bytes = json.dumps({"bundle": env["c"]},
                                separators=(",", ":")).encode("utf-8")
        h = self._app_headers()
        h.update(self._req_headers(env))
        if self.BUSINESS_MODE == "direct":
            code, resp = self._post(path, body_bytes, h)
        else:
            code, resp = self._post("/api/sync/push", body_bytes, h)
        if code != 200 and (code == 429 or b"4003" in resp):
            time.sleep(5)
            env = build_envelope(self.aes_key, self.hmac_key, payload)
            body_bytes = json.dumps({"bundle": env["c"]},
                                    separators=(",", ":")).encode("utf-8")
            h = self._app_headers()
            h.update(self._req_headers(env))
            if self.BUSINESS_MODE == "direct":
                code, resp = self._post(path, body_bytes, h)
            else:
                code, resp = self._post("/api/sync/push", body_bytes, h)
        j = None
        try:
            j = json.loads(resp.decode("utf-8"))
        except Exception:
            pass
        raw = None
        if isinstance(j, dict):
            if isinstance(j.get("bundle"), str):
                raw = b64d(j["bundle"])
            elif isinstance(j.get("data"), str) and j.get("encrypted"):
                raw = b64d(j["data"])
            elif isinstance(j.get("data"), str) and j["data"].startswith("enc:"):
                raw = b64d(j["data"][4:])
        plain = None
        if raw is not None:
            try:
                plain = aes_gcm_decrypt(b64d(self.aes_key), raw).decode("utf-8")
            except Exception:
                plain = None
        if code != 200:
            raise RuntimeError("business call %s http %s: %s"
                               % (path, code, (plain or resp[:160])))
        if plain is not None:
            try:
                return json.loads(plain)
            except Exception:
                return {"raw": plain}
        if j is not None:
            return j
        return {"raw": resp}
CLIENT = NoXClient()

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        sys.path.append("..")
        from base.spider import Spider as _BaseSpider
    except Exception:
        class _BaseSpider(object):
            def log(self, msg):
                try:
                    print("[NOX]", msg)
                except Exception:
                    pass
def _log(msg):
    try:
        print("[NOX]", msg)
    except Exception:
        pass
_SRC_BY_FLAG = {}

ACCESS_TOKEN = ""

_AUTO_REGISTER = True
_AUTO_DONE = False
_AUTO_ERR = ""

_AUTO_VIP = True
_VIP_LAST_CLAIM = 0.0
_VIP_MIN_INTERVAL = 3600.0
_VIP_LOW_HOURS = 6.0
_BUILTIN_ACCOUNTS = [
    ("noxupja2jdf7", "Nxo8sRaBoNaK1O"),
    ("noxujzuus5fq", "Nx2zMEUgiogQJL"),
]
_ACCT_IDX = -1
_CUR_ACCOUNT = ""
_DM_BASE = ""
_DM_BY_EP = {}
_DM_CACHE = {}
_DM_ENABLED = True
_DM_LIMIT = 2000

_DM_PLATFORMS = ("iqiyi.com", "v.qq.com", "qq.com", "youku.com", "bilibili.com",
                 "mgtv.com", "sohu.com", "letv.com", "vipmgtv.com")
_INVITE_CODE = ""

def _login(name, password):
    body = json.dumps({"name": name, "password": password}, separators=(",", ":"))
    r = CLIENT.call("POST", "/api/auth/login", body=body)
    d = _unwrap(r)
    if not isinstance(d, dict):
        raise RuntimeError("登录响应异常: %r" % (d,))
    for k in ("access_token", "jwt_access_token", "token"):
        if d.get(k):
            return str(d[k])
    raise RuntimeError("登录响应里没有 token: %s" % json.dumps(d, ensure_ascii=False)[:160])
_ALLOW_VIP = os.environ.get("NOX_ALLOW_VIP", "") not in ("", "0", "false", "False")

_SHOW_ALL = True

def _unwrap(resp):
    if resp is None:
        return {}
    if isinstance(resp, dict):
        for k in ("data", "result", "payload"):
            if k in resp and isinstance(resp[k], (dict, list)):
                return resp[k]
        if "list" in resp and isinstance(resp["list"], list):
            return {"list": resp["list"]}
        return resp
    return resp
def _as_list(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ("list", "items", "rows", "records", "videos", "data"):
            if isinstance(obj.get(k), list):
                return obj[k]
    return []
def _pic(v):
    if isinstance(v, dict):
        return v.get("url") or v.get("cover") or v.get("image") or v.get("pic") or ""
    return v or ""
def _vod(vid, name, pic="", note=""):
    return {"vod_id": str(vid), "vod_name": str(name or ""),
            "vod_pic": _pic(pic), "vod_content": note}
try:
    import zlib as _zlib
except Exception:
    _zlib = None
def _cap_inflate(data):
    pos = 0
    if len(data) > 2 and (data[0] & 0x0f) == 8 and ((data[0] << 8) | data[1]) % 31 == 0:
        pos = 2
    bitbuf = 0
    bitcnt = 0
    out = bytearray()
    def getbits(n):
        nonlocal pos, bitbuf, bitcnt
        while bitcnt < n:
            bitbuf |= data[pos] << bitcnt
            pos += 1
            bitcnt += 8
        v = bitbuf & ((1 << n) - 1)
        bitbuf >>= n
        bitcnt -= n
        return v
    def build(lengths):
        maxb = max(lengths) if lengths else 0
        cnt = [0] * (maxb + 1)
        for l in lengths:
            if l:
                cnt[l] += 1
        code = 0
        nxt = [0] * (maxb + 2)
        for b in range(1, maxb + 1):
            code = (code + cnt[b - 1]) << 1
            nxt[b] = code
        tab = {}
        for i, l in enumerate(lengths):
            if l:
                tab[(l, nxt[l])] = i
                nxt[l] += 1
        return tab
    def decode(tab):
        nonlocal bitbuf, bitcnt, pos
        code = 0
        length = 0
        while True:
            while bitcnt < 1:
                bitbuf |= data[pos] << bitcnt
                pos += 1
                bitcnt += 8
            code = (code << 1) | (bitbuf & 1)
            bitbuf >>= 1
            bitcnt -= 1
            length += 1
            sym = tab.get((length, code))
            if sym is not None:
                return sym
            if length > 15:
                raise ValueError('bad huffman code')
    LB = [3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258]
    LE = [0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0]
    DB = [1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577]
    DE = [0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13]
    fixed_lit = [8]*144 + [9]*112 + [7]*24 + [8]*8
    fixed_dist = [5]*30
    while True:
        final = getbits(1)
        btype = getbits(2)
        if btype == 0:
            bitbuf = 0
            bitcnt = 0
            ln = data[pos] | (data[pos+1] << 8)
            pos += 2
            pos += 2
            out += data[pos:pos+ln]
            pos += ln
        elif btype in (1, 2):
            if btype == 1:
                lit = build(fixed_lit)
                dist = build(fixed_dist)
            else:
                hlit = getbits(5) + 257
                hdist = getbits(5) + 1
                hclen = getbits(4) + 4
                order = [16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15]
                clen = [0]*19
                for i in range(hclen):
                    clen[order[i]] = getbits(3)
                cl = build(clen)
                lengths = []
                while len(lengths) < hlit + hdist:
                    s = decode(cl)
                    if s < 16:
                        lengths.append(s)
                    elif s == 16:
                        lengths += [lengths[-1]] * (getbits(2) + 3)
                    elif s == 17:
                        lengths += [0] * (getbits(3) + 3)
                    else:
                        lengths += [0] * (getbits(7) + 11)
                lit = build(lengths[:hlit])
                dist = build(lengths[hlit:hlit+hdist])
            while True:
                sym = decode(lit)
                if sym < 256:
                    out.append(sym)
                elif sym == 256:
                    break
                else:
                    sym -= 257
                    length = LB[sym] + getbits(LE[sym])
                    dsym = decode(dist)
                    distance = DB[dsym] + getbits(DE[dsym])
                    src = len(out) - distance
                    for k in range(length):
                        out.append(out[src + k])
        else:
            raise ValueError('bad block type')
        if final:
            break
    return bytes(out)
def _cap_png_rgba(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not png')
    pos = 8
    idat = []
    plte = None
    trns = None
    w = h = bd = ct = inter = 0
    n = len(data)
    while pos + 8 <= n:
        ln = int.from_bytes(data[pos:pos+4], 'big')
        typ = data[pos+4:pos+8]
        body = data[pos+8:pos+8+ln]
        pos += 12 + ln
        if typ == b'IHDR':
            w = int.from_bytes(body[0:4], 'big')
            h = int.from_bytes(body[4:8], 'big')
            bd = body[8]
            ct = body[9]
            inter = body[12]
        elif typ == b'PLTE':
            plte = body
        elif typ == b'tRNS':
            trns = body
        elif typ == b'IDAT':
            idat.append(body)
        elif typ == b'IEND':
            break
    if inter:
        raise ValueError('interlaced png not supported')
    raw = _zlib.decompress(b''.join(idat)) if _zlib else _cap_inflate(b''.join(idat))
    ch = {0:1, 2:3, 3:1, 4:2, 6:4}.get(ct)
    if not ch:
        raise ValueError('bad color type')
    if bd not in (8, 16) and ct != 3:
        raise ValueError('bad bit depth')
    stride = (w * ch * bd + 7) // 8
    fbpp = max(1, ch * bd // 8)
    prev = bytearray(stride)
    rows = []
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p+stride])
        p += stride
        if ft == 1:
            for i in range(fbpp, stride):
                line[i] = (line[i] + line[i-fbpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i-fbpp] if i >= fbpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i-fbpp] if i >= fbpp else 0
                b = prev[i]
                c = prev[i-fbpp] if i >= fbpp else 0
                pp = a + b - c
                pa = abs(pp-a)
                pb = abs(pp-b)
                pc = abs(pp-c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        elif ft != 0:
            raise ValueError('bad filter')
        rows.append(line)
        prev = line
    out = bytearray(w * h * 4)
    if ct == 6 and bd == 8:
        for y in range(h):
            out[y*w*4:(y+1)*w*4] = rows[y]
    elif ct == 2 and bd == 8:
        for y in range(h):
            s = rows[y]
            o = y*w*4
            for i in range(w):
                out[o+i*4] = s[i*3]
                out[o+i*4+1] = s[i*3+1]
                out[o+i*4+2] = s[i*3+2]
                out[o+i*4+3] = 255
    elif ct == 0 and bd == 8:
        for y in range(h):
            s = rows[y]
            o = y*w*4
            for i in range(w):
                g = s[i]
                out[o+i*4] = g
                out[o+i*4+1] = g
                out[o+i*4+2] = g
                out[o+i*4+3] = 255
    elif ct == 3:
        per = 8 // bd
        mask = (1 << bd) - 1
        for y in range(h):
            s = rows[y]
            o = y*w*4
            for i in range(w):
                byte = s[i // per]
                shift = 8 - bd * (i % per) - bd
                idx = (byte >> shift) & mask
                out[o+i*4] = plte[idx*3]
                out[o+i*4+1] = plte[idx*3+1]
                out[o+i*4+2] = plte[idx*3+2]
                out[o+i*4+3] = trns[idx] if (trns and idx < len(trns)) else 255
    else:
        raise ValueError('unsupported png variant')
    return w, h, out
def _cap_rot_size(n, deg):
    s = math.sin(math.pi * deg / 180.0)
    c = math.cos(math.pi * deg / 180.0)
    def rp(x, y):
        return x * c - y * s, x * s + y * c
    pts = [rp(n-1, 0), rp(n-1, n-1), rp(0, n-1)]
    xs = [q[0] for q in pts] + [0.0]
    ys = [q[1] for q in pts] + [0.0]
    W = max(xs) - min(xs) + 1
    H = max(ys) - min(ys) + 1
    if W - math.floor(W) > 0.1:
        W += 1
    if H - math.floor(H) > 0.1:
        H += 1
    return int(W), int(H)
def _cap_samples(size, step):
    pts = []
    for j in range(0, size, step):
        for i in range(0, size, step):
            pts.append((i, j, j * size + i))
    return pts
def _cap_resid(theta, size, base, thumb, pts, near=False):
    w, h = _cap_rot_size(size, theta)
    cX = w / 2.0
    cY = h / 2.0
    fx = (w - size) / 2.0
    fy = (h - size) / 2.0
    ang = math.radians(theta)
    c = math.cos(ang)
    s = math.sin(ang)
    dxo = max(0, min(((w - size) // 2) + 1, w - size))
    dyo = max(0, min(((h - size) // 2) + 1, h - size))
    tot = 0.0
    cnt = 0
    for (i, j, idx) in pts:
        if thumb[idx*4+3] <= 128:
            continue
        dxf = dxo + i + 0.5
        dyf = dyo + j + 0.5
        ux = c*(dxf-cX) - s*(dyf-cY) + cX - fx - 0.5
        uy = s*(dxf-cX) + c*(dyf-cY) + cY - fy - 0.5
        x0 = int(math.floor(ux))
        y0 = int(math.floor(uy))
        if x0 < 0 or y0 < 0 or x0 + 1 >= size or y0 + 1 >= size:
            continue
        if near:
            dx = ux - (size / 2.0 - 0.5)
            dy = uy - (size / 2.0 - 0.5)
            if dx*dx + dy*dy > 72.0*72.0:
                continue
        fxw = ux - x0
        fyw = uy - y0
        o = (y0 * size + x0) * 3
        o2 = o + size * 3
        w00 = (1-fxw) * (1-fyw)
        w01 = fxw * (1-fyw)
        w10 = (1-fxw) * fyw
        w11 = fxw * fyw
        k = idx * 4
        for ch in range(3):
            v = base[o+ch]*w00 + base[o+3+ch]*w01 + base[o2+ch]*w10 + base[o2+3+ch]*w11
            tot += abs(v - thumb[k+ch])
            cnt += 1
    return (tot / cnt) if cnt else 1e9
def _cap_solve_angle(master_b64, thumb_b64, verbose=False):
    def dec(b):
        if isinstance(b, (bytes, bytearray)):
            return _cap_png_rgba(b)
        s = b.split(',', 1)[-1] if ',' in b else b
        return _cap_png_rgba(base64.b64decode(s + '=' * ((4 - len(s) % 4) % 4)))
    mw, mh, mp = dec(master_b64)
    tw, th, tp = dec(thumb_b64)
    size = tw
    off = (mw - size) // 2
    base = [0.0] * (size * size * 3)
    for j in range(size):
        srow = (off + j) * mw * 4
        drow = j * size * 3
        for i in range(size):
            k = srow + (off + i) * 4
            o = drow + i * 3
            base[o] = mp[k]
            base[o+1] = mp[k+1]
            base[o+2] = mp[k+2]
    coarse = _cap_samples(size, max(1, size // 14))
    fine = _cap_samples(size, max(1, size // 50))
    res = []
    for th in range(0, 360):
        r = _cap_resid(th, size, base, tp, coarse)
        res.append((r, th))
    res.sort()
    if verbose:
        for r, th in res[:5]:
            print('   coarse theta=%3d res=%.3f' % (th, r))
    cands = sorted(set([th for _, th in res[:8]] + [max(0, th-1) for _, th in res[:4]] + [min(359, th+1) for _, th in res[:4]]))
    res2 = []
    for th in cands:
        r = _cap_resid(th, size, base, tp, fine)
        res2.append((r, th))
    res2.sort()
    if verbose:
        for r, th in res2[:5]:
            print('   fine   theta=%3d res=%.3f' % (th, r))
    best = res2[0]
    if len(res2) > 1 and res2[1][0] <= best[0] * 1.15:
        full = _cap_samples(size, 1)
        res3 = sorted((_cap_resid(th, size, base, tp, full, near=True), th) for th in [best[1], res2[1][1]])
        best = res3[0]
        if verbose:
            print('   full   theta=%3d res=%.3f' % (best[1], best[0]))
    return int(best[1]), float(best[0])
def _cap_human_track(dx, n=30, y=40.0, seed=1, x0=0.0, t0=1700000000000, jit=1.5, span=700):
    rng = random.Random(seed)
    pts = []
    for i in range(n):
        f = i / float(n - 1)
        e = 1 - pow(1 - f, 2.2)
        x = x0 + dx * e
        yy = y + rng.uniform(-jit, jit)
        tt = t0 + int(span * f) + rng.randint(-6, 6)
        pts.append({'x': round(x, 2), 'y': round(yy, 2), 't': tt})
    return pts
def _cap_rand_name():
    return 'nox' + ''.join(random.choice('abcdefghijkmnpqrstuvwxyz23456789') for _ in range(9))
def _cap_rand_pwd():
    return 'Nx' + ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(12))
def _auto_register():
    for attempt in range(3):
        try:
            rr = CLIENT.call("GET", "/api/captcha/rotate")
            d = (rr or {}).get("data") or {}
            if not d.get("master_image"):
                time.sleep(8)
                continue
            theta, res = _cap_solve_angle(d.get("master_image"), d.get("thumb_image"))
            if theta is None:
                time.sleep(3)
                continue
            cid = d.get("id")
            name = _cap_rand_name()
            pwd = _cap_rand_pwd()
            track = _cap_human_track(float(theta), n=30, seed=random.randint(1, 999999))
            body = {"name": name, "password": pwd, "password_confirmation": pwd,
                    "captcha_id": cid, "captcha_angle": int(theta), "captcha_track": track}
            if _INVITE_CODE:
                body["invite_code"] = _INVITE_CODE
            r = CLIENT.call("POST", "/api/auth/register", body=json.dumps(body, separators=(",", ":")))
            tok = ((r or {}).get("data") or {}).get("access_token") or ""
            if tok:
                _log("自动注册成功 用户=%s (仅本次会话有效, VIP 6h)" % name)
                return tok
        except Exception as e:
            msg = str(e)
            if "已过期" in msg:
                global _AUTO_ERR
                _AUTO_ERR = "服务端拒绝新注册(新号数量/频率限制)"
                _log("服务端拒绝新注册(新号数量/频率限制), 本次不再重试")
                return ""
            _log("自动注册尝试失败: %s" % msg[:100])
            time.sleep(20 if ("429" in msg or "频繁" in msg) else 3)
    return ""
def _token_uid(tok):
    try:
        p = str(tok).split(".")[1]
        p += "=" * ((4 - len(p) % 4) % 4)
        d = json.loads(base64.urlsafe_b64decode(p.encode("ascii")).decode("utf-8", "replace"))
        return int(d.get("uid") or 0)
    except Exception:
        return 0
def _vip_left_hours(exp):
    try:
        t = time.strptime(str(exp), "%Y-%m-%d %H:%M:%S")
        return (time.mktime(t) - time.time()) / 3600.0
    except Exception:
        return 99.0
def _ensure_vip(force=False):
    global _VIP_LAST_CLAIM
    if not ACCESS_TOKEN:
        return False
    if not _AUTO_VIP:
        return False
    try:
        now = time.time()
        if now - _VIP_LAST_CLAIM < _VIP_MIN_INTERVAL:
            return False
        st = _unwrap(CLIENT.call("GET", "/api/vip/status")) or {}
        left = _vip_left_hours(st.get("expires_at"))
        if not force and st.get("is_vip") and left > _VIP_LOW_HOURS:
            return False
        ck = _unwrap(CLIENT.call("GET", "/api/vip/reward/check")) or {}
        if not ck.get("can_get_reward"):
            return False
        pid = 0
        try:
            ad = _unwrap(CLIENT.call("GET", "/api/ad-placements")) or {}
            for x in (ad.get("placements") or []):
                if x.get("enabled") and x.get("ad_type") == "reward":
                    pid = int(x.get("id") or 0)
                    break
        except Exception:
            pid = 0
        if not pid:
            return False
        uid = _token_uid(ACCESS_TOKEN)
        if not uid:
            return False
        body = json.dumps({"user_id": str(uid), "placement_id": pid}, separators=(",", ":"))
        r = CLIENT.call("POST", "/api/vv/callback", body=body)
        _VIP_LAST_CLAIM = time.time()
        _log("VIP 奖励领取: %s" % json.dumps(r, ensure_ascii=False)[:120])
        return True
    except Exception as e:
        _log("VIP 续期跳过: %s" % str(e)[:100])
        return False
def _login_pool():
    global ACCESS_TOKEN, _ACCT_IDX, _CUR_ACCOUNT
    for i in range(len(_BUILTIN_ACCOUNTS)):
        nm, pw = _BUILTIN_ACCOUNTS[i]
        try:
            tok = _login(nm, pw)
            ACCESS_TOKEN = tok
            _ACCT_IDX = i
            _CUR_ACCOUNT = nm
            _log("内置账号登录成功: %s" % nm)
            try:
                _ensure_vip()
            except Exception as e:
                _log("内置账号续 VIP 异常: %s" % str(e)[:80])
            return tok
        except Exception as e:
            _log("内置账号 %s 不可用: %s" % (nm, str(e)[:80]))
    return ""
def _rotate_account():
    global ACCESS_TOKEN, _ACCT_IDX, _CUR_ACCOUNT
    if not _BUILTIN_ACCOUNTS:
        return False
    for _ in range(len(_BUILTIN_ACCOUNTS)):
        _ACCT_IDX = (_ACCT_IDX + 1) % len(_BUILTIN_ACCOUNTS)
        nm, pw = _BUILTIN_ACCOUNTS[_ACCT_IDX]
        try:
            ACCESS_TOKEN = _login(nm, pw)
            _CUR_ACCOUNT = nm
            _log("换用内置账号: %s" % nm)
            try:
                _ensure_vip(force=True)
            except Exception:
                pass
            return True
        except Exception as e:
            _log("内置账号 %s 不可用: %s" % (nm, str(e)[:80]))
    return False
def _ensure_account():
    global ACCESS_TOKEN, _AUTO_DONE
    if ACCESS_TOKEN or not _AUTO_REGISTER or _AUTO_DONE:
        return ACCESS_TOKEN
    _AUTO_DONE = True
    try:
        ACCESS_TOKEN = _auto_register()
        if ACCESS_TOKEN:
            _log("自动注册成功, token 已获取")
        else:
            _log("自动注册未成功(服务端限制新注册数量); 本次按游客模式运行。"
                 "要稳定看 4K, 请在 ext 里配 name/password(登录不占注册额度)")
    except Exception as e:
        _log("自动注册失败: %s" % e)
    return ACCESS_TOKEN
def _norm_ext(extend):
    if not isinstance(extend, str):
        return extend
    s = extend.strip()
    if not s:
        return extend
    if "|" in s and not s.startswith("{"):
        s = s.rsplit("|", 1)[-1].strip()
    if s.startswith("{"):
        try:
            d = json.loads(s)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return extend
def _do_init(base=None, extend=None):
    global RELAY_BASE, ACCESS_TOKEN, _SHOW_ALL, _AUTO_REGISTER, _AUTO_DONE, _INVITE_CODE, _DM_ENABLED, _DM_LIMIT, _AUTO_VIP
    extend = _norm_ext(extend)
    if base:
        RELAY_BASE = str(base).rstrip("/")
    elif isinstance(extend, dict):
        for k in ("base", "base_url", "baseUrl", "host", "url"):
            if extend.get(k):
                RELAY_BASE = str(extend[k]).rstrip("/")
                break
    elif isinstance(extend, str):
        s = extend.strip()
        if s.startswith("http"):
            RELAY_BASE = s.rstrip("/")
    if isinstance(extend, dict):
        tok = extend.get("token") or extend.get("access_token") or ""
        if tok:
            ACCESS_TOKEN = str(tok).strip()
            try:
                _ensure_vip()
            except Exception as e:
                _log("VIP 续期异常: %s" % str(e)[:80])
        else:
            nm = extend.get("name") or extend.get("username") or ""
            pw = extend.get("password") or ""
            if nm and pw:
                try:
                    ACCESS_TOKEN = _login(nm, pw)
                    _log("登录成功, token 已获取")
                    try:
                        _ensure_vip()
                    except Exception as e:
                        _log("VIP 续期异常: %s" % str(e)[:80])
                except Exception as e:
                    _log("登录失败: %s" % e)
    if not ACCESS_TOKEN and _BUILTIN_ACCOUNTS:
        try:
            if _login_pool():
                _log("已用内置账号 %s 登录" % _CUR_ACCOUNT)
        except Exception as e:
            _log("内置账号池失败: %s" % str(e)[:100])
    if isinstance(extend, dict):
        for k in ("only_free", "free_only", "hide_locked"):
            v = extend.get(k)
            if v is True or str(v).lower() in ("1", "true", "yes", "on"):
                _SHOW_ALL = False
        for k in ("allow_vip", "show_all_lines", "all_lines", "show_vip"):
            v = extend.get(k)
            if v is not None:
                _SHOW_ALL = bool(v is True or str(v).lower() in ("1", "true", "yes", "on"))
                break
        for k in ("invite_code", "invite", "invitation_code"):
            v = extend.get(k)
            if v:
                _INVITE_CODE = str(v).strip()
                break
        for k in ("danmaku_limit", "dm_limit", "danmaku_max"):
            v = extend.get(k)
            if v is not None:
                try:
                    _DM_LIMIT = int(v)
                except Exception:
                    pass
                break
        for k in ("danmaku", "danmu", "danmaku_enabled"):
            v = extend.get(k)
            if v is not None:
                _DM_ENABLED = bool(v is True or str(v).lower() in ("1", "true", "yes", "on"))
                break
        for k in ("auto_vip", "autovip", "vip_renew"):
            v = extend.get(k)
            if v is not None:
                _AUTO_VIP = bool(v is True or str(v).lower() in ("1", "true", "yes", "on"))
                break
        for k in ("auto_register", "autoreg", "auto_reg"):
            v = extend.get(k)
            if v is not None:
                _AUTO_REGISTER = bool(v is True or str(v).lower() in ("1", "true", "yes", "on"))
                break
    if not RELAY_BASE:
        load_config(verbose=True)
        if not RELAY_BASE:
            discover_base(verbose=True)
    if RELAY_BASE:
        CLIENT.base = RELAY_BASE.rstrip("/")
        CLIENT.device_id = DEVICE_ID
        try:
            CLIENT.handshake()
            _log("握手成功 base=%s" % CLIENT.base)
        except Exception as e:
            _log("握手未通过(不影响源加载): %s" % e)
    return True
def init(app=None, base=None):
    return _do_init(base=base)
def _qs(path, **params):
    q = urllib.parse.urlencode([(k, v) for k, v in params.items()
                                if v not in (None, "")])
    return path + ("?" + q if q else "")
def _vod_item(v):
    vid = v.get("vod_id") or v.get("id") or v.get("video_id")
    name = v.get("vod_name") or v.get("name") or v.get("title")
    pic = (v.get("image_url") or v.get("vod_pic") or v.get("slide_image_url")
           or v.get("pic") or v.get("cover"))
    note = v.get("vod_remarks") or v.get("remarks") or ""
    desc = v.get("vod_blurb") or v.get("vod_content") or ""
    return {"vod_id": str(vid), "vod_name": str(name or ""),
            "vod_pic": _pic(pic), "vod_content": str(desc),
            "vod_remarks": str(note)}
_FILTER_KEYS = (("areas", "地区"), ("classes", "类型"), ("years", "年份"))

def _tv_filters(fl):
    out = {}
    if not isinstance(fl, dict):
        return out
    for k, label in _FILTER_KEYS:
        vals = fl.get(k)
        if not isinstance(vals, list) or not vals:
            continue
        items = []
        for v in vals:
            if v in (None, ""):
                continue
            items.append({"n": str(v), "v": str(v)})
        if items:
            out[label] = items
    return out
def homeContent(filter=None):
    cats = []
    filters = {}
    try:
        r = CLIENT.call("GET", "/api/categories")
        for c in _as_list(_unwrap(r)):
            if not isinstance(c, dict):
                continue
            tid = c.get("type_id") or c.get("id")
            tname = c.get("type_name") or c.get("name") or ""
            if tid in (None, ""):
                continue
            tid = str(tid)
            cats.append({"type_id": tid, "type_name": str(tname)})
            tf = _tv_filters(c.get("filters") or {})
            if tf:
                filters[tid] = tf
    except Exception as e:
        _log("homeContent 取分类失败: %s" % e)
    if not cats:
        cats = [{"type_id": "1", "type_name": "电视剧"}]
    out = {"class": cats}
    if filters:
        out["filters"] = filters
    try:
        out["list"] = _home_video()
    except Exception:
        out["list"] = []
    return out
def _home_video():
    try:
        r = CLIENT.call("GET", _qs("/api/recommend/for-you", page=1, limit=30))
        return [_vod_item(v) for v in _as_list(_unwrap(r)) if isinstance(v, dict)]
    except Exception as e:
        _log("homeVideoContent 失败: %s" % e)
        return []
def homeVideoContent():
    return {"list": _home_video()}
_EXTEND_TO_QUERY = {"地区": "areas", "类型": "classes", "年份": "years",
                    "areas": "areas", "classes": "classes", "years": "years"}
def _extend_query(extend):
    q = {}
    if not isinstance(extend, dict):
        return q
    for k, v in extend.items():
        if v in (None, ""):
            continue
        key = _EXTEND_TO_QUERY.get(str(k))
        if key:
            q[key] = str(v)
    return q
def categoryContent(tid, pg="1", filter=None, extend=None):
    try:
        params = {"type": tid, "page": pg, "limit": 30}
        params.update(_extend_query(extend))
        r = CLIENT.call("GET", _qs("/api/category", **params))
        d = _unwrap(r)
        vods = [_vod_item(v) for v in _as_list(d) if isinstance(v, dict)]
        out = {"list": vods, "page": str(pg)}
        if isinstance(d, dict):
            for k in ("total", "total_count", "count", "pagecount", "pages"):
                if d.get(k) is not None:
                    out["pagecount"] = d[k]
                    break
        return out
    except Exception:
        return {"list": [], "page": str(pg)}
def detailContent(ids):
    global _DM_BASE
    _ensure_account()
    vid = ids[0] if isinstance(ids, list) else ids
    try:
        r = CLIENT.call("GET", "/api/videos/%s" % vid)
        d = _unwrap(r)
        if not isinstance(d, dict):
            d = {}
        try:
            _DM_BASE = str(d.get("danmaku_api_base") or _DM_BASE)
        except Exception:
            pass
        try:
            _DM_BY_EP.clear()
            page_by_idx = {}
            for ss in (d.get("play_sources") or []):
                for idx, e2 in enumerate(ss.get("episodes") or []):
                    u2 = e2.get("url") or ""
                    if not u2.startswith("http"):
                        continue
                    low = u2.lower()
                    is_plat = any(p in low for p in _DM_PLATFORMS)
                    cur = page_by_idx.get(idx)
                    if cur is None or (is_plat and not cur[1]):
                        page_by_idx[idx] = (u2, is_plat)
            for ss in (d.get("play_sources") or []):
                for idx, e2 in enumerate(ss.get("episodes") or []):
                    u2 = e2.get("url") or ""
                    if not u2.startswith("http"):
                        ref2 = page_by_idx.get(idx)
                        if ref2:
                            _DM_BY_EP[u2] = ref2[0]
        except Exception:
            pass
        try:
            _dm_prefetch()
        except Exception:
            pass
        vod = {
            "vod_id": str(vid),
            "vod_name": str(d.get("vod_name") or ""),
            "vod_pic": _pic(d.get("vod_pic")),
            "vod_content": str(d.get("vod_blurb") or ""),
            "vod_remarks": str(d.get("vod_remarks") or ""),
            "vod_year": str(d.get("vod_year") or ""),
            "vod_area": str(d.get("vod_area") or ""),
            "vod_class": str(d.get("vod_class") or ""),
            "vod_actor": str(d.get("vod_actor") or ""),
            "vod_director": str(d.get("vod_director") or ""),
        }
        allow_vip = bool(_ALLOW_VIP) or bool(_SHOW_ALL) or bool(ACCESS_TOKEN)
        rows = []
        for s in (d.get("play_sources") or []):
            if not isinstance(s, dict):
                continue
            code = s.get("source_code") or ""
            eps = [e for e in (s.get("episodes") or []) if isinstance(e, dict) and e.get("url")]
            if not code or not eps:
                continue
            if s.get("is_disabled"):
                continue
            level = str(s.get("access_level") or "free").lower()
            if not allow_vip and level != "free":
                continue
            if level != "free":
                if ACCESS_TOKEN:
                    code_show = "%s[%s]" % (s.get("source_name") or code, level)
                else:
                    code_show = "%s[%s]" % (s.get("source_name") or code,
                                           "需登录" if level == "login" else "VIP")
            else:
                code_show = s.get("source_name") or code
            flag = str(code_show)
            rows.append((flag,
                         "#".join("%s$%s" % (e.get("name") or "", e.get("url") or "")
                                  for e in eps),
                         str(code)))
        rows.sort(key=lambda r: 0 if "4K" in r[0].upper() else 1)
        froms = [r[0] for r in rows]
        urls = [r[1] for r in rows]
        src_by_flag = dict((r[0], r[2]) for r in rows)
        if froms:
            vod["vod_play_from"] = "$$$".join(froms)
            vod["vod_play_url"] = "$$$".join(urls)
            _SRC_BY_FLAG.update(src_by_flag)
        return {"list": [vod]}
    except Exception:
        return {"list": []}
def searchContent(key, quick="", pg="1"):
    try:
        r = CLIENT.call("GET", _qs("/api/search", keyword=key, page=pg))
        return {"list": [_vod_item(v) for v in _as_list(_unwrap(r)) if isinstance(v, dict)],
                "page": str(pg)}
    except Exception:
        return {"list": [], "page": str(pg)}
_VIDEO_EXT = (".m3u8", ".mp4", ".ts", ".mkv", ".flv", ".avi", ".mov", ".webm")

def _looks_playable(url):
    if not url or not isinstance(url, str):
        return False
    low = url.lower()
    head = low.split("?")[0].split("#")[0]
    if head.endswith(".html") or head.endswith(".htm"):
        return False
    return True
def _probe_media(url, headers=None, timeout=12, uas=None):
    uas = list(uas or [NOX_UA, "okhttp/4.9.0"])
    last_err = ""
    for ua in uas:
        h = dict(headers or {})
        h["User-Agent"] = ua
        try:
            if _SESSION is not None:
                r = _SESSION.get(url, headers=h, timeout=timeout, stream=True)
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                head = r.raw.read(64, decode_content=False) or b""
                try:
                    r.close()
                except Exception:
                    pass
            else:
                import urllib.request
                req = urllib.request.Request(url, headers=h)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    ct = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                    head = resp.read(64)
        except Exception as e:
            last_err = str(e)[:120]
            continue
        ok, ct2 = _probe_media_head(ct, head)
        if ok:
            return True, ct2, ua
    if last_err:
        _log("探测媒体失败: %s" % last_err)
    return False, "", ""
def _probe_media_head(ct, head):
    if ct.startswith("video/") or ct in ("application/vnd.apple.mpegurl",
                                         "application/x-mpegurl", "application/octet-stream"):
        return True, ct
    if head[:4] == b"ftyp":
        return True, ct or "video/mp4"
    if head[:1] == b"\x47":
        return True, ct or "video/mp2t"
    if head[:7] == b"#EXTM3U":
        return True, ct or "application/vnd.apple.mpegurl"
    if head[:5].lower() == b"<html" or ct.startswith("text/html"):
        return False, ct or "text/html"
    return False, ct
def _fetch_danmaku(url, timeout=12, limit=0):
    """取一集弹幕, 返回 rows: [{t:秒, mode:1滚动/4底部/5顶部, color:#RRGGBB, text:文本}]"""
    if not url or not _DM_BASE or not _DM_ENABLED:
        return []
    if not limit:
        limit = _DM_LIMIT
    if limit <= 0:
        return []
    cached = _DM_CACHE.get(url)
    if cached is not None:
        return cached
    try:
        import urllib.request
        full = _DM_BASE + urllib.parse.quote(url, safe="")
        req = urllib.request.Request(full, headers={"User-Agent": NOX_UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(2000000)
        obj = json.loads(raw.decode("utf-8", "replace"))
        items = obj.get("danmuku") or obj.get("danmaku") or []
        out = []
        for it in items:
            try:
                t = float(it[0])
                pos = str(it[1] or "")
                color = str(it[2] or "#FFFFFF")
                text = str(it[4] if len(it) > 4 else "")
                mode = 5 if pos == "top" else (4 if pos == "bottom" else 1)
                if text:
                    out.append({"t": t, "text": text, "color": color, "mode": mode})
            except Exception:
                continue
        if len(out) > limit:
            step = len(out) / float(limit)
            out = [out[int(i * step)] for i in range(limit)]
        _DM_CACHE[url] = out
        return out
    except Exception as e:
        _log("弹幕获取失败: %s" % str(e)[:90])
        return []

def _dm_ref_for(ep, direct):
    if isinstance(ep, str) and ep.startswith("http"):
        return ep
    try:
        ref = _DM_BY_EP.get(ep)
    except Exception:
        ref = None
    if ref:
        return ref
    return direct
_DM_SRV = None
_DM_PORT = 0
_DM_XML = {}
_DM_SEQ = [0]


def _dm_color_int(c):
    s = str(c or "").strip().lstrip("#")
    try:
        v = int(s, 16)
    except Exception:
        return 16777215
    if v < 0 or v > 16777215:
        return 16777215
    return v


def _dm_xml(rows):
    """B 站风格 XML: p=秒,模式,字号,颜色,... (第一个字段是秒, 写成毫秒会全落到片尾外)"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<i>"]
    for r in rows or []:
        try:
            t = float(r.get("t") or 0)
            m = int(r.get("mode") or 1)
            if m not in (1, 4, 5):
                m = 1
            c = _dm_color_int(r.get("color"))
            txt = str(r.get("text") or "")
            if not txt:
                continue
            out.append('<d p="%.2f,%d,25,%d,0,0,0,0">%s</d>'
                       % (t, m, c, _html.escape(txt, quote=False)))
        except Exception:
            continue
    out.append("</i>")
    return "".join(out)


class _DMHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Max-Age", "86400")
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.close_connection = True

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/xml; charset=utf-8")
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.close_connection = True

    def do_GET(self):
        rows = []
        try:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            tok = (qs.get("t") or [""])[0]
            rows = _DM_XML.get(tok) or []
        except Exception:
            rows = []
        body = _dm_xml(rows).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/xml; charset=utf-8")
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass
        self.close_connection = True


def _dm_start_server():
    global _DM_SRV, _DM_PORT
    if _DM_SRV is not None:
        return _DM_PORT
    for port in (9981, 9982, 9983, 0):
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _DMHandler)
        except Exception:
            continue
        try:
            srv.daemon_threads = True
        except Exception:
            pass
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        _DM_SRV = srv
        try:
            _DM_PORT = srv.server_address[1]
        except Exception:
            _DM_PORT = port
        _log("弹幕本机路由: http://127.0.0.1:%d/dm" % _DM_PORT)
        return _DM_PORT
    return 0


def _dm_payload(ep, direct):
    """playerContent 的 danmaku 字段: [{name,url}], url 指向本机 XML 弹幕路由"""
    ref = _dm_ref_for(ep, direct)
    rows = _fetch_danmaku(ref)
    if not rows:
        return {}
    port = _dm_start_server()
    if not port:
        return {}
    _DM_SEQ[0] += 1
    tok = "t%d_%d" % (int(time.time()), _DM_SEQ[0])
    _DM_XML[tok] = rows
    while len(_DM_XML) > 24:
        _DM_XML.pop(list(_DM_XML.keys())[0], None)
    q = urllib.parse.urlencode({"t": tok, "fmt": "xml",
                                "_n": "%d%04x" % (int(time.time() * 1000),
                                                 random.randint(0, 0xffff))})
    url = "http://127.0.0.1:%d/dm?%s" % (port, q)
    return {"danmaku": [{"name": "追忆影视弹幕", "url": url}]}


def _dm_prefetch():
    """详情阶段后台预热第 1 集弹幕, 让点播放时秒回"""
    try:
        for v in list(_DM_BY_EP.values()):
            if v:
                threading.Thread(target=_fetch_danmaku, args=(v,), daemon=True).start()
                return
    except Exception:
        pass


def _play(src, ep, _retry=0):
    _ensure_account()
    try:
        body = json.dumps({"source_code": src, "url": ep}, separators=(",", ":"))
        r = CLIENT.call("POST", "/api/videos/parse-url", body=body)
        d = _unwrap(r)
        if isinstance(d, dict):
            url = d.get("parsed_url") or d.get("play_url")
            if url:
                hdr = d.get("headers")
                hdr = dict(hdr) if isinstance(hdr, dict) else {}
                if _SESSION is not None:
                    hdr.setdefault("User-Agent", _SESSION.headers.get("User-Agent", ""))
                if not _looks_playable(url):
                    _log("线路 %s 解析结果是网页地址, 需外部解析: %s" % (src, url[:100]))
                    return {"parse": 1, "url": url, "header": hdr}
                ok, ct, ua = _probe_media(url, hdr)
                if not ok:
                    _log("线路 %s 直链探测未确认 (ct=%s), 仍按服务端签发地址返回: %s"
                         % (src, ct, url[:90]))
                    out = {"parse": 0, "url": url, "header": hdr}
                    out.update(_dm_payload(ep, url))
                    return out
                if ua:
                    hdr["User-Agent"] = ua
                if ct and "mpegurl" not in ct:
                    hdr.setdefault("User-Agent", NOX_UA)
                out = {"parse": 0, "url": url, "header": hdr}
                out.update(_dm_payload(ep, url))
                return out
            _log("该线路未解析出直链: %s" % json.dumps(d, ensure_ascii=False)[:160])
    except Exception as e:
        s = str(e)
        _log("playerContent 失败: %s" % s[:160])
        if "http 500" in s and _retry == 0:
            try:
                time.sleep(1.5)
                return _play(src, ep, 1)
            except Exception:
                pass
        if "403" in s or "401" in s or "需要登录" in s or "VIP" in s:
            if _retry == 0 and _rotate_account():
                try:
                    return _play(src, ep, 1)
                except Exception:
                    pass
            reason = ""
            mm = re.search(r'"(?:msg|message)":"([^"]+)"', s)
            if mm:
                reason = mm.group(1)
            msg = "该线路需要登录后才能观看(服务端: %s)" % (reason or "需要登录或VIP")
            if not ACCESS_TOKEN:
                msg += "; 源已自动注册但被拒(%s)" % (_AUTO_ERR or "未登录")
            msg += "; 请在影视仓站点 ext 里配置账号 " + chr(34) + "name" + chr(34) + "/" + chr(34) + "password" + chr(34) + " 或 " + chr(34) + "token" + chr(34)
            return {"parse": 0, "url": "", "header": {}, "error": msg, "msg": msg}
        msg = "解析失败: %s" % s[:120]
        return {"parse": 0, "url": "", "header": {}, "error": msg, "msg": msg}
    msg = "服务端未返回直链"
    return {"parse": 0, "url": "", "header": {}, "error": msg, "msg": msg}
def playerContent(quan, flag, id):
    src, ep = _split_flag_id(flag, id)
    src = _SRC_BY_FLAG.get(src, _SRC_BY_FLAG.get(_strip_level(src), src))
    return _play(src, ep)
def _strip_level(flag):
    if isinstance(flag, str):
        return re.sub(r"\[(login|vip)\]$", "", flag)
    return flag
def _split_flag_id(flag, id):
    def looks_ep(x):
        if not isinstance(x, str):
            return False
        return bool(re.search(r"(^NBY-|^lnay-|^Ace_Net-|^ZY-|^JP-|^yqs-|^zygz-|^yzx-|\|)", x)) or \
            bool(re.match(r"^[0-9a-f]{16,}$", x))
    if looks_ep(flag) and looks_ep(id):
        if flag in _SRC_BY_FLAG:
            return flag, id
        return id, flag
    if looks_ep(flag) and not looks_ep(id):
        return id, flag
    return flag, id
def isVideoFormat(url):
    return bool(url) and bool(re.search(r"\.(m3u8|mp4|flv|mkv|ts)(?:\?|$)", url, re.I))
def manualVideoCheck():
    return True
def destroy():
    global _DM_SRV, _DM_PORT
    srv = _DM_SRV
    _DM_SRV = None
    _DM_PORT = 0
    try:
        _DM_XML.clear()
    except Exception:
        pass
    if srv is not None:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
class Spider(_BaseSpider):
    def getName(self):
        return "追忆影视"
    def init(self, extend=""):
        try:
            _do_init(extend=extend)
        except Exception as e:
            _log("init 失败: %s" % e)
    def isVideoFormat(self, url):
        return isVideoFormat(url)
    def manualVideoCheck(self):
        return True
    def homeContent(self, filter=False):
        return homeContent(filter)
    def homeVideoContent(self):
        return homeVideoContent()
    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return categoryContent(tid, pg, filter, extend)
    def detailContent(self, ids):
        return detailContent(ids)
    def searchContent(self, key, quick=False, pg="1"):
        return searchContent(key, quick, pg)
    def playerContent(self, flag, id, vipFlags=None):
        src, ep = _split_flag_id(flag, id)
        src = _SRC_BY_FLAG.get(src, _SRC_BY_FLAG.get(_strip_level(src), src))
        return _play(src, ep)
    def localProxy(self, param):
        return None
    def destroy(self):
        try:
            destroy()
        except Exception:
            pass
if __name__ == "__main__":

    key = os.urandom(32)
    pt = b"hello nox"
    blob = aes_gcm_encrypt(key, pt)
    assert aes_gcm_decrypt(key, blob) == pt
    print("[self-test] AES-256-GCM round-trip OK, blob len", len(blob))
    _k = bytes.fromhex("00000000000000000000000000000000")
    _iv = bytes.fromhex("000000000000000000000000")
    _p = bytes.fromhex("00000000000000000000000000000000")
    _b = aes_gcm_encrypt(_k, _p, iv=_iv)
    assert _b[:12].hex() == "000000000000000000000000", _b.hex()
    assert _b[12:28].hex() == "0388dace60b6a392f328c2b971b2fe78", _b.hex()
    assert _b[-16:].hex() == "ab6e47d42cec13bdf53a67b21257bddf", _b.hex()
    _w, _nr = _expand_key(bytes.fromhex(
        "603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4"))
    assert _aes_encrypt_block(bytes.fromhex("6bc1bee22e409f96e93d7e117393172a"),
                               _w, _nr).hex() == "f3eed1bdb5d2a03c064b5a7e3db181f8"
    print("[self-test] NIST GCM/AES KAT OK")
    ct = rsa_oaep_encrypt(os.urandom(32))
    print("[self-test] RSA-OAEP OK, ciphertext len", len(ct))
    print("[self-test] RSA modulus bits:", _RSA_N.bit_length(), "e =", _RSA_E, "candidates:", len(_RSA_KEYS))
    for u in CONFIG_MIRRORS:
        t = _http_get(u)
        print("[self-test] mirror", u, "->", (len(t) if t else "FAIL"))
    if "--selftest" in sys.argv:
        selftest()
    if "--cr-sweep" in sys.argv:
        modes = ["hmac_device_id", "hmac_temp_key", "hmac_challenge_device",
                 "hmac_challenge_temp_key", "sha_challenge_device",
                 "sha_device_challenge", "hmac_device_id_temp_key",
                 "hmac_temp_key_device", "hmac_signature_challenge"]
        cl = NoXClient()
        for m in modes:
            ch = cl.fetch_challenge()
            try:
                cfg = cl.handshake(challenge=ch,
                                   challenge_response=make_challenge_response(
                                       os.urandom(32), "x", ch, cl.device_id, mode=m))
                print("[cr-sweep]", m, "=> SUCCESS", cfg)
                break
            except Exception as e:
                print("[cr-sweep]", m, "=>", e)
