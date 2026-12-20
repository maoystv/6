import {
  api115_default,
  baiduApi_default,
  ensurePanReadyByKeys,
  guangyaApi_default
} from "./chunk-OUS5TJMS.js";
import {
  quarkApi_default
} from "./chunk-P27DEOPF.js";
import {
  LocalCache,
  VIDEO_REGEX,
  backErr,
  formatVideoName,
  getMylog,
  safeJsonParse,
  sortVideoList
} from "./chunk-TXWO7RHH.js";

// ok影视js源/my/release/lib/ucApi.js
import "assets://js/lib/crypto-js.js";
var mylog = getMylog("ucApi");
var API_URL = "https://pc-api.uc.cn/1/clouddrive/";
var kUC_UTKeyWord = "kUC_UTKeyWord";
var PR_TEMPLATE = "pr=UCBrowser&fr=pc&sys=darwin&ve=1.8.6&ut=" + kUC_UTKeyWord;
var DEFAULT_HEADERS = {
  "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch",
  Referer: "https://drive.uc.cn",
  "Content-Type": "application/json"
};
var PLAY_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) uc-cloud-drive/1.8.5 Chrome/100.0.4896.160 Electron/18.3.5.16-b62cf9c50d Safari/537.36 Channel/ucpan_other_ch";
var UC_OPEN_API = {
  api: "https://open-api-drive.uc.cn",
  clientID: "5acf882d27b74502b7040b0c65519aa7",
  signKey: "l3srvtd7p42l0d0x1u8d7yc8ye9kki4d",
  appVer: "1.6.8",
  channel: "UCTVOFFICIALWEB",
  deviceID: "07b48aaba8a739356ab8107b5e230ad4"
};
var md5 = (str) => globalThis.CryptoJS.MD5(str).toString();
var sha256 = (str) => globalThis.CryptoJS.SHA256(str).toString();
var generateReqId = (deviceID, timestamp) => md5(deviceID + timestamp).slice(0, 16);
var generateXPanToken = (method, pathname, timestamp, signKey) => sha256(`${method}&${pathname}&${timestamp}&${signKey}`);
function pruneCookie(cookieStr) {
  if (!cookieStr) return "";
  const keepKeys = ["__puus", "_UP_A4A_11_", "__uid", "__kp", "__pus", "tfstk"];
  const cookieMap = /* @__PURE__ */ new Map();
  const items = cookieStr.split(";");
  for (const item of items) {
    const [rawKey, ...valParts] = item.trim().split("=");
    if (!rawKey) continue;
    const key = rawKey.trim();
    const value = valParts.join("=").trim();
    const isAttribute = /^(path|domain|expires|max-age|samesite|secure|httponly)$/i.test(key);
    if (keepKeys.includes(key) || !isAttribute && value) {
      cookieMap.set(key, value);
    }
  }
  return Array.from(cookieMap.entries()).map(([k, v]) => `${k}=${v}`).join("; ");
}
function extractUcShareInfo(url) {
  if (typeof url !== "string" || !url.trim()) return { shareId: "", folderId: "0", sharePwd: "" };
  const cleanUrl = url.trim();
  const m = /https?:\/\/drive\.uc\.cn\/s\/([^\\|#/?\s]+)/i.exec(cleanUrl);
  const shareId = m ? m[1] : "";
  let sharePwd = "";
  const pwdMatch = cleanUrl.match(/(?:pwd|passcode|提取码|密码)[=:\s]+([a-zA-Z0-9]+)/i);
  if (pwdMatch) {
    sharePwd = pwdMatch[1];
  }
  return { shareId, folderId: "0", sharePwd };
}
var ucApi = {
  _cookie: "",
  _token: "",
  _ut: "",
  _shareTokenCache: {},
  _noLoginCache: /* @__PURE__ */ new Map(),
  _saveDirId: null,
  _saveDirName: "ok影视",
  setToken(newToken) {
    this._token = (newToken || "").replace(/[\r\n]/g, "").trim();
    LocalCache.set("ucApi_token", this._token);
    if (this._token) {
      mylog("✅ UC网盘 Open API Token 已配置生效");
    }
  },
  getToken() {
    if (!this._token) {
      this._token = LocalCache.get("ucApi_token") || "";
    }
    return this._token;
  },
  setCookie(newCookie) {
    this._cookie = pruneCookie((newCookie || "").replace(/[\r\n]/g, "").trim());
    this._ut = "";
    LocalCache.set("ucApi_cookie", this._cookie);
    if (this._cookie) {
      mylog("✅ UC网盘 Cookie 已配置生效");
    }
  },
  getCookie() {
    if (!this._cookie) {
      this._cookie = LocalCache.get("ucApi_cookie") || "";
    }
    return this._cookie;
  },
  getHeaders(extraHeaders = {}) {
    const headers = {
      ...DEFAULT_HEADERS,
      ...extraHeaders
    };
    const ck = this.getCookie();
    if (ck) {
      headers["Cookie"] = ck;
    }
    return headers;
  },
  getPlayHeaders() {
    const ck = this.getCookie();
    if (!ck) {
      return {
        Referer: "https://drive.uc.cn/",
        "User-Agent": PLAY_USER_AGENT
      };
    }
    const list = ck.split(";");
    const newList = [];
    for (const item of list) {
      if (item.includes("_UP_A4A_11_") || item.includes("tfstk") || item.includes("__uid") || item.includes("__pus") || item.includes("__kp") || item.includes("__puus")) {
        newList.push(item.trim());
      }
    }
    return {
      Cookie: newList.join("; "),
      Referer: "https://drive.uc.cn/",
      "User-Agent": PLAY_USER_AGENT
    };
  },
  isUcShareLink(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    return /drive\.uc\.cn\/s\/([^\\|#/?\s]+)/i.test(url.trim());
  },
  isShareLink(url) {
    return this.isUcShareLink(url);
  },
  extractShareData(url) {
    return extractUcShareInfo(url);
  },
  /**
   * 免登录/公开分享专用接口请求（参考猫源 VJ 函数，不带 Cookie 与 UT，纯净请求）
   */
  async shareApi(url, data = null, method = "post", retry = 3) {
    const options = {
      method: method.toLowerCase(),
      headers: {
        "User-Agent": DEFAULT_HEADERS["User-Agent"],
        Referer: "https://drive.uc.cn",
        "Content-Type": "application/json",
        Accept: "application/json, text/plain, */*"
      }
    };
    if (data !== null && options.method !== "get") {
      options.body = typeof data === "string" ? data : JSON.stringify(data);
    }
    let leftRetry = retry;
    const cleanUrl = url.replace(/^\/+/, "");
    while (leftRetry > 0) {
      try {
        const res = await http(API_URL + cleanUrl, options);
        const parsed = typeof res?.content === "string" ? safeJsonParse(res.content) : res?.content;
        if (parsed) return parsed;
      } catch (e) {
        mylog("UC Share API 请求异常:", e?.message || e);
      }
      leftRetry--;
      if (leftRetry > 0) {
        await new Promise((resolve) => setTimeout(resolve, 1e3));
      }
    }
    return {};
  },
  async api(url, data = null, method = "post", retry = 3) {
    if (url.includes(kUC_UTKeyWord)) {
      if (!this._ut && this.getCookie()) {
        try {
          const utRes = await http(API_URL + "file", {
            method: "get",
            headers: this.getHeaders()
          });
          if (utRes?.content && typeof utRes.content === "string" && utRes.content.length > 0 && !utRes.content.startsWith("{")) {
            this._ut = utRes.content.trim();
          }
        } catch (e) {
          mylog("获取 UC UT 失败:", e?.message || e);
        }
      }
      if (this._ut) {
        url = url.replace(kUC_UTKeyWord, this._ut);
      } else {
        url = url.replace(`&ut=${kUC_UTKeyWord}`, "");
      }
    }
    let leftRetry = retry;
    while (leftRetry > 0) {
      try {
        const options = {
          method: method.toLowerCase(),
          headers: this.getHeaders()
        };
        if (data !== null && options.method !== "get") {
          options.body = typeof data === "string" ? data : JSON.stringify(data);
        }
        const res = await http(API_URL + url, options);
        if (res?.status === 401) {
          mylog("❌ UC网盘登录失效，请重新配置 Cookie");
          return {};
        }
        const setCookie = res?.headers?.["set-cookie"] || res?.headers?.["Set-Cookie"];
        if (setCookie && this.getCookie()) {
          const puusMatch = [setCookie].join(";;;").match(/__puus=([^;]+)/);
          const oldMatch = this.getCookie().match(/__puus=([^;]+)/);
          if (puusMatch && oldMatch && oldMatch[1] !== puusMatch[1]) {
            this.setCookie(this.getCookie().replace(/__puus=[^;]+/, `__puus=${puusMatch[1]}`));
          }
        }
        const parsed = typeof res?.content === "string" ? safeJsonParse(res.content) : res?.content;
        if (parsed) return parsed;
      } catch (e) {
        mylog("UC API 请求异常:", e?.message || e);
      }
      leftRetry--;
      if (leftRetry > 0) {
        await new Promise((resolve) => setTimeout(resolve, 1e3));
      }
    }
    return {};
  },
  async getShareToken(shareData) {
    if (!shareData?.shareId) return null;
    if (!this._shareTokenCache[shareData.shareId]) {
      const shareToken = await this.shareApi(`share/sharepage/token?pr=UCBrowser&fr=pc`, {
        pwd_id: shareData.shareId,
        passcode: shareData.sharePwd || ""
      });
      if (shareToken?.data?.stoken) {
        this._shareTokenCache[shareData.shareId] = shareToken.data;
      } else {
        mylog("getShareToken 失败:", JSON.stringify(shareToken));
      }
    }
    return this._shareTokenCache[shareData.shareId] || null;
  },
  async batchCheckValidShareLinks(ucLinks = []) {
    const validLinks = [];
    await Promise.all(
      ucLinks.map(async (link) => {
        const shareData = this.extractShareData(link);
        if (!shareData?.shareId) return;
        const tokenData = await this.getShareToken(shareData);
        if (tokenData?.stoken) {
          validLinks.push({ link, shareId: shareData.shareId, stoken: tokenData.stoken });
        }
      })
    );
    return validLinks;
  },
  async getFilesByShareUrl(shareUrl) {
    const shareData = typeof shareUrl === "string" ? this.extractShareData(shareUrl) : shareUrl;
    if (!shareData?.shareId) return { videos: [], movieName: "" };
    const tokenData = await this.getShareToken(shareData);
    if (!tokenData?.stoken) return { videos: [], movieName: "" };
    const movieName = tokenData.title || "";
    const videos = [];
    const listFolder = async (folderId, page = 1) => {
      const pageSize = 100;
      const listData = await this.shareApi(
        `share/sharepage/detail?pr=UCBrowser&fr=pc&pwd_id=${shareData.shareId}&stoken=${encodeURIComponent(tokenData.stoken)}&pdir_fid=${folderId}&force=0&_page=${page}&_size=${pageSize}&_sort=file_type:asc,file_name:asc`,
        null,
        "get"
      );
      const items = listData?.data?.list || [];
      if (items.length === 0) return;
      const subDirTasks = [];
      for (const item of items) {
        if (item.dir === true) {
          subDirTasks.push(listFolder(item.fid, 1));
        } else if (item.file === true && (item.category === 1 || item.obj_category === "video" || VIDEO_REGEX.test(item.file_name || ""))) {
          if (parseInt(item.size || 0, 10) < 1024 * 1024 * 5) continue;
          videos.push({
            fid: item.fid || "",
            file_name: item.file_name || "",
            size: item.size || 0,
            pdir_fid: item.pdir_fid || "",
            shareId: shareData.shareId,
            stoken: tokenData.stoken,
            share_fid_token: item.share_fid_token || ""
          });
        }
      }
      const total = listData?.metadata?._total || 0;
      if (page < Math.ceil(total / pageSize)) {
        subDirTasks.push(listFolder(folderId, page + 1));
      }
      if (subDirTasks.length > 0) {
        await Promise.all(subDirTasks);
      }
    };
    await listFolder(shareData.folderId || "0", 1);
    const panVideos = videos.map((v) => ({
      name: v.file_name,
      panType: "UC",
      data: v
    }));
    return { videos: panVideos, movieName };
  },
  async clearSaveDir() {
    if (!this._saveDirId) return;
    const res = await this.api(
      `file/delete?${PR_TEMPLATE}&pdir_fid=${this._saveDirId}&_page=1&_size=200&_sort=file_type:asc,name:desc`,
      {
        action_type: 2,
        filelist: [this._saveDirId],
        exclude_fids: []
      },
      "post"
    );
    if (res?.status === 200) {
      this._saveDirId = null;
    }
  },
  async createSaveDir() {
    const listData = await this.api(
      `file/sort?${PR_TEMPLATE}&pdir_fid=0&_page=1&_size=200&_sort=file_type:asc,name:desc`,
      null,
      "get"
    );
    const list = listData?.data?.list || [];
    for (const item of list) {
      if (item.file_name === this._saveDirName) {
        this._saveDirId = item.fid;
        await this.clearSaveDir();
        break;
      }
    }
    if (!this._saveDirId) {
      const create = await this.api(`file?${PR_TEMPLATE}`, {
        pdir_fid: "0",
        file_name: this._saveDirName,
        dir_path: "",
        dir_init_lock: false
      });
      if (create?.data?.fid) {
        this._saveDirId = create.data.fid;
      }
    }
  },
  async save({ shareId, stoken, fileId, fileToken }) {
    await this.createSaveDir();
    if (!this._saveDirId) return null;
    let token = stoken;
    if (!token) {
      const tokenData = await this.getShareToken({ shareId });
      token = tokenData?.stoken;
    }
    if (!token) return null;
    const saveResult = await this.api(`share/sharepage/save?${PR_TEMPLATE}`, {
      fid_list: [fileId],
      fid_token_list: [fileToken],
      to_pdir_fid: this._saveDirId,
      pwd_id: shareId,
      stoken: token,
      pdir_fid: "0",
      scene: "link"
    });
    const taskId = saveResult?.data?.task_id;
    if (!taskId) return null;
    for (let retry = 0; retry <= 3; retry++) {
      const taskResult = await this.api(
        `task?${PR_TEMPLATE}&task_id=${taskId}&retry_index=${retry}`,
        null,
        "get"
      );
      const fids = taskResult?.data?.save_as?.save_as_top_fids;
      if (Array.isArray(fids) && fids.length > 0) {
        return fids[0];
      }
      if (retry < 3) {
        await new Promise((resolve) => setTimeout(resolve, 1e3));
      }
    }
    return null;
  },
  async getDownloadUrl(fid) {
    const token = this.getToken();
    if (token) {
      try {
        const pathname = "/file";
        const timestamp = Math.floor(Date.now() / 1e3).toString() + "000";
        const deviceID = UC_OPEN_API.deviceID;
        const reqId = generateReqId(deviceID, timestamp);
        const xPanToken = generateXPanToken("GET", pathname, timestamp, UC_OPEN_API.signKey);
        const query = [
          `req_id=${reqId}`,
          `access_token=${encodeURIComponent(token)}`,
          `app_ver=${UC_OPEN_API.appVer}`,
          `device_id=${deviceID}`,
          "device_brand=Xiaomi",
          "platform=tv",
          "device_name=M2004J7AC",
          "device_model=M2004J7AC",
          "build_device=M2004J7AC",
          "build_product=M2004J7AC",
          "device_gpu=Adreno%20(TM)%20550",
          "activity_rect=%7B%7D",
          `channel=${UC_OPEN_API.channel}`,
          "method=streaming",
          "group_by=source",
          `fid=${encodeURIComponent(fid)}`,
          "resolution=low,normal,high,super,2k,4k",
          "support=dolby_vision"
        ].join("&");
        const res = await http(`${UC_OPEN_API.api}/file?${query}`, {
          method: "get",
          headers: {
            "User-Agent": "Mozilla/5.0 (Linux; U; Android 9; zh-cn; RMX1931 Build/PQ3A.190605.05081124) AppleWebKit/533.1 (KHTML, like Gecko) Mobile Safari/533.1",
            Connection: "Keep-Alive",
            "x-pan-tm": timestamp,
            "x-pan-token": xPanToken,
            "content-type": "text/plain;charset=UTF-8",
            "x-pan-client-id": UC_OPEN_API.clientID
          }
        });
        const parsed = typeof res?.content === "string" ? safeJsonParse(res.content) : res?.content;
        const videoInfo = parsed?.data?.video_info?.filter((t) => t.accessable)?.[0];
        if (videoInfo?.url) {
          return { url: videoInfo.url, isOpenAPI: true };
        }
      } catch (e) {
        mylog("UC Open API 获取直链失败，降级传统方式:", e?.message || e);
      }
    }
    const down = await this.api(`file/download?${PR_TEMPLATE}&uc_param_str=`, {
      fids: [fid]
    });
    const url = down?.data?.[0]?.download_url || null;
    return url ? { url, isOpenAPI: false } : null;
  },
  async getLiveTranscoding(fid) {
    const transcoding = await this.api(`file/v2/play?${PR_TEMPLATE}`, {
      fid,
      resolutions: "normal,low,high,super,2k,4k",
      supports: "fmp4"
    });
    const nameMap = {
      FOUR_K: "4K",
      SUPER: "超清",
      HIGH: "高清",
      NORMAL: "流畅"
    };
    const list = transcoding?.data?.video_list || [];
    return list.map((video) => ({
      url: video?.video_info?.url,
      name: nameMap[video?.video_info?.resoultion] ?? video?.video_info?.resoultion,
      priority: video?.video_info?.width || 0
    })).filter((item) => item.url && item.name).sort((a, b) => b.priority - a.priority);
  },
  async buildPlayResponse(fid) {
    const [rawRes, transcodingUrls] = await Promise.all([
      this.getDownloadUrl(fid),
      this.getLiveTranscoding(fid)
    ]);
    if (!rawRes?.url && transcodingUrls.length === 0) {
      return JSON.stringify({ parse: 0, url: "", error: "获取UC网盘播放地址失败，请检查 Cookie 状态" });
    }
    if (rawRes?.isOpenAPI) {
      return JSON.stringify({ parse: 0, url: rawRes.url });
    }
    const headers = this.getPlayHeaders();
    const urlList = [];
    if (rawRes?.url) {
      urlList.push("原画", rawRes.url);
    }
    for (const item of transcodingUrls) {
      urlList.push(item.name, item.url);
    }
    return JSON.stringify({
      parse: 0,
      url: urlList.length === 2 ? urlList[1] : urlList,
      header: headers
    });
  },
  async getMyRootUcFiles(pdir_fid = "0", page = 1) {
    const resData = await this.api(
      `file/sort?${PR_TEMPLATE}&uc_param_str=&pdir_fid=${pdir_fid}&_page=${page}&_size=${200}&_fetch_total=1&_fetch_sub_dirs=0&_sort=file_type:asc,file_name:asc`,
      null,
      "get"
    );
    return resData?.data?.list || [];
  },
  async detail_getVodPlayInfo_fromShareLinks(ucLinks = []) {
    const result = {
      vod_name: "",
      vod_play_from: "",
      vod_play_url: "",
      vod_content: ""
    };
    const playFromList = [];
    const playUrlList = [];
    const validLinks = ucLinks.filter((link) => this.isUcShareLink(link));
    const linkResults = await Promise.all(
      validLinks.map(async (shareLink, i) => {
        try {
          const { videos, movieName } = await this.getFilesByShareUrl(shareLink);
          return { i, shareLink, videos, movieName };
        } catch (err) {
          mylog(`解析UC分享链接失败: ${shareLink}`, err?.message || err);
          return null;
        }
      })
    );
    for (const item of linkResults) {
      if (!item || !item.videos || item.videos.length === 0) continue;
      const { i, shareLink, videos, movieName } = item;
      try {
        if (!result.vod_name && movieName) {
          result.vod_name = movieName;
        }
        result.vod_content += `${shareLink}
`;
        const rawList = videos.map((v) => v.data);
        const sortedVideos = typeof sortVideoList === "function" ? sortVideoList(rawList) : rawList;
        const currentUrls = sortedVideos.map((v) => {
          const videoInfoObj = {
            fid: v.fid,
            shareId: v.shareId,
            stoken: v.stoken,
            share_fid_token: v.share_fid_token
          };
          const videoName = formatVideoName(v.file_name, v.size);
          return `${videoName}$${JSON.stringify(videoInfoObj)}`;
        });
        if (currentUrls.length > 0) {
          const basePrefix = ucLinks.length > 1 ? `UC#${i + 1}` : "UC";
          const hasCk = !!this.getCookie();
          if (!hasCk) {
            playFromList.push(`${basePrefix} (免登录) (${sortedVideos.length})`);
            playUrlList.push(currentUrls.join("#"));
          } else {
            playFromList.push(`${basePrefix} (无限) (${sortedVideos.length})`);
            playUrlList.push(currentUrls.join("#"));
            playFromList.push(`${basePrefix} (${sortedVideos.length})`);
            playUrlList.push(currentUrls.join("#"));
          }
        }
      } catch (err) {
        mylog(`组装UC分享链接结果失败: ${shareLink}`, err?.message || err);
      }
    }
    return {
      ...result,
      vod_name: result.vod_name || "UC网盘视频",
      vod_play_from: playFromList.join("$$$"),
      vod_play_url: playUrlList.join("$$$")
    };
  },
  /**
   * UC 免登录/直连播放获取逻辑（参考猫源 AMt 实现）
   */
  async playNoLoginShareVideo(videoInfo) {
    const info = typeof videoInfo === "string" ? safeJsonParse(videoInfo) : videoInfo;
    if (!info || !info.fid || !info.shareId) return null;
    const cacheKey = `${info.shareId}|${info.fid}`;
    const hit = this._noLoginCache.get(cacheKey);
    if (hit && Date.now() < hit.exp) {
      return hit.val;
    }
    let stoken = info.stoken || "";
    if (!stoken) {
      const tokenData = await this.getShareToken({ shareId: info.shareId });
      stoken = tokenData?.stoken || "";
    }
    if (!stoken) {
      mylog("playNoLoginShareVideo 获取 stoken 失败");
      return null;
    }
    const fidToken = info.share_fid_token || "";
    const queries = ["pr=UCBrowser&fr=wechat", "pr=UCBrowser&fr=pc"];
    for (const q of queries) {
      try {
        const bodyObj = {
          fids: [info.fid],
          fids_token: fidToken ? [fidToken] : [],
          pwd_id: info.shareId,
          stoken,
          speedup_session: ""
        };
        const res = await this.shareApi(`file/download?${q}`, bodyObj);
        const o = Array.isArray(res?.data) ? res.data[0] : res?.data;
        const dlUrl = o?.download_url || "";
        if (dlUrl && /^https?:\/\//i.test(dlUrl)) {
          const header = {
            "User-Agent": DEFAULT_HEADERS["User-Agent"],
            Referer: `${dlUrl}\\ `,
            "Accept-Encoding": "identity"
          };
          const result = JSON.stringify({
            parse: 0,
            url: dlUrl,
            header
          });
          this._noLoginCache.set(cacheKey, { val: result, exp: Date.now() + 6e4 });
          return result;
        }
      } catch (e) {
        mylog(`免登录下载接口 ${q} 异常:`, e?.message || e);
      }
    }
    return null;
  },
  async playUcVideoFromDetailVideoInfo(videoInfo) {
    if (!this.getCookie()) {
      return JSON.stringify({ parse: 0, url: "", error: "请先配置 UC 网盘 Cookie (或 ucck)" });
    }
    const info = typeof videoInfo === "string" ? safeJsonParse(videoInfo) : videoInfo;
    if (!info || !info.fid || !info.shareId) {
      return JSON.stringify({ parse: 0, url: "", error: "无效的UC视频参数" });
    }
    const savedFid = await this.save({
      shareId: info.shareId,
      stoken: info.stoken,
      fileId: info.fid,
      fileToken: info.share_fid_token
    });
    if (!savedFid) {
      return JSON.stringify({ parse: 0, url: "", error: "UC转存失败，可能空间不足或Cookie失效" });
    }
    return await this.buildPlayResponse(savedFid);
  },
  /**
   * 自动播放调度：无 Cookie 或用户选了免登录/无限线路时直接走免登录
   */
  async playUcAuto(videoInfo, flag = "") {
    const info = typeof videoInfo === "string" ? safeJsonParse(videoInfo) : videoInfo;
    const hasCk = !!this.getCookie();
    const isUnlimited = flag.includes("无限") || flag.includes("免登录");
    if (!hasCk || isUnlimited) {
      mylog("🚀 优先走 UC 免登录直连播放流程");
      const noLoginRes = await this.playNoLoginShareVideo(info);
      if (noLoginRes) return noLoginRes;
      if (hasCk) {
        mylog("UC 免登录获取失败，尝试降级到账号转存播放...");
        try {
          const playRes = await this.playUcVideoFromDetailVideoInfo(info);
          if (playRes && !playRes.includes('"error"')) {
            return playRes;
          }
        } catch (e) {
          mylog("UC 账号转存播放异常:", e?.message || e);
        }
      }
      return JSON.stringify({
        parse: 0,
        url: "",
        error: hasCk ? "UC网盘免登录与转存均获取失败，请检查资源状态或 Cookie" : "UC网盘免登录播放失败，该资源可能需要登录转存，请在配置中添加 UC 网盘 Cookie (ucck)"
      });
    }
    try {
      const playRes = await this.playUcVideoFromDetailVideoInfo(info);
      if (playRes && !playRes.includes('"error"')) {
        return playRes;
      }
    } catch (e) {
      mylog("UC 账号转存播放异常，尝试备用直连:", e?.message || e);
    }
    const fallbackNoLogin = await this.playNoLoginShareVideo(info);
    if (fallbackNoLogin) return fallbackNoLogin;
    return JSON.stringify({
      parse: 0,
      url: "",
      error: "UC网盘视频转存及直链获取失败，请检查 Cookie 状态或网络"
    });
  },
  async play(videoInfo, flag = "") {
    return await this.playUcAuto(videoInfo, flag);
  },
  async playUcVideoFromMyFid(fid) {
    if (!this.getCookie()) {
      return JSON.stringify({ parse: 0, url: "", error: "请先配置 UC 网盘 Cookie (或 ucck)" });
    }
    if (!fid) {
      return JSON.stringify({ parse: 0, url: "", error: "无效的文件ID" });
    }
    return await this.buildPlayResponse(fid);
  },
  async pushDetail(ucLinks, customVod = {}) {
    const links = Array.isArray(ucLinks) ? ucLinks : [ucLinks];
    const playInfo = await this.detail_getVodPlayInfo_fromShareLinks(links);
    const vod = {
      ...playInfo,
      ...customVod,
      vod_play_from: playInfo.vod_play_from || customVod.vod_play_from || "",
      vod_play_url: playInfo.vod_play_url || customVod.vod_play_url || "",
      vod_content: [customVod.vod_content, playInfo.vod_content].filter(Boolean).join("\n")
    };
    return JSON.stringify({ list: [vod] });
  }
};
var ucApi_default = ucApi;

// ok影视js源/my/release/lib/PanUtils.js
var mylog2 = getMylog("PanUtils");
var SUBTITLE_SERVER_URL = "https://subs.0256520.xyz/api/subs?kw=";
function getFanhaoFrom(kw) {
  if (!kw) return "";
  let text = typeof kw === "object" ? kw.vod_name || kw.name || "" : String(kw);
  text = text.trim();
  if (!text) return "";
  const standardPattern = /^[a-zA-Z]{2,6}-\d{2,5}$/;
  if (standardPattern.test(text)) {
    return text.toUpperCase();
  }
  const match = text.match(/([a-zA-Z]{2,6})-?(\d{2,5})/i);
  let keyword = "";
  if (match) {
    keyword = `${match[1].toUpperCase()}-${match[2]}`;
  }
  return keyword;
}
function selectBestSubtitle(subs) {
  if (!Array.isArray(subs) || subs.length === 0) return null;
  const getScore = (sub) => {
    const name = (sub.name || "").toLowerCase();
    const url = (sub.url || "").toLowerCase();
    if (url.includes("zh-cn") || name.includes("简体")) return 3;
    if (url.includes("jp-zh-cn") || name.includes("jp-zh")) return 2;
    if (url.includes("eng-zh") || name.includes("英")) return 1;
    return 0;
  };
  let sortedSubs = [...subs].sort((a, b) => getScore(b) - getScore(a));
  return sortedSubs[0];
}
async function refreshSubtitle(sub) {
  mylog2("准备刷新字幕:", sub);
  let port = 9978;
  if (typeof getPort === "function") {
    try {
      port = await getPort() || 9978;
    } catch (_) {
    }
  }
  let subUrl = "";
  if (typeof sub === "string") {
    subUrl = sub;
  } else if (sub) {
    subUrl = sub.url || sub.path || "";
  }
  if (!subUrl) {
    throw new Error("没有有效的字幕链接");
  }
  let targetApi = `http://127.0.0.1:${port}/action`;
  let refreshUrl = targetApi + "?do=refresh&type=subtitle&path=" + encodeURIComponent(subUrl);
  mylog2(`正在请求刷新地址: ${refreshUrl}`);
  let response = await http(refreshUrl);
  let result = safeJsonParse(response?.content || response);
  mylog2("字幕刷新成功，返回结果:", result);
  return result;
}
async function getPushSubsBykw(kw, refresh = true) {
  try {
    const keyword = getFanhaoFrom(kw);
    if (!keyword) return [];
    mylog2(`原始文本: "${kw}" -> 提取出的番号: "${keyword}"`);
    const res = await http(`${SUBTITLE_SERVER_URL}${keyword}`, {
      timeout: 2e4
    });
    const data = safeJsonParse(res?.content);
    mylog2("获取到的字幕列表:", data?.subs);
    const subs = data?.subs || [];
    if (subs.length > 0 && refresh) {
      const bestSub = selectBestSubtitle(subs);
      if (bestSub) {
        await refreshSubtitle(bestSub).catch((err) => mylog2("预加载首选字幕失败:", err));
      }
    }
    return {
      subs,
      fanhao: keyword
    };
  } catch (err) {
    mylog2("获取字幕异常:", err);
    return [];
  }
}
var PAN_PROVIDERS = [
  { key: "quark", name: "夸克", api: quarkApi_default, match: (l) => quarkApi_default.isShareLink(l) || l.includes("quark") },
  { key: "uc", name: "UC", api: ucApi_default, match: (l) => ucApi_default.isShareLink(l) || l.includes("uc.cn") },
  { key: "baidu", name: "百度", api: baiduApi_default, match: (l) => baiduApi_default.isShareLink(l) || l.includes("pan.baidu.com") },
  { key: "115", name: "115", api: api115_default, match: (l) => api115_default.isShareLink(l) },
  { key: "guangya", name: "光鸭", api: guangyaApi_default, match: (l) => guangyaApi_default.isShareLink(l) || l.includes("guangya") }
];
var PUSH_DETAIL_CACHE = /* @__PURE__ */ new Map();
var PUSH_DETAIL_CACHE_TTL_MS = 2 * 60 * 1e3;
function getPushDetailCache(key) {
  const hit = PUSH_DETAIL_CACHE.get(key);
  if (!hit) return null;
  if (Date.now() > hit.expireAt) {
    PUSH_DETAIL_CACHE.delete(key);
    return null;
  }
  return hit.value;
}
function setPushDetailCache(key, value) {
  if (PUSH_DETAIL_CACHE.size >= 50) {
    const oldestKey = PUSH_DETAIL_CACHE.keys().next().value;
    if (oldestKey !== void 0) PUSH_DETAIL_CACHE.delete(oldestKey);
  }
  PUSH_DETAIL_CACHE.set(key, { value, expireAt: Date.now() + PUSH_DETAIL_CACHE_TTL_MS });
}
async function pushDetail(links, vod = {}) {
  var _a;
  try {
    mylog2("🔥 [pushDetail] 收到链接数据：", links, "自定义元数据:", vod);
    let linksObj = {};
    let rawLinks = [];
    let targetLinks = links;
    let customVod = vod;
    if (!Array.isArray(links) && typeof links === "object" && links !== null && (links.links || links.vod)) {
      targetLinks = links.links || links;
      customVod = links.vod || vod;
    }
    if (Array.isArray(targetLinks)) {
      mylog2("📂 [pushDetail] 检测到传入的是链接数组，开始智能分类...");
      for (const link of targetLinks) {
        if (typeof link !== "string") continue;
        rawLinks.push(link);
        for (const p of PAN_PROVIDERS) {
          if (p.match(link)) {
            (linksObj[_a = p.key] ?? (linksObj[_a] = [])).push(link);
            break;
          }
        }
      }
    } else if (typeof targetLinks === "object" && targetLinks !== null) {
      linksObj = targetLinks;
      for (const val of Object.values(linksObj)) {
        if (Array.isArray(val)) {
          rawLinks.push(...val.filter((v) => typeof v === "string"));
        } else if (typeof val === "string") {
          rawLinks.push(val);
        }
      }
    } else if (typeof targetLinks === "string") {
      rawLinks = [targetLinks];
      mylog2("🔗 [pushDetail] 检测到传入的是单条字符串/链接");
      if (targetLinks.includes("magnet:") || targetLinks.includes("ed2k:")) {
        const is115 = targetLinks.startsWith("115");
        await ensurePanReadyByKeys([is115 ? "115" : "guangya"]);
        return is115 ? await api115_default.detail_getVodPlayInfo_fromClink(targetLinks.replace(/^115\s*/, "")) : await guangyaApi_default.getVodDetailFromClink(targetLinks);
      }
      for (const p of PAN_PROVIDERS) {
        if (p.match(targetLinks)) {
          await ensurePanReadyByKeys([p.key], { throwOnInvalid: false });
          return await p.api.pushDetail([targetLinks], customVod);
        }
      }
      if (targetLinks.includes("http") || targetLinks.includes("file://")) {
        return JSON.stringify({
          list: [{
            vod_name: customVod?.vod_name || "直链播放",
            vod_play_from: "直链",
            vod_play_url: `播放$${targetLinks}`,
            vod_pic: customVod?.vod_pic || "https://img.icons8.com/color/480/video-playlist.png",
            vod_content: customVod?.vod_content || targetLinks
          }]
        });
      }
      throw new Error("不支持的推送链接");
    } else {
      throw new Error("不支持的参数类型");
    }
    mylog2("⚡ [pushDetail] 开始并发解析各网盘链接...");
    let lastError = null;
    const validEntries = Object.entries(linksObj).map(([key, val]) => [key, [...new Set([].concat(val).filter(Boolean))]]).filter(([_, list]) => list.length > 0);
    const cacheKey = JSON.stringify({
      entries: validEntries,
      vodName: customVod?.vod_name || ""
    });
    const cachedDetail = getPushDetailCache(cacheKey);
    if (cachedDetail) {
      mylog2("⚡ [pushDetail] 命中详情页缓存，直接返回");
      return cachedDetail;
    }
    const neededPanKeys = validEntries.map(([key]) => PAN_PROVIDERS.find((p) => key.toLowerCase().includes(p.key))?.key).filter(Boolean);
    await ensurePanReadyByKeys(neededPanKeys, { throwOnInvalid: false });
    const results = await Promise.all(
      validEntries.map(async ([key, val]) => {
        const linkList = [].concat(val).filter(Boolean);
        try {
          let res = null;
          const provider = PAN_PROVIDERS.find((p) => key.toLowerCase().includes(p.key));
          if (provider && provider.api?.detail_getVodPlayInfo_fromShareLinks) {
            res = await provider.api.detail_getVodPlayInfo_fromShareLinks(linkList, false);
          }
          if (typeof res === "string") {
            try {
              res = JSON.parse(res);
            } catch (e) {
            }
          }
          return res?.list || (Array.isArray(res) ? res : [res]);
        } catch (e) {
          mylog2(`❌ [pushDetail] 网盘 [${key}] 解析异常:`, e);
          lastError = e;
          return [];
        }
      })
    );
    const allVodList = results.flat().filter((v) => v && (v.vod_play_url || v.vod_play_from));
    mylog2(`📦 [pushDetail] 解析完成，有效视频源总数: ${allVodList.length}`);
    if (!allVodList.length) {
      throw lastError || new Error("未获取到有效视频");
    }
    let primary = allVodList[0];
    primary.vod_play_from = allVodList.map((v) => v.vod_play_from).filter(Boolean).join("$$$");
    primary.vod_play_url = allVodList.map((v) => v.vod_play_url).filter(Boolean).join("$$$");
    const contents = allVodList.map((v) => v.vod_content).filter(Boolean);
    primary.vod_content = contents.join("\n");
    let finalVod = primary;
    if (customVod && typeof customVod === "object") {
      finalVod = {
        ...primary,
        ...customVod,
        vod_play_from: primary.vod_play_from,
        vod_play_url: primary.vod_play_url
      };
      if (customVod.vod_content) {
        finalVod.vod_content = customVod.vod_content + "\n" + primary.vod_content;
      }
    }
    const resultStr = JSON.stringify({ list: [finalVod] });
    setPushDetailCache(cacheKey, resultStr);
    return resultStr;
  } catch (err) {
    mylog2("❌ [pushDetail] 错误:", err);
    return backErr(err);
  }
}
async function pushPlay(flag, id, vipFlags) {
  mylog2(`🔥 [pushPlay] 收到播放请求 -> flag: ${flag}, id: ${id}`);
  try {
    if (id.startsWith("http")) {
      mylog2("🌐 [pushPlay] 识别为直链播放");
      return JSON.stringify({ parse: 0, url: id });
    }
    const info = typeof id === "string" ? safeJsonParse(id) : id;
    if (flag.includes("光鸭")) {
      await ensurePanReadyByKeys(["guangya"]);
      mylog2("🦆 [pushPlay] 走光鸭播放逻辑");
      const fileName = info?.fileName || info?.n || "";
      if (flag.includes("光鸭离线") || fileName) {
        mylog2("⏳ [pushPlay] 触发后台异步番号字幕获取与刷新...", fileName);
        getPushSubsBykw(fileName).catch((err) => mylog2("后台获取字幕失败:", err));
      }
      return await guangyaApi_default.playGuangyaFromVideoFileInfo(info);
    }
    if (flag.includes("115磁")) {
      await ensurePanReadyByKeys(["115"]);
      mylog2("🧲 [pushPlay] 走115磁力播放逻辑");
      const fileName = info?.n || info?.fileName || "";
      if (fileName) {
        mylog2("⏳ [pushPlay] 触发115磁力后台异步番号字幕获取...", fileName);
        getPushSubsBykw(fileName).catch((err) => mylog2("后台获取字幕失败:", err));
      }
      return await api115_default.playVideoFromMyNewFile(info);
    }
    if (flag.includes("115")) {
      await ensurePanReadyByKeys(["115"]);
      mylog2("☁️ [pushPlay] 走115网盘播放逻辑");
      return await api115_default.playVideoFromDetailVideoInfo(info);
    }
    if (flag.includes("夸克")) {
      await ensurePanReadyByKeys(["quark"]);
      mylog2("🪐 [pushPlay] 走夸克播放逻辑");
      return await quarkApi_default.playQuarkVideoFromDetailVideoInfo(info, flag);
    }
    if (flag.includes("百度")) {
      await ensurePanReadyByKeys(["baidu"]);
      mylog2("🐾 [pushPlay] 走百度网盘播放逻辑");
      return await baiduApi_default.playBaiduVideoFromDetailVideoInfo(info);
    }
    if (flag.includes("UC") || flag.includes("uc")) {
      mylog2("⚡ [pushPlay] 走UC网盘播放逻辑");
      return await ucApi_default.play(info, flag);
    }
    for (const p of PAN_PROVIDERS) {
      if (flag.includes(p.name) || p.key && flag.toLowerCase().includes(p.key)) {
        mylog2(`🚀 [pushPlay] 走 ${p.name} 网盘播放逻辑`);
        return await p.api.play(info, flag);
      }
    }
    throw new Error("不支持的播放标识");
  } catch (err) {
    mylog2("❌ [pushPlay] 错误:", err);
    return backErr(err);
  }
}
async function panProxy(params) {
  return await quarkApi_default.proxyImg(params);
}

export {
  PAN_PROVIDERS,
  pushDetail,
  pushPlay,
  panProxy
};
