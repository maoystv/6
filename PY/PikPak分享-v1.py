import hashlib
import json
import re
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getCache(self, key):
            return None
        def setCache(self, key, value):
            pass

_CLIENT_ID = "YNxT9w7GMdWvEOKa"
_VERSION = "1.53.2"
_PACKAGE = "com.pikcloud.pikpak"
_ALGOS = ["SOP04dGzk0TNO7t7t9ekDbAmx+eq0OI1ovEx",
          "nVBjhYiND4hZ2NCGyV5beamIr7k6ifAsAbl",
          "Ddjpt5B/Cit6EDq2a6cXgxY9lkEIOw4yC1GDF28KrA",
          "VVCogcmSNIVvgV6U+AochorydiSymi68YVNGiz",
          "u5ujk5sM62gpJOsB/1Gu/zsfgfZO",
          "dXYIiBOAHZgzSruaQ2Nhrqc2im",
          "z5jUTBSIpBN9g4qSJGlidNAutX6",
          "KJE2oveZ34du/g1tiimm"]
_VIDEO_EXT = (".mp4", ".mkv", ".avi", ".mov", ".ts", ".m2ts", ".wmv",
              ".flv", ".rmvb", ".webm", ".m4v")

class Spider(_BaseSpider):
    def getName(self):
        return "PikPak分享"

    def getDependence(self):
        return []

    def init(self, extend=""):
        ext = str(extend or "").strip()
        self.share_id = ""
        self.pass_code = ""
        m = re.search(r"/s/([A-Za-z0-9_\-]+)", ext)
        if m:
            self.share_id = m.group(1)
            pm = re.search(r"[?&](?:pwd|pass_code|password)=([^&]+)", ext)
            if pm:
                self.pass_code = urllib.parse.unquote(pm.group(1))
        elif ext:
            parts = ext.split("$$$", 1)
            self.share_id = parts[0].strip()
            if len(parts) > 1:
                self.pass_code = parts[1].strip()
        self.device = hashlib.md5(
            (self.share_id + "pikpak").encode()).hexdigest()
        self.token = ""
        self.pass_token = ""
        self._ua = self._build_ua()

    def _build_ua(self):
        sha = hashlib.sha1(
            (self.device + _PACKAGE + "1appkey").encode()).hexdigest()
        sign = "div101." + self.device + hashlib.md5(
            sha.encode()).hexdigest()
        return ("ANDROID-%s/%s protocolVersion/200 accesstype/ "
                "clientid/%s clientversion/%s action_type/ "
                "networktype/WIFI sessionid/ deviceid/%s "
                "providername/NONE devicesign/%s refresh_token/ "
                "sdkversion/2.0.6.206003 datetime/%d usrno/ "
                "appname/android-%s session_origin/ grant_type/ appid/ "
                "clientip/ devicename/Xiaomi_M2004j7ac osversion/13 "
                "platformversion/10 accessmode/ devicemodel/M2004J7AC"
                % (_PACKAGE, _VERSION, _CLIENT_ID, _VERSION, self.device,
                   sign, int(time.time() * 1000), _PACKAGE))

    def _req(self, url, method="GET", body=None, retry=True):
        headers = {"User-Agent": self._ua, "X-Client-ID": _CLIENT_ID,
                   "X-Device-ID": self.device,
                   "X-Captcha-Token": self.token,
                   "Content-Type": "application/json"}
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method=method)
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.loads(r.read().decode("utf-8", "ignore"))
        if isinstance(j, dict) and j.get("error_code") == 9 and retry:
            path = urllib.parse.urlparse(url).path
            self._refresh_captcha(method + ":" + path)
            return self._req(url, method, body, retry=False)
        return j

    def _refresh_captcha(self, action):
        ts = str(int(time.time() * 1000))
        s = _CLIENT_ID + _VERSION + _PACKAGE + self.device + ts
        for a in _ALGOS:
            s = hashlib.md5((s + a).encode()).hexdigest()
        body = json.dumps({
            "action": action, "captcha_token": self.token,
            "client_id": _CLIENT_ID, "device_id": self.device,
            "meta": {"client_version": _VERSION, "package_name": _PACKAGE,
                     "user_id": "", "timestamp": ts,
                     "captcha_sign": "1." + s}}).encode()
        j = self._req("https://user.mypikpak.net/v1/shield/captcha/init",
                      "POST", body, retry=False)
        self.token = (j or {}).get("captcha_token") or ""

    def _share_root(self):
        if not self.token:
            self._refresh_captcha("GET:/drive/v1/share")
        qs = urllib.parse.urlencode({
            "share_id": self.share_id, "pass_code": self.pass_code,
            "thumbnail_size": "SIZE_LARGE", "limit": "100"})
        j = self._req("https://api-drive.mypikpak.net/drive/v1/share?" + qs)
        self.pass_token = (j or {}).get("pass_code_token") or self.pass_token
        return (j or {}).get("files") or []

    def _list_dir(self, parent_id):
        if not self.token:
            self._refresh_captcha("GET:/drive/v1/share/detail")
        files = []
        page_token = ""
        for _ in range(10):
            qs = urllib.parse.urlencode({
                "parent_id": parent_id, "share_id": self.share_id,
                "thumbnail_size": "SIZE_LARGE", "with_audit": "true",
                "limit": "100",
                "filters": '{"phase":{"eq":"PHASE_TYPE_COMPLETE"},'
                           '"trashed":{"eq":false}}',
                "page_token": page_token,
                "pass_code_token": self.pass_token})
            j = self._req(
                "https://api-drive.mypikpak.net/drive/v1/share/detail?"
                + qs)
            if (j or {}).get("share_status") not in ("OK", None, ""):
                self._share_root()
                continue
            files.extend((j or {}).get("files") or [])
            page_token = (j or {}).get("next_page_token") or ""
            if not page_token:
                break
        return files

    def _card(self, f):
        name = str(f.get("name") or "")
        if f.get("kind") == "drive#folder":
            return {"vod_id": "dir|" + str(f.get("id") or ""),
                    "vod_name": name,
                    "vod_pic": f.get("thumbnail_link") or "",
                    "vod_remarks": "目录", "vod_tag": "folder"}
        if not name.lower().endswith(_VIDEO_EXT):
            return None
        size = int(f.get("size") or 0)
        remark = ("%.1fGB" % (size / 1024 ** 3) if size >= 1024 ** 3
                  else "%dMB" % (size / 1024 ** 2))
        return {"vod_id": "file|" + str(f.get("id") or "") + "|" + name,
                "vod_name": name,
                "vod_pic": f.get("thumbnail_link") or "",
                "vod_remarks": remark, "vod_tag": "file"}

    def homeContent(self, filter):
        return {"class": [{"type_id": "root", "type_name": "PikPak分享"}],
                "list": []}

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        try:
            if str(tid) == "root" or not tid:
                files = self._share_root()
                if len(files) == 1 and files[0].get("kind") == "drive#folder":
                    files = self._list_dir(files[0].get("id"))
            elif str(tid).startswith("dir|"):
                files = self._list_dir(str(tid)[4:])
            else:
                files = []
        except Exception as e:
            return {"list": [{"vod_id": "err",
                              "vod_name": "加载失败: %s" % str(e)[:80],
                              "vod_pic": "", "vod_remarks": "",
                              "vod_tag": "file"}],
                    "page": 1, "pagecount": 1, "limit": 1, "total": 1}
        cards = [c for c in (self._card(f) for f in files) if c]
        return {"list": cards, "page": pg, "pagecount": 1,
                "limit": len(cards), "total": len(cards)}

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        parts = vid.split("|", 2)
        name = parts[2] if len(parts) > 2 else "PikPak"
        return {"list": [{
            "vod_id": vid, "vod_name": name, "vod_pic": "",
            "vod_play_from": "PikPak",
            "vod_play_url": "播放$" + vid}]}

    def searchContent(self, key, quick, pg):
        return {"list": [], "page": 1, "pagecount": 1,
                "limit": 0, "total": 0}

    def playerContent(self, flag, id, vipFlags):
        parts = str(id or "").split("|", 2)
        if len(parts) < 2:
            return {"parse": 0, "jx": 0, "url": "", "header": {}}
        try:
            if not self.token:
                self._refresh_captcha("GET:/drive/v1/share/file_info")
            qs = urllib.parse.urlencode({
                "share_id": self.share_id, "file_id": parts[1],
                "pass_code_token": self.pass_token})
            j = self._req(
                "https://api-drive.mypikpak.net/drive/v1/share/file_info?"
                + qs)
            info = (j or {}).get("file_info") or {}
            url = info.get("web_content_link") or ""
            if not url and info.get("medias"):
                url = (info["medias"][0].get("link") or {}).get("url") or ""
            if url:
                return {"parse": 0, "jx": 0, "url": url,
                        "header": {"User-Agent": self._ua}}
        except Exception:
            pass
        return {"parse": 0, "jx": 0, "url": "", "header": {}}
