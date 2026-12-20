import {
  LocalCache,
  buildJsProxyUrl,
  formatVideoName,
  getMylog,
  isVideoOrMusic,
  safeJsonParse,
  sortVideoList
} from "./chunk-TXWO7RHH.js";

// ok影视js源/my/release/lib/quarkUnlimitedApi.js
var mylog = getMylog("夸克无限API");
var QUARK_PC_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch";
var QUARK_REFERER = "https://pan.quark.cn";
function parseCookieMap(cookieStr) {
  const map = /* @__PURE__ */ new Map();
  if (!cookieStr || typeof cookieStr !== "string") return map;
  for (const part of cookieStr.split(";")) {
    const idx = part.indexOf("=");
    if (idx > 0) {
      const k = part.slice(0, idx).trim();
      const v = part.slice(idx + 1).trim();
      if (k) map.set(k, v);
    }
  }
  return map;
}
function stringifyCookieMap(map) {
  return Array.from(map.entries()).map(([k, v]) => `${k}=${v}`).join("; ");
}
function normalizeCookie(cookieStr) {
  const map = parseCookieMap(cookieStr);
  return map.size ? stringifyCookieMap(map) : String(cookieStr || "").trim();
}
function classifyQuarkError(statusCode, data) {
  const status = Number(statusCode) || 502;
  const code = data?.code;
  const bizStatus = Number(data?.status);
  if (status >= 200 && status < 300 && !(bizStatus >= 400) && (code === void 0 || Number(code) === 0)) {
    return null;
  }
  const msg = String(data?.message || data?.msg || "");
  const isShareTokenErr = /s[ _-]?token|share[ _-]?fid[ _-]?token|分享.*凭证/i.test(msg) && /expir|invalid|失效|过期|无效/i.test(msg);
  const isAuthErr = !isShareTokenErr && (status === 401 || bizStatus === 401 || Number(code) === 31001 || /need[ _-]?login|auth.*expir|未登录|登录.*失效/i.test(msg));
  const kind = isShareTokenErr ? "share-token" : isAuthErr ? "auth" : status === 429 ? "rate-limit" : "upstream";
  const errMsg = isShareTokenErr ? "夸克分享凭证已失效" : isAuthErr ? "夸克无限登录状态失效，请检查 quarkcookie_novip.txt" : msg || `夸克上游请求失败 (HTTP ${status})`;
  const err = new Error(errMsg);
  err.kind = kind;
  err.statusCode = status >= 400 ? status : isAuthErr ? 401 : 502;
  err.bizStatus = Number.isFinite(bizStatus) ? bizStatus : void 0;
  err.providerCode = Number.isFinite(Number(code)) ? Number(code) : void 0;
  return err;
}
var quarkUnlimitedApi = {
  _cookie: "",
  _refreshPromise: null,
  _refreshCooldownUntil: 0,
  _lastFailedCookie: "",
  setCookie(cookie) {
    if (!cookie || typeof cookie !== "string") return "";
    this._cookie = normalizeCookie(cookie);
    LocalCache.set("quarkcookie_novip", this._cookie);
    return this._cookie;
  },
  getCookie() {
    return this._cookie || LocalCache.get("quarkcookie_novip") || LocalCache.get("quarkcookie") || "";
  },
  _hasDedicatedNoVipCookie() {
    return Boolean(this._cookie || LocalCache.get("quarkcookie_novip"));
  },
  _mergeSetCookie(respHeaders, expectedCookie, reqHost) {
    if (!respHeaders || typeof respHeaders !== "object") return;
    const rawSetCookie = respHeaders["set-cookie"] || respHeaders["Set-Cookie"];
    if (!rawSetCookie) return;
    const updates = /* @__PURE__ */ new Map();
    const lines = Array.isArray(rawSetCookie) ? rawSetCookie : [rawSetCookie];
    for (const line of lines) {
      const parts = String(line).split(";");
      const kvMatch = /^(__(?:puus|pus))=([^;]*)$/.exec(parts[0].trim());
      if (!kvMatch || !kvMatch[2]) continue;
      const domainPart = parts.slice(1).map((seg) => /^\s*domain=(.+)$/i.exec(seg)?.[1]?.trim().replace(/^\./, "").toLowerCase()).find(Boolean);
      if (domainPart && domainPart !== reqHost && domainPart !== "quark.cn") continue;
      updates.set(kvMatch[1], kvMatch[2]);
    }
    if (!updates.size) return;
    const current = this.getCookie();
    if (current !== expectedCookie) return;
    const map = parseCookieMap(current);
    for (const [k, v] of updates) {
      map.set(k, v);
    }
    const merged = stringifyCookieMap(map);
    if (merged && merged !== current && this._hasDedicatedNoVipCookie()) {
      this._cookie = merged;
      LocalCache.set("quarkcookie_novip", merged);
      mylog("【夸克无限】已从 Set-Cookie 自动同步最新凭证");
    }
  },
  async _refreshCookie(failedCookie) {
    const current = this.getCookie();
    if (failedCookie !== void 0 && normalizeCookie(failedCookie) !== normalizeCookie(current) && current) {
      return true;
    }
    if (this._refreshPromise) {
      return this._refreshPromise;
    }
    if (!current || current === this._lastFailedCookie && Date.now() < this._refreshCooldownUntil) {
      return false;
    }
    const baseCookie = current;
    this._refreshPromise = (async () => {
      const map = parseCookieMap(baseCookie);
      const oldPuus = map.get("__puus") || "";
      map.delete("__puus");
      const refreshUrl = "https://drive.quark.cn/1/clouddrive/config?pr=ucpro&fr=pc";
      const resp = await http(refreshUrl, {
        method: "get",
        headers: {
          "User-Agent": QUARK_PC_UA,
          "Referer": QUARK_REFERER,
          "Cookie": stringifyCookieMap(map)
        },
        timeout: 8e3
      });
      const status = Number(resp?.code !== void 0 && resp?.code !== "" ? resp.code : resp?.status) || 502;
      const rawContent = resp?.content ?? resp?.data ?? resp;
      const data = typeof rawContent === "string" ? safeJsonParse(rawContent) : rawContent;
      this._mergeSetCookie(resp?.headers, baseCookie, "drive.quark.cn");
      const err = classifyQuarkError(status, data);
      if (err) {
        mylog(`【夸克无限】刷新凭证失败: ${err.message}`);
        return false;
      }
      const newPuus = parseCookieMap(this.getCookie()).get("__puus") || "";
      const changed = Boolean(newPuus && newPuus !== oldPuus);
      mylog(`【夸克无限】刷新凭证完成 changed=${changed}`);
      return changed;
    })().catch((e) => {
      mylog(`【夸克无限】刷新凭证异常: ${e?.message || e}`);
      return false;
    }).finally(() => {
      this._refreshPromise = null;
      this._refreshCooldownUntil = Date.now() + 3e4;
      this._lastFailedCookie = this.getCookie();
    });
    return this._refreshPromise;
  },
  async _request(url, { method = "get", data, headers = {}, timeout = 1e4, retryAuth = false, download = false } = {}) {
    const ck = this.getCookie();
    const hostMatch = /^https?:\/\/([^/]+)/i.exec(url);
    const reqHost = hostMatch ? hostMatch[1].toLowerCase() : "drive-pc.quark.cn";
    const reqHeaders = {
      "User-Agent": QUARK_PC_UA,
      "Referer": QUARK_REFERER,
      ...headers,
      "Cookie": ck
    };
    const httpOpts = {
      method,
      headers: reqHeaders,
      timeout
    };
    if (method.toLowerCase() === "post" && data !== void 0) {
      httpOpts.postType = "json";
      httpOpts.data = data;
      if (!reqHeaders["Content-Type"]) {
        reqHeaders["Content-Type"] = "application/json; charset=utf-8";
      }
    }
    const resp = await http(url, httpOpts);
    if (!resp) {
      const netErr = new Error(`夸克无限网络响应为空: ${url}`);
      netErr.kind = "transport";
      throw netErr;
    }
    const status = Number(resp?.code !== void 0 && resp?.code !== "" ? resp.code : resp?.status) || 502;
    const rawContent = resp?.content !== void 0 ? resp.content : resp;
    const parsed = typeof rawContent === "string" ? safeJsonParse(rawContent) : rawContent;
    this._mergeSetCookie(resp?.headers, ck, reqHost);
    const err = classifyQuarkError(status, parsed);
    if (!err) {
      return { status, data: parsed, headers: resp?.headers || {} };
    }
    const isDownload403Or412 = [status, err.bizStatus].some((s) => s === 403 || s === 412);
    if (retryAuth && (err.kind === "auth" || download && err.kind !== "share-token" && isDownload403Or412)) {
      const refreshed = await this._refreshCookie(ck);
      if (refreshed) {
        return this._request(url, { method, data, headers, timeout, retryAuth: false, download });
      }
    }
    throw err;
  },
  async _acquireDlToken() {
    const now = Date.now();
    try {
      const res = await this._request(
        "https://drive-social-api.quark.cn/1/clouddrive/chat/conv/file/acquire_dl_token?pr=ucpro&fr=pc&sys=darwin&ve=3.19",
        {
          method: "post",
          data: {
            conversation_id: `300000${now}`,
            conversation_type: 3,
            msg_id: `${now}000`
          },
          timeout: 6e3,
          retryAuth: true,
          download: true
        }
      );
      const token = res?.data?.data?.token || res?.data?.token || res?.data?.data?.dl_token || "";
      if (token) {
        mylog("【夸克无限】成功获取 dl_token");
      } else {
        mylog(`【夸克无限】acquire_dl_token 未返回 token: ${JSON.stringify(res?.data)}`);
      }
      return token;
    } catch (e) {
      mylog(`【夸克无限】获取 dl_token 异常: ${e?.message || e}`);
      return "";
    }
  },
  async _refreshShareToken(shareId, passcode = "") {
    if (!shareId) return "";
    try {
      const res = await this._request(
        "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token?pr=ucpro&fr=pc",
        {
          method: "post",
          data: {
            pwd_id: shareId,
            passcode: passcode || ""
          },
          timeout: 8e3,
          retryAuth: true
        }
      );
      return res?.data?.data?.stoken || "";
    } catch (e) {
      mylog(`【夸克无限】刷新分享 stoken 失败: ${e?.message || e}`);
      return "";
    }
  },
  async _fetchDownloadUrl(info, stoken, dlToken, allowRetryShare = true) {
    const postData = {
      fids: [info.fid],
      fids_token: [info.share_fid_token || ""],
      pwd_id: info.shareId || "",
      stoken: stoken || "",
      speedup_session: "",
      ...dlToken ? { token: dlToken } : {}
    };
    const downloadEndpoints = [
      "https://drive-pc.quark.cn/1/clouddrive/file/download?pr=ucpro&fr=pc",
      "https://drive-h.quark.cn/1/clouddrive/share/sharepage/download?pr=ucpro&fr=pc",
      "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/download?pr=ucpro&fr=pc"
    ];
    let lastErrorMsg = "";
    for (const endpoint of downloadEndpoints) {
      try {
        mylog(`【夸克无限】请求免转存下载接口: ${endpoint}`);
        const res = await this._request(endpoint, {
          method: "post",
          data: postData,
          timeout: 1e4,
          retryAuth: true,
          download: true
        });
        const dlUrl = res?.data?.data?.[0]?.download_url || res?.data?.download_url || res?.data?.data?.download_url || "";
        if (/^https?:\/\//i.test(dlUrl)) {
          return dlUrl;
        }
        lastErrorMsg = res?.data?.message || res?.data?.msg || JSON.stringify(res?.data);
        mylog(`【夸克无限】接口 ${endpoint} 未返回有效 download_url: ${lastErrorMsg}`);
      } catch (err) {
        lastErrorMsg = err?.message || String(err);
        if (err?.kind === "share-token" && allowRetryShare && info.shareId) {
          mylog("【夸克无限】检测到分享 stoken 失效，尝试自动刷新 stoken 重试");
          const freshStoken = await this._refreshShareToken(info.shareId, info.passcode || "");
          if (freshStoken && freshStoken !== stoken) {
            return this._fetchDownloadUrl(info, freshStoken, dlToken, false);
          }
        }
        mylog(`【夸克无限】接口 ${endpoint} 请求失败: ${lastErrorMsg}`);
      }
    }
    throw new Error(`夸克无限线路：获取下载直链失败 (${lastErrorMsg || "所有候选接口响应异常"})`);
  },
  async play(videoInfo) {
    const info = typeof videoInfo === "string" ? JSON.parse(videoInfo) : videoInfo;
    const ck = this.getCookie();
    if (!ck) {
      throw new Error("夸克无限线路：未配置 quarkcookie_novip.txt 或 quarkcookie.txt");
    }
    if (!info?.fid || !info?.share_fid_token) {
      throw new Error("夸克无限线路：缺少 fid 或 share_fid_token");
    }
    mylog(`【夸克无限】开始获取免转存直链 fid=${info.fid}`);
    let stoken = info.stoken || "";
    if (!stoken && info.shareId) {
      stoken = await this._refreshShareToken(info.shareId, info.passcode || "");
    }
    const dlToken = await this._acquireDlToken();
    const dlUrl = await this._fetchDownloadUrl(info, stoken, dlToken, true);
    mylog("【夸克无限】成功获取免转存直链");
    const playHeader = {
      "User-Agent": QUARK_PC_UA,
      "Cookie": this.getCookie(),
      "Referer": QUARK_REFERER,
      "X-Multi-Thread": "16"
    };
    return JSON.stringify({ parse: 0, url: dlUrl, header: playHeader });
  }
};
var quarkUnlimitedApi_default = quarkUnlimitedApi;

// ok影视js源/my/release/lib/quarkApi.js
var CacheFolder = "ftv-cache";
var mylog2 = getMylog("夸克API");
var UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";
function toQuery(obj) {
  let arr = [];
  for (let k in obj) {
    if (obj[k] !== void 0 && obj[k] !== null) {
      arr.push(k + "=" + encodeURIComponent(obj[k]));
    }
  }
  return arr.join("&");
}
async function safeReq(url, options = {}) {
  const response = await http(url, {
    method: "get",
    ...options,
    headers: {
      "User-Agent": UA,
      ...options.headers || {}
    }
  });
  if (!response) {
    throw new Error(`夸克网盘网络响应为空: ${url}`);
  }
  let content = safeJsonParse(response.content || response);
  const statusCode = response.code !== void 0 && response.code !== "" ? Number(response.code) || response.code : response.status || 200;
  if (statusCode === 401 || content?.status === 401 || content?.code === 401) {
    throw new Error("夸克网盘：Cookie 已失效 (401)，请重新登录");
  }
  return {
    status: statusCode,
    code: statusCode,
    headers: response.headers || {},
    data: content
  };
}
function getBestPlayUrl(videoList) {
  if (!Array.isArray(videoList) || videoList.length === 0) return null;
  const priority = ["4k", "2k", "super", "high", "normal", "low"];
  for (const res of priority) {
    const target = videoList.find((v) => v.resolution === res && v.video_info?.url);
    if (target) {
      return {
        resolution: target.resolution,
        url: target.video_info.url
      };
    }
  }
  const fallback = videoList.find((v) => v.video_info?.url);
  return fallback ? { resolution: fallback.resolution, url: fallback.video_info.url } : null;
}
function pruneCookie(cookieStr) {
  if (!cookieStr) return "";
  const keepKeys = ["__puus", "_UP_A4A_VT_", "ctoken", "tfstk"];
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
async function refreshQuarkPuusDirectly(currentCookie) {
  if (!currentCookie) return "";
  const refreshUrl = `https://drive-pc.quark.cn/1/clouddrive/devices/ever_login?pr=ucpro&fr=pc&uc_param_str=&device_platform=PC_APP`;
  const resObj = await safeReq(refreshUrl, {
    method: "GET",
    headers: {
      "User-Agent": UA,
      "Cookie": currentCookie,
      "Referer": "https://pan.quark.cn/"
    }
  });
  if (!resObj) return pruneCookie(currentCookie);
  if (resObj.data && resObj.data.status === 401) {
    mylog2("❌ Cookie 已彻底失效 (401)");
    return "";
  }
  const resHeaders = resObj.headers || {};
  const setCookieHeader = resHeaders["set-cookie"] || resHeaders["Set-Cookie"] || "";
  let workingCookie = currentCookie;
  if (setCookieHeader) {
    const cookiesToProcess = Array.isArray(setCookieHeader) ? setCookieHeader : [setCookieHeader];
    cookiesToProcess.forEach((cookieLine) => {
      const match = cookieLine.match(/__puus=([^;]+)/);
      if (match && match[1]) {
        const newPuus = match[1];
        const currentPuusMatch = workingCookie.match(/__puus=([^;]+)/);
        const currentPuus = currentPuusMatch ? currentPuusMatch[1] : "";
        if (newPuus !== currentPuus) {
          mylog2(`🎉 成功换取新 __puus`);
          const regex = new RegExp(`(__puus=)[^;]*`);
          workingCookie = regex.test(workingCookie) ? workingCookie.replace(regex, `$1${newPuus}`) : `${workingCookie}; __puus=${newPuus}`;
        }
      }
    });
  }
  return pruneCookie(workingCookie);
}
var quarkApi = {
  // ---------------- 全局配置开关 ----------------
  // false: 默认值，只展示 4K/最高画质（线路简洁，加载速度快）
  // true : 开启全画质线路展示（4K, 2K, 1080P, 720P, 标清）
  ENABLE_ALL_RESOLUTIONS: false,
  // ----------------------------------------------
  _cookie: "",
  _lastRefreshTime: 0,
  _refreshInterval: 15 * 60 * 1e3,
  host: "https://pan.quark.cn/",
  ua: UA,
  resNameMap: {
    "4k": "4K",
    "super": "超清",
    "high": "高清",
    "low": "标清"
  },
  buildProxyImgUrl(imgUrl, siteKey = "我的网盘") {
    if (!imgUrl) return "";
    return buildJsProxyUrl({ url: imgUrl }, siteKey);
  },
  async proxyImg(params) {
    const targetUrl = params?.url || "";
    if (!targetUrl) return [400, "text/plain", "missing url"];
    try {
      const headers = await this.getHeaders();
      const res = await http(targetUrl, {
        method: "GET",
        headers,
        buffer: 2
      });
      const ct = res?.headers?.["content-type"] || "image/jpeg";
      return [res?.code || 200, ct, res?.content || "", {}, 1];
    } catch (e) {
      return [500, "text/plain", e.message || "proxy error"];
    }
  },
  isQuarkShareLink(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    return /pan\.quark\.cn\/s\/[a-zA-Z0-9]+/i.test(url.trim());
  },
  isShareLink(url) {
    return this.isQuarkShareLink(url);
  },
  async pushDetail(quarkLinks, customVod = {}) {
    const links = Array.isArray(quarkLinks) ? quarkLinks : [quarkLinks];
    const playInfo = await this.detail_getVodPlayInfo_fromShareLinks(links);
    if (!playInfo) return JSON.stringify({ list: [] });
    const vod = {
      ...playInfo,
      ...customVod,
      vod_play_from: playInfo.vod_play_from || customVod.vod_play_from || "",
      vod_play_url: playInfo.vod_play_url || customVod.vod_play_url || "",
      vod_content: [customVod.vod_content, playInfo.vod_content].filter(Boolean).join("\n")
    };
    return JSON.stringify({ list: [vod] });
  },
  async setNoVipCookie(noVipCookie) {
    return quarkUnlimitedApi_default.setCookie(noVipCookie);
  },
  getNoVipCookie() {
    return quarkUnlimitedApi_default.getCookie();
  },
  async play(videoInfo, flag = "") {
    const info = typeof videoInfo === "string" ? JSON.parse(videoInfo) : videoInfo;
    if (info?.mode === "unlimited" || String(flag).includes("无限")) {
      try {
        return await quarkUnlimitedApi_default.play(info);
      } catch (e) {
        mylog2(`【夸克无限】免转存获取失败，自动回退转存播放: ${e?.message || e}`);
      }
    }
    return await this.playQuarkVideoFromDetailVideoInfo(videoInfo);
  },
  // 详情页
  async detail_getVodPlayInfo_fromShareLinks(quarkLinks) {
    let result = {
      vod_name: "",
      vod_play_from: "",
      vod_play_url: "",
      vod_content: ""
    };
    let playFromList = [];
    let playUrlList = [];
    let movieName = "";
    let linkandStokens = await this.batchCheckValidShareLinks(quarkLinks);
    mylog2({ linkandStokens });
    if (linkandStokens.length == 0) {
      return;
    }
    quarkLinks = linkandStokens.map((i) => i.link);
    mylog2("【详情页】开始并发处理有效quarkLinks:", JSON.stringify(quarkLinks));
    const shareResults = await Promise.all(
      quarkLinks.map(async (shareLink, i) => {
        mylog2(`【处理链接 ${i + 1}/${quarkLinks.length}】: ${shareLink}`);
        const { shareId } = extractQuarkShareInfo(shareLink);
        const stoken = linkandStokens?.[i]?.stoken;
        if (!shareId || !stoken) return null;
        try {
          const shareVideoInfo = await quarkApi.getShareDetail(shareId, stoken);
          return { i, shareLink, shareVideoInfo };
        } catch (e) {
          mylog2(`【处理链接 ${i + 1} 失败】: ${shareLink}`, e?.message || e);
          return null;
        }
      })
    );
    for (const item of shareResults) {
      if (!item) continue;
      const { i, shareLink, shareVideoInfo } = item;
      if (!movieName) {
        movieName = shareVideoInfo?.movieName || "未知视频";
      }
      const videos = shareVideoInfo?.list;
      if (videos && videos.length > 0) {
        result.vod_content += shareLink + "\n";
        const sortedVideos = sortVideoList(videos);
        const resolutions = this.ENABLE_ALL_RESOLUTIONS ? Object.keys(this.resNameMap) : ["4k"];
        for (const resKey of resolutions) {
          let currentResUrls = [];
          for (const v of sortedVideos) {
            let videoInfoObj = {
              fid: v.fid,
              share_fid_token: v.share_fid_token,
              pdir_fid: v.pdir_fid,
              shareId: v.shareId,
              stoken: v.stoken
            };
            if (this.ENABLE_ALL_RESOLUTIONS) {
              videoInfoObj.res = resKey;
            }
            let videoInfoStr = JSON.stringify(videoInfoObj);
            const videoName = formatVideoName(v.file_name, v.size);
            currentResUrls.push(`${videoName}$${videoInfoStr}`);
          }
          if (currentResUrls.length > 0) {
            playUrlList.push(currentResUrls.join("#"));
            const basePrefix = quarkLinks.length > 1 ? `夸克#${i + 1}` : "夸克";
            const countTag = `(${sortedVideos.length})`;
            const resLabel = this.ENABLE_ALL_RESOLUTIONS ? `-${this.resNameMap[resKey]}` : "";
            const playFromTag = `${basePrefix} ${countTag}${resLabel}`;
            playFromList.push(playFromTag);
            mylog2(`画质线路生成] 标签: "${playFromTag}", 包含资源数: ${currentResUrls.length}`);
            if (!this.ENABLE_ALL_RESOLUTIONS && this.getNoVipCookie()) {
              const unlimitedUrls = sortedVideos.map((v) => {
                const uObj = {
                  fid: v.fid,
                  share_fid_token: v.share_fid_token,
                  pdir_fid: v.pdir_fid,
                  shareId: v.shareId,
                  stoken: v.stoken,
                  mode: "unlimited"
                };
                return `${formatVideoName(v.file_name, v.size)}$${JSON.stringify(uObj)}`;
              });
              const unlimitedTag = `${quarkLinks.length > 1 ? `夸克(无限)#${i + 1}` : "夸克(无限)"} ${countTag}`;
              playFromList.push(unlimitedTag);
              playUrlList.push(unlimitedUrls.join("#"));
            }
          }
        }
      }
    }
    result = {
      ...result,
      vod_name: movieName || "夸克视频",
      vod_play_from: playFromList.join("$$$"),
      vod_play_url: playUrlList.join("$$$")
    };
    return result;
  },
  async playQuarkVideoFromDetailVideoInfo(videoInfo) {
    const info = typeof videoInfo === "string" ? JSON.parse(videoInfo) : videoInfo;
    if (info?.mode === "unlimited") {
      try {
        return await quarkUnlimitedApi_default.play(info);
      } catch (e) {
        mylog2(`【夸克无限】免转存获取失败，自动回退转存播放: ${e?.message || e}`);
      }
    }
    const finalResolution = info?.res || info?.resolution || info?.video_max_resolution || "4k";
    const cacheFolderFid = this._cacheFolderFid || (this._cacheFolderFid = await quarkApi.createFolder(CacheFolder));
    const newFid = await quarkApi.save({
      fid: info.fid,
      share_fid_token: info.share_fid_token,
      pdir_fid: info.pdir_fid || "0",
      shareId: info.shareId,
      stoken: info.stoken,
      to_pdir_fid: cacheFolderFid
    });
    mylog2(`【转存成功】新 FID: ${newFid} | 目标分辨率: ${finalResolution}`);
    const allUrls = await quarkApi.getPlayUrl(newFid);
    if (!allUrls || allUrls.length === 0) {
      throw new Error("夸克网盘：获取播放链接失败,allUrls 为空");
    }
    let targetVideo = allUrls?.find((v) => v.resolution === finalResolution && v.video_info?.url);
    let playUrl = targetVideo?.video_info?.url || allUrls[0]?.video_info?.url;
    if (!playUrl) {
      throw new Error("夸克网盘：直链获取失败");
    }
    const header = {
      "User-Agent": quarkApi.ua,
      "Cookie": await quarkApi.getCookie(),
      "Referer": "https://pan.quark.cn/"
    };
    return JSON.stringify({ parse: 0, url: playUrl, header });
  },
  async playQuarkVideoFromMyFid(myFid, useProxy = true) {
    if (!myFid || typeof myFid !== "string") {
      throw new Error("无效的 FID 参数");
    }
    const allUrls = await quarkApi.getPlayUrl(myFid);
    let targetVideo = getBestPlayUrl(allUrls);
    const playUrl = targetVideo?.url || "";
    if (!playUrl) {
      throw new Error("直连获取失败，可能是 Cookie 过期或网络问题");
    }
    const header = await quarkApi.getHeaders();
    mylog2("playQuarkVideoFromMyFid playUrl ", playUrl);
    if (!useProxy) return { url: playUrl, header };
    return JSON.stringify({ parse: 0, url: playUrl, header });
  },
  /**
      * 内部方法：统一更新内存与本地持久化缓存（仅保留必要字段）
      */
  setlocalCookie(updatedCookie) {
    const cleanCookie = pruneCookie(updatedCookie);
    this._cookie = cleanCookie;
    if (cleanCookie) {
      LocalCache.set("quarkcookie", cleanCookie);
      LocalCache.set("quarkcookie_at", String(this._lastRefreshTime || Date.now()));
    } else {
      LocalCache.set("quarkcookie", "");
      LocalCache.set("quarkcookie_at", "0");
      this._lastRefreshTime = 0;
      mylog2(`🧹 Cookie 已清空`);
    }
  },
  /**
   * 外部配置/更新入口：强制校验新配置并更新
   */
  async setCookie(configCookie) {
    mylog2("尝试设置/更新配置 Cookie...");
    let targetCookie = "";
    const cachedCk = LocalCache.get("quarkcookie");
    const cachedAt = Number(LocalCache.get("quarkcookie_at") || 0);
    if (configCookie && cachedCk && pruneCookie(configCookie) === cachedCk && Date.now() - cachedAt < this._refreshInterval) {
      this._cookie = cachedCk;
      this._lastRefreshTime = cachedAt;
      mylog2("⚡ 配置未变且本地缓存仍在有效窗口内，跳过 puus 刷新");
      return;
    }
    if (configCookie) {
      targetCookie = await refreshQuarkPuusDirectly(configCookie);
    }
    if (!targetCookie) {
      const localCk = LocalCache.get("quarkcookie");
      if (localCk && localCk !== configCookie) {
        mylog2("传入的 Cookie 无效，尝试回退使用本地缓存...");
        targetCookie = await refreshQuarkPuusDirectly(localCk);
      }
    }
    if (targetCookie) {
      this._lastRefreshTime = Date.now();
      this.setlocalCookie(targetCookie);
      mylog2("✅ Cookie 已成功配置并生效:", targetCookie);
    } else {
      this.setlocalCookie("");
      mylog2("❌ 警告：无法获取有效的 Cookie，请检查配置或重新登录！");
    }
  },
  /**
   * 获取最新可用 Cookie（带 15 分钟节流，防频繁发网络请求触发风控）
   */
  async getCookie() {
    let ck = this._cookie || LocalCache.get("quarkcookie");
    if (!ck) {
      mylog2("⚠️ 内存与本地缓存中均无 Cookie");
      return "";
    }
    const now = Date.now();
    if (this._cookie && now - this._lastRefreshTime < this._refreshInterval) {
      return this._cookie;
    }
    const cachedAt = Number(LocalCache.get("quarkcookie_at") || 0);
    if (!this._cookie && ck && now - cachedAt < this._refreshInterval) {
      this._cookie = ck;
      this._lastRefreshTime = cachedAt;
      mylog2("⚡ 命中本地 Cookie 快照，跳过 puus 刷新");
      return ck;
    }
    const validCk = await refreshQuarkPuusDirectly(ck);
    if (validCk) {
      this._lastRefreshTime = now;
      if (validCk !== this._cookie) {
        this.setlocalCookie(validCk);
      }
      return validCk;
    } else {
      this.setlocalCookie("");
      return "";
    }
  },
  async getHeaders() {
    return {
      "User-Agent": this.ua,
      "Cookie": await this.getCookie(),
      "Referer": `${this.host}`
    };
  },
  async checkCookie() {
    const ck = await this.getCookie();
    if (!ck) return { valid: false, msg: "未配置或 Cookie 已失效(401)" };
    try {
      const url = `https://drive-pc.quark.cn/1/clouddrive/member?pr=ucpro&fr=pc&uc_param_str=&fetch_subscribe=true&_ch=home&fetch_identity=true`;
      const resObj = await safeReq(url, { method: "GET", headers: await this.getHeaders() });
      if (resObj?.data?.status === 401 || resObj?.data?.code === 401) {
        return { valid: false, msg: "Cookie 已失效 (401)" };
      }
      return { valid: true, msg: "有效" };
    } catch (e) {
      return { valid: false, msg: e.message || "校验失败" };
    }
  },
  async getvip() {
    if (!quarkApi._cookie) return "";
    const url = `https://drive-pc.quark.cn/1/clouddrive/member?pr=ucpro&fr=pc&uc_param_str=&fetch_subscribe=true&_ch=home&fetch_identity=true`;
    const resObj = await safeReq(url, {
      method: "GET",
      headers: await quarkApi.getHeaders()
    });
    return resObj?.data?.data?.member_type || "";
  },
  async getstoken(shareLink) {
    const { shareId, password = "" } = extractQuarkShareInfo(shareLink);
    if (!shareId) return { stoken: "", msg: "未找到有效的 shareId" };
    let tokenUrl = `https://drive-h.quark.cn/1/clouddrive/share/sharepage/token?pr=ucpro&fr=pc&uc_param_str=`;
    const postData = { "pwd_id": shareId, "passcode": password };
    const headers = await quarkApi.getHeaders();
    let resObj = await safeReq(tokenUrl, {
      method: "POST",
      headers,
      data: postData
    });
    const tokenData = resObj?.data;
    let stoken = tokenData?.data?.stoken || "";
    return {
      stoken,
      msg: tokenData?.message || ""
    };
  },
  async checkIfExitTargetFolder(folderName = "ftv-cache", pdirFid = "0") {
    const url = `https://drive-pc.quark.cn/1/clouddrive/file/sort?pr=ucpro&fr=pc&uc_param_str=&pdir_fid=0&_page=1&_size=50&_fetch_total=1&_fetch_sub_dirs=0&_sort=file_type:asc,updated_at:desc&fetch_all_file=1&fetch_risk_file_name=1`;
    let resObj = await safeReq(url, { method: "GET", headers: await quarkApi.getHeaders() });
    const list = resObj?.data?.data?.list || [];
    const targetFolder = list.find((item) => item.dir && item.file_name === folderName);
    return targetFolder ? targetFolder.fid : "";
  },
  async createFolder(folderName, pdirFid = "0") {
    const fid = await quarkApi.checkIfExitTargetFolder(folderName, pdirFid);
    if (fid) {
      mylog2(` 删除已存在的文件夹: ${folderName}`);
      await this.delete([fid]);
    }
    let url = `https://drive-pc.quark.cn/1/clouddrive/file?pr=ucpro&fr=pc&uc_param_str=`;
    let postData = {
      "pdir_fid": pdirFid,
      "file_name": folderName,
      "dir_path": "",
      "dir_init_lock": false
    };
    let resObj = await safeReq(url, { method: "POST", headers: await quarkApi.getHeaders(), data: postData });
    const resData = resObj?.data;
    if (resData?.status === 200 && resData?.code === 0 && resData?.data) {
      return resData.data.fid;
    }
    throw new Error(`夸克网盘创建文件夹失败: ${resData?.message || "未知错误"}`);
  },
  async getFolderFilesFidList(folderName = "ftv-cache") {
    const folderFid = await quarkApi.checkIfExitTargetFolder(folderName);
    if (folderFid) {
      const url = `https://drive-pc.quark.cn/1/clouddrive/file/sort?pr=ucpro&fr=pc&uc_param_str=&pdir_fid=${folderFid}&_page=1&_size=50&_fetch_total=1&_fetch_sub_dirs=0&_sort=file_type:asc,updated_at:desc&fetch_all_file=1&fetch_risk_file_name=1`;
      let resObj = await safeReq(url, { method: "GET", headers: await quarkApi.getHeaders() });
      let list = resObj?.data?.data?.list || [];
      return list.map((i) => ({ file_name: i.file_name, fid: i.fid, dir: i.dir }));
    }
    return [];
  },
  async getMyRootQuarkFiles(folderFid = "0", page = 1, size = 50) {
    if (!folderFid) return [];
    const url = `https://drive-pc.quark.cn/1/clouddrive/file/sort?pr=ucpro&fr=pc&uc_param_str=&pdir_fid=${folderFid}&_page=${page}&_size=${size}&_fetch_total=1&_fetch_sub_dirs=0&_sort=file_type:asc,updated_at:desc&fetch_all_file=1&fetch_risk_file_name=1`;
    let resObj = await safeReq(url, { method: "GET", headers: await quarkApi.getHeaders() });
    const resData = resObj?.data;
    if (resData && resData.status !== 200 && resData.message) {
      throw new Error(`夸克网盘获取文件失败: ${resData.message}`);
    }
    return resData?.data?.list || [];
  },
  async delete(filelist) {
    if (!Array.isArray(filelist) || filelist.length === 0) return false;
    let url = `https://drive-pc.quark.cn/1/clouddrive/file/delete?pr=ucpro&fr=pc&uc_param_str=`;
    let postData = { "action_type": 2, "filelist": filelist, "exclude_fids": [] };
    let resObj = await safeReq(url, { method: "POST", headers: await quarkApi.getHeaders(), data: postData });
    const resData = resObj?.data;
    return resData?.status === 200 && resData?.code === 0;
  },
  async getShareDetail(shareId, stoken) {
    const back = { movieName: "", list: [] };
    const buildUrl = (targetFid) => {
      let params = {
        "pr": "ucpro",
        "fr": "pc",
        "uc_param_str": "",
        "ver": "2",
        "pwd_id": shareId,
        "stoken": stoken,
        "pdir_fid": targetFid,
        "force": "0",
        "_page": "1",
        "_size": "200",
        "_sort": "file_type:asc,file_name:asc"
      };
      return `https://drive-h.quark.cn/1/clouddrive/share/sharepage/detail?${toQuery(params)}`;
    };
    const folderWorker = async (currentFid, queue) => {
      let url = buildUrl(currentFid);
      let resObj = await safeReq(url, { method: "GET", headers: await quarkApi.getHeaders() });
      const resData = resObj?.data;
      if (!resData || resData.status !== 200 || resData.code !== 0) {
        throw new Error(resData?.message || resData?.msg || "获取分享详情失败");
      }
      let items = resData.data?.list || [];
      for (let item of items) {
        if (item.dir) {
          if (!back.movieName || currentFid === "0") {
            back.movieName = item.file_name;
          }
          queue.push(item.fid);
        } else {
          if (isVideoOrMusic(item.file_name)) {
            const videoItem = {
              fid: item.fid,
              file_name: item.file_name,
              pdir_fid: item.pdir_fid,
              size: item.size,
              share_fid_token: item.share_fid_token || "",
              video_max_resolution: item.video_max_resolution || "4k",
              dir: false,
              file: true,
              shareId,
              stoken
            };
            back.list.push(videoItem);
          }
        }
      }
      return false;
    };
    let folderQueue = ["0"];
    mylog2(`【getShareDetail】启动并发队列扫描...`);
    await limitConcurrencyQueue(folderQueue, folderWorker);
    if (back.movieName === "" && back.list.length > 0) {
      back.movieName = back.list[0].file_name.replace(/\.(mp4|mkv|flv|avi|mov|m3u8)$/i, "");
      mylog2(`【getShareDetail】未匹配到目录名，由首个视频名推导影片名: ${back.movieName}`);
    }
    mylog2(`【getShareDetail】扫描结束 | 推荐影片名: "${back.movieName}" | 提取视频总数: ${back.list.length}`);
    return back;
  },
  async save(options) {
    let url = `https://drive-h.quark.cn/1/clouddrive/share/sharepage/save?pr=ucpro&fr=pc&uc_param_str=`;
    const { fid, share_fid_token, pdir_fid, shareId, stoken, to_pdir_fid = "0" } = options;
    let postData = { "fid_list": [fid], "fid_token_list": [share_fid_token], "pdir_fid": pdir_fid, "pwd_id": shareId, "scene": "link", "stoken": stoken, "to_pdir_fid": to_pdir_fid };
    let resObj = await safeReq(url, { method: "POST", headers: await quarkApi.getHeaders(), data: postData });
    mylog2(`【save】转存响应: ${JSON.stringify(resObj)}`);
    const resData = resObj?.data;
    if (resData?.code === 0 && resData?.data) {
      let taskResp = resData.data.task_resp;
      if (taskResp?.code === 0 && taskResp?.data) {
        let innerData = taskResp.data;
        let saveAsFids = innerData.save_as?.save_as_top_fids || innerData.save_as?.save_as_select_top_fids || [];
        if (saveAsFids.length > 0) {
          return saveAsFids[0];
        }
      }
    }
    throw new Error(`夸克网盘转存失败: ${resData?.message || "未知错误"}`);
  },
  async getPlayUrl(myFid) {
    let url = `https://drive-pc.quark.cn/1/clouddrive/file/v2/play?pr=ucpro&fr=pc&uc_param_str=`;
    let postData = { fid: myFid, resolutions: "normal,low,high,super,2k,4k", supports: "fmp4" };
    let resObj = await safeReq(url, { method: "POST", headers: await quarkApi.getHeaders(), data: postData });
    const resData = resObj?.data;
    if (resData?.status === 200 && resData?.code === 0 && resData?.data) {
      const videoList = resData.data.video_list || [];
      return videoList.map((item) => ({ ...item, file_name: resData.data.file_name }));
    }
    throw new Error(resData?.message || "获取播放链接失败");
  },
  async checkIfExitVideosFromShareLink(shareLink) {
    const { shareId } = extractQuarkShareInfo(shareLink);
    if (!shareId) return false;
    const { stoken } = await quarkApi.getstoken(shareLink);
    if (!stoken) return false;
    const buildUrl = (targetFid) => {
      let params = {
        "pr": "ucpro",
        "fr": "pc",
        "uc_param_str": "",
        "ver": "2",
        "pwd_id": shareId,
        "stoken": stoken,
        "pdir_fid": targetFid,
        "force": "0",
        "_page": "1",
        "_size": "200",
        "_sort": "file_type:asc,file_name:asc"
      };
      return `https://drive-h.quark.cn/1/clouddrive/share/sharepage/detail?${toQuery(params)}`;
    };
    const folderWorker = async (currentFid, queue) => {
      let url = buildUrl(currentFid);
      let resObj = await safeReq(url, { method: "GET", headers: await quarkApi.getHeaders() });
      const resData = resObj?.data;
      if (!resData || resData.status !== 200 || resData.code !== 0) return false;
      let items = resData.data?.list || [];
      for (let item of items) {
        if (item.dir) {
          queue.push(item.fid);
        } else if ((item.file_type + "").includes("video") || item.obj_category === "video") {
          return true;
        }
      }
      return false;
    };
    let folderQueue = ["0"];
    return await limitConcurrencyQueue(folderQueue, folderWorker);
  },
  async batchCheckValidShareLinks(shareLinks) {
    const promises = shareLinks.map(async (link) => {
      const { stoken, msg } = await quarkApi.getstoken(link);
      return { link, stoken, msg };
    });
    const results = await Promise.all(promises);
    mylog2("batchCheckValidShareLinks", results);
    let res = results.filter((item) => item?.stoken);
    if (res.length === 0) {
      throw new Error(results.findLast((item) => !item?.stoken)?.msg || "无有效的分享链接");
    }
    return res;
  }
};
function extractQuarkShareInfo(shareurl) {
  if (!shareurl) return { shareId: "", password: "" };
  const idMatch = shareurl.match(/\/s\/([^/?#]+)/);
  const shareId = idMatch ? idMatch[1] : "";
  let password = "";
  const pwdParamMatch = shareurl.match(/[?&]pwd=([a-zA-Z0-9]{4,6})(?=[&#]|$)/);
  if (pwdParamMatch) {
    password = pwdParamMatch[1];
  }
  return { shareId, password };
}
async function limitConcurrencyQueue(queue, workerFn, batchSize = 10, delay = 50) {
  while (queue.length > 0) {
    const batch = [];
    while (batch.length < batchSize && queue.length > 0) {
      batch.push(queue.shift());
    }
    const results = await Promise.all(
      batch.map((item) => workerFn(item, queue))
    );
    if (results.includes(true)) {
      return true;
    }
    if (queue.length > 0 && delay > 0) {
      await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }
  return false;
}
var quarkApi_default = quarkApi;

export {
  quarkApi_default
};
