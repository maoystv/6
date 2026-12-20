import {
  quarkApi_default
} from "./chunk-P27DEOPF.js";
import {
  LocalCache,
  VIDEO_REGEX,
  backErr,
  detectSrcRoot,
  formatSize,
  formatVideoName,
  getMylog,
  maskCookieString,
  safeJsonParse,
  sortVideoList
} from "./chunk-TXWO7RHH.js";

// ok影视js源/my/release/lib/api115.js
var mylog = getMylog("115api");
var request = async (url, options = {}) => {
  let res = await http(url, {
    method: "get",
    ...options,
    headers: api.getHeaders(options.headers || {})
  });
  let data = safeJsonParse(res?.content);
  if (!data) {
    throw new Error("115网盘：响应解析失败，未能获取有效 JSON 数据");
  }
  if (data?.state === false || data?.error) {
    mylog(data);
    throw new Error(data.error || "115网盘请求失败");
  }
  return data;
};
var DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 115Browser/36.0.1 Chromium/125.0";
var api = {
  _cookie: "",
  _password: "",
  setPassword(pwd) {
    this._password = (pwd || "").toString().replace(/[\r\n]/g, "").trim();
    LocalCache.set("api115_password", this._password);
    if (this._password) {
      mylog("✅ 115 回收站安全密码已配置生效");
    }
  },
  getPassword() {
    if (!this._password) {
      this._password = LocalCache.get("api115_password") || "";
    }
    return this._password;
  },
  setCookie(newCookie) {
    this._cookie = (newCookie || "").replace(/[\r\n]/g, "").trim();
    LocalCache.set("api115_cookie", this._cookie);
    if (this._cookie) {
      mylog("✅ 115 Cookie 已配置生效:", this._cookie);
    }
  },
  getCookie() {
    if (!this._cookie) {
      this._cookie = LocalCache.get("api115_cookie") || "";
    }
    return this._cookie;
  },
  async checkCookie() {
    const cookie = this.getCookie();
    if (!cookie) return { valid: false, msg: "未配置 Cookie" };
    try {
      const url = `https://webapi.115.com/files?aid=1&cid=0&limit=1&format=json`;
      const res = await request(url, { method: "GET" });
      if (res?.state === false || res?.error) {
        return { valid: false, msg: res.error || "登录超时，请重新登录。" };
      }
      return { valid: true, msg: "有效" };
    } catch (err) {
      return { valid: false, msg: err.message || "Cookie 校验失败" };
    }
  },
  getHeaders(extraHeaders = {}) {
    return {
      "User-Agent": DEFAULT_USER_AGENT,
      "cookie": this.getCookie(),
      ...extraHeaders
    };
  },
  // 判断是否为有效的 115 网盘分享链接
  is115ShareLink(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    const pattern = /^https?:\/\/(?:[a-zA-Z0-9-]+\.)*(?:115\.com|115cdn\.com|anxia\.com)\/s\/[a-zA-Z0-9]+(?:\?.*)?$/i;
    return pattern.test(url.trim());
  },
  /**
   * 妥善处理缓存文件夹与回收站的清理逻辑
   * @param {boolean} forceRecreate 是否强制清理旧文件夹并新建
   */
  async purgeAndGetCacheFolder(forceRecreate = true) {
    const folderName = "ftv-cache";
    let cacheFolderCid = await this.getCacheFolder();
    if (cacheFolderCid && forceRecreate) {
      try {
        mylog("正在删除旧 ftv-cache 缓存文件夹, CID:", cacheFolderCid);
        await this.delete(cacheFolderCid, "0");
        cacheFolderCid = null;
      } catch (delErr) {
        mylog("删除旧缓存文件夹遇到异常，跳过并尝试复用或重建:", delErr?.message || delErr);
      }
    }
    if (!cacheFolderCid) {
      mylog("正在新建全新的 ftv-cache 缓存文件夹...");
      const url = "https://webapi.115.com/files/add";
      const body = `pid=0&cname=${encodeURIComponent(folderName)}`;
      const h = this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded" });
      const resJson = await request(url, {
        method: "post",
        headers: h,
        body
      });
      if (resJson?.error) {
        throw new Error(`创建缓存文件夹失败: ${resJson.error}`);
      }
      cacheFolderCid = resJson?.cid || "";
      mylog("全新 ftv-cache 创建成功, CID:", cacheFolderCid);
    }
    try {
      await this.cleanRecycleBinTarget(folderName);
    } catch (cleanErr) {
      mylog("清理回收站异常，忽略:", cleanErr?.message || cleanErr);
    }
    return cacheFolderCid;
  },
  /**
   * 彻底清空回收站中包含 targetName 的所有记录
   */
  async cleanRecycleBinTarget(targetName = "ftv-cache") {
    const rids = await this.getRecycleBinTargetRids(targetName);
    if (rids && rids.length > 0) {
      mylog(`查找到回收站待清理的 ${targetName} 记录共 ${rids.length} 条，发起精清...`);
      await this.clean(rids);
    } else {
      mylog("回收站无符合条件的废弃缓存文件夹");
    }
  },
  async getRecycleBinTargetRids(targetName = "ftv-cache") {
    const url = "https://webapi.115.com/rb?aid=7&cid=0&offset=0&limit=100&source=&format=json";
    const resJson = await request(url, {
      method: "GET",
      headers: this.getHeaders()
    });
    const list = resJson?.data || [];
    return list.filter((item) => item.file_name && item.file_name.includes(targetName)).map((item) => item.id);
  },
  async clean(rids = []) {
    try {
      const ridArray = typeof rids === "string" ? [rids] : rids;
      if (!ridArray || ridArray.length === 0) return;
      const url = `https://webapi.115.com/rb/clean`;
      const pwd = this.getPassword();
      const bodyParams = [];
      if (pwd) {
        bodyParams.push(`password=${encodeURIComponent(pwd)}`);
      }
      ridArray.forEach((rid, index) => {
        bodyParams.push(`rid[${index}]=${encodeURIComponent(rid)}`);
      });
      const body = bodyParams.join("&");
      const resJson = await request(url, {
        method: "post",
        headers: this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" }),
        body
      });
      mylog("回收站精准清理结果:", resJson?.state ? "成功" : resJson?.error || "失败");
    } catch (e) {
      backErr(e);
    }
  },
  async delete(fids = [], fromFolderCid = "0") {
    try {
      const fidArray = Array.isArray(fids) ? fids : [fids];
      if (fidArray.length === 0) return;
      const url = `https://webapi.115.com/rb/delete`;
      const bodyParams = [`pid=${fromFolderCid}`, "ignore_warn=1", "format=json"];
      fidArray.forEach((fid, index) => {
        bodyParams.push(`fid[${index}]=${encodeURIComponent(fid)}`);
      });
      if (fidArray.length === 1) {
        bodyParams.push(`fid=${encodeURIComponent(fidArray[0])}`);
      }
      const body = bodyParams.join("&");
      const resJson = await request(url, {
        method: "post",
        headers: this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" }),
        body
      });
      mylog("移入回收站动作完毕, 结果:", resJson?.state ? "成功" : resJson?.error || "失败");
    } catch (e) {
      mylog("移入回收站动作异常:", e?.message || e);
    }
  },
  /**
   * 处理多个/单个磁链链接
   */
  async detail_getVodPlayInfo_fromClink(clink = "") {
    mylog("【详情页】处理磁链:", clink);
    let links = [];
    if (Array.isArray(clink)) {
      links = clink;
    } else if (typeof clink === "string" && clink.trim()) {
      links = clink.split(/[\n,\s]+/).map((item) => item.trim()).filter(Boolean);
    }
    links = [...new Set(links.filter((l) => typeof l === "string" && l.length > 0))];
    if (links.length === 0) {
      return JSON.stringify({ list: [] });
    }
    const results = await Promise.all(
      links.map(async (link) => {
        const videos = await this.getLiXianVideoList(link) || [];
        return { link, videos };
      })
    );
    const validResults = results.filter((r) => r.videos && r.videos.length > 0);
    if (validResults.length === 0) {
      return JSON.stringify({ list: [] });
    }
    const isSingle = validResults.length === 1;
    const vodList = [];
    validResults.forEach(({ link, videos }, index) => {
      videos.sort((a, b) => (b.s || 0) - (a.s || 0));
      const movieName = videos[0].n || videos[0].shareName || "磁力视频";
      const playUrl = videos.map((video) => {
        const formattedSize = formatSize(video.s);
        const titleWithSize = `[${formattedSize}] ${video.n}`;
        const vodItem = JSON.stringify({
          fid: video.fid,
          n: video.n,
          pc: video.pc
        });
        return `${titleWithSize}$${vodItem}`;
      }).join("#");
      vodList.push({
        vod_name: movieName,
        vod_play_from: isSingle ? `115磁链(${videos.length}集)` : `115磁链-${index + 1}(${videos.length}集)`,
        vod_play_url: playUrl,
        vod_pic: "https://img.icons8.com/color/480/video-playlist.png",
        vod_content: link
      });
    });
    mylog("【详情页】磁链解析生成的 vod 列表:", vodList);
    return JSON.stringify({ list: vodList });
  },
  isShareLink(url) {
    return this.is115ShareLink(url);
  },
  async pushDetail(links, customVod = {}) {
    const list = Array.isArray(links) ? links : [links];
    const vodList = await this.detail_getVodPlayInfo_fromShareLinks(list, false);
    if (!Array.isArray(vodList) || vodList.length === 0) return JSON.stringify({ list: [] });
    const primary = vodList[0];
    const vod = {
      ...primary,
      ...customVod,
      vod_play_from: vodList.map((v) => v.vod_play_from).filter(Boolean).join("$$$"),
      vod_play_url: vodList.map((v) => v.vod_play_url).filter(Boolean).join("$$$"),
      vod_content: [customVod.vod_content, ...vodList.map((v) => v.vod_content)].filter(Boolean).join("\n")
    };
    return JSON.stringify({ list: [vod] });
  },
  async play(videoInfo, flag = "") {
    if (flag && flag.includes("115磁")) {
      return await this.playVideoFromMyNewFile(videoInfo);
    }
    return await this.playVideoFromDetailVideoInfo(videoInfo);
  },
  /**
    * 处理多个/单个分享链接，解析 115 网盘中的视频列表并生成 TVBox 格式的视频详情结构。
    * 
    * @async
    * @function detail_getVodPlayInfo_fromShareLinks
    * @param {string|string[]} [shareLink=''] - 需要解析的 115 分享链接，支持单条字符串（空格/换行/逗号分隔）或链接数组。
    * @param {boolean} [isFinal=true] - 控制返回格式：true 时返回封装好带有 `list` 的 JSON 字符串；false 时返回纯 `vodList` 数组。
       * @returns {Promise<string|Object[]>} 返回 JSON 字符串（当 isFinal 为 true 时）或 vod 列表对象数组（当 isFinal 为 false 时）。
    * 
    * @example
    * // 示例 1: 直接返回符合 TVBox 标准的 JSON 字符串
    * const jsonResult = await api115.detail_getVodPlayInfo_fromShareLinks("https://115.com/s/123456");
    * 
    * // 示例 2: 作为子模块调用，仅获取数组用于上层聚合拼接
    * const listArray = await api115.detail_getVodPlayInfo_fromShareLinks(["link1", "link2"], false);
    */
  async detail_getVodPlayInfo_fromShareLinks(shareLink = "", isFinal = true) {
    mylog("【详情页】处理分享链接:", shareLink);
    let links = [];
    if (Array.isArray(shareLink)) {
      links = shareLink;
    } else if (typeof shareLink === "string" && shareLink.trim()) {
      links = shareLink.split(/[\n,\s]+/).map((item) => item.trim()).filter(Boolean);
    }
    const validLinks = [...new Set(links.filter((link) => this.is115ShareLink(link)))];
    if (validLinks.length === 0) {
      mylog("未识别到有效的 115 分享链接，跳过处理:", shareLink);
      return JSON.stringify({ list: [] });
    }
    const results = await Promise.all(
      validLinks.map(async (link) => {
        const videos = await this.getAllVideosFromShareLink(link) || [];
        return { link, videos };
      })
    );
    const validResults = results.filter((r) => r.videos && r.videos.length > 0);
    if (validResults.length === 0) {
      return JSON.stringify({ list: [] });
    }
    const isSingle = validResults.length === 1;
    const vodList = [];
    validResults.forEach(({ link, videos }, index) => {
      const movieName = videos[0].shareName || "推送视频";
      const playUrl = videos.map((video) => {
        const vodItem = JSON.stringify({
          fid: video.fid,
          shareId: video.shareId,
          password: video.password
        });
        return `${formatVideoName(video.n, video.s)}$${vodItem}`;
      }).join("#");
      vodList.push({
        vod_name: movieName,
        vod_play_from: isSingle ? `115网盘(${videos.length}集)` : `115网盘-${index + 1}(${videos.length}集)`,
        vod_play_url: playUrl,
        vod_pic: "https://img.icons8.com/color/480/video-playlist.png",
        vod_content: link
      });
    });
    mylog("【详情页】分享链接解析生成的 vod 列表:", vodList);
    if (isFinal) {
      return JSON.stringify({ list: vodList });
    } else {
      return vodList;
    }
  },
  async playVideoFromMyNewFile(myNewFile, useProxy = true) {
    const pc = myNewFile?.pc || "";
    if (!pc) {
      throw new Error("播放失败：PickCode 为空！");
    }
    const isMusic = myNewFile.class === "PLAY_MUS_MAP_ID";
    if (isMusic) {
      const musicUrl = `https://webapi.115.com/files/music?pickcode=${pc}&share_id=&download=2`;
      const header2 = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Referer": "https://115.com/",
        "cookie": this.getCookie()
      };
      if (!useProxy) return { url: musicUrl, header: header2 };
      return JSON.stringify({ parse: 0, url: musicUrl, header: header2 });
    }
    const playUrl = `https://115vod.com/webapi/files/video?pickcode=${pc}&share_id=0&local=1`;
    let resJson = await request(playUrl, {
      method: "GET",
      headers: this.getHeaders({ referer: playUrl })
    });
    let finalPlayUrl = resJson?.origin_file_url || resJson?.download_url || "";
    const header = {
      "User-Agent": DEFAULT_USER_AGENT,
      "cookie": this.getCookie(),
      "Referer": "https://115vod.com/"
    };
    if (!useProxy) return { url: finalPlayUrl, header };
    return JSON.stringify({ parse: 0, url: finalPlayUrl, header });
  },
  async playVideoFromDetailVideoInfo(videoInfo) {
    const info = typeof videoInfo === "string" ? JSON.parse(videoInfo) : videoInfo;
    const { fid, shareId, password, pc } = info;
    if (!fid && !pc) {
      throw new Error("playVideoFromDetailVideoInfo err fid");
    }
    const myNewFile = await this.save(fid, shareId, password);
    return await this.playVideoFromMyNewFile(myNewFile);
  },
  async getShareDetail(shareLink, cid = "0") {
    const shareInfo = extractShareInfo(shareLink);
    if (!shareInfo) throw new Error("无效的 115 分享链接");
    const { shareId, password } = shareInfo;
    const url = `https://115cdn.com/webapi/share/snap?share_code=${shareId}&offset=0&limit=1000&asc=0&o=file_name&cid=${cid}&receive_code=${encodeURIComponent(password)}&format=json`;
    let headers = this.getHeaders({ referer: shareLink });
    mylog("getShareDetail headers：", headers);
    const res = await request(url, {
      method: "GET",
      headers
    });
    if (!res?.data?.list?.[0]) {
      mylog("getShareDetail res", res);
    }
    return {
      shareId,
      password,
      list: res?.data?.list || [],
      shareName: res?.data?.shareinfo?.share_title || ""
    };
  },
  async getAllVideosFromShareLink(shareLink = "") {
    const { shareId, password, list, shareName = "" } = await this.getShareDetail(shareLink);
    if (!shareId) return [];
    let currentFolders = [];
    const allVideoFiles = [];
    const processItem = (item) => {
      if (!item.fid) {
        currentFolders.push(item.cid);
      } else if (VIDEO_REGEX.test(item.n || item.ico) || item.class === "AVI") {
        allVideoFiles.push({
          ...item,
          shareId,
          password,
          shareName
        });
      }
    };
    for (const item of list || []) {
      processItem(item);
    }
    const buildUrl = (cid) => `https://115cdn.com/webapi/share/snap?share_code=${shareId}&offset=0&limit=1000&asc=0&o=file_name&cid=${cid}&receive_code=${encodeURIComponent(password)}&format=json`;
    while (currentFolders.length > 0) {
      const foldersToProcess = [...currentFolders];
      currentFolders = [];
      for (const cid of foldersToProcess) {
        const resData = await request(buildUrl(cid), { method: "GET", headers: this.getHeaders() });
        const items = resData?.data?.list || [];
        for (const item of items) {
          processItem(item);
        }
      }
    }
    mylog(`解析分享链视频成功，找到 ${allVideoFiles.length} 个视频文件`);
    allVideoFiles.sort(
      (a, b) => (a.n || "").localeCompare(b.n || "", void 0, { numeric: true, sensitivity: "base" })
    );
    return allVideoFiles;
  },
  async getNewCacheVideos() {
    const targetFolderCid = await this.getCacheFolder();
    if (!targetFolderCid) return null;
    const allFiles = await this.getAllFilesRecursive(targetFolderCid);
    if (!allFiles || allFiles.length === 0) return null;
    return allFiles;
  },
  async getAllFilesRecursive(startCid) {
    let currentFolders = [startCid];
    const videoFiles = [];
    while (currentFolders.length > 0) {
      const cid = currentFolders.shift();
      const items = await this.listFolderFiles(cid);
      if (Array.isArray(items)) {
        for (const item of items) {
          if (item.cid && !item.fid) {
            currentFolders.push(item.cid);
          } else if (item.fid) {
            const isVideo = VIDEO_REGEX.test(item.n || item.ico) || item.class === "AVI";
            if (isVideo) {
              videoFiles.push(item);
            }
          }
        }
      }
    }
    return videoFiles;
  },
  async listFolderFiles(cid = "0", page = 1, limit = 1e3) {
    const offset = Math.max(0, (Number(page) - 1) * Number(limit));
    const url = `https://webapi.115.com/files?aid=1&cid=${cid}&offset=${offset}&limit=${limit}&type=0&show_dir=1&fc_mix=0&natsort=1&count_folders=1&format=json&custom_order=0`;
    const json = await request(url, {
      method: "GET",
      headers: this.getHeaders()
    });
    return json?.data || [];
  },
  async getCacheFolder() {
    const rootfiles = await this.listFolderFiles("0");
    const cacheFolderFile = rootfiles.find((file) => file.n === "ftv-cache" || file.ns === "ftv-cache");
    return cacheFolderFile ? cacheFolderFile.cid : null;
  },
  async save(fids, shareId, password) {
    const fidStr = Array.isArray(fids) ? fids.join(",") : fids;
    const targetFolderCid = await this.purgeAndGetCacheFolder(true);
    const url = `https://115cdn.com/webapi/share/receive`;
    const body = `share_code=${shareId}&receive_code=${encodeURIComponent(password)}&file_id=${encodeURIComponent(fidStr)}&cid=${targetFolderCid}`;
    mylog("发起保存到 115 动作...", body);
    const resJson = await request(url, {
      method: "post",
      headers: this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" }),
      body
    });
    mylog("save 结果", resJson);
    if (resJson?.error) {
      throw new Error(`转存失败: ${resJson.error}`);
    }
    let tryCount = 0;
    const maxTryCount = 10;
    let pollDelay = 500;
    let files = null;
    while (tryCount < maxTryCount) {
      await new Promise((resolve) => setTimeout(resolve, pollDelay));
      tryCount++;
      files = await this.getNewCacheVideos();
      if (files && files.length > 0) {
        mylog(`第 ${tryCount} 次轮询：文件已成功落盘就绪`);
        break;
      }
      pollDelay = Math.min(pollDelay + 300, 2e3);
    }
    if (!files || files.length === 0) {
      throw new Error("转存超时：未能在缓存目录中检测到生成的文件");
    }
    return files[0] || null;
  },
  async getLiXianVideoList(clink) {
    if (!clink) return null;
    const targetFolderCid = await this.purgeAndGetCacheFolder(true);
    await request("https://clouddownload.115.com/web/?ac=task_clear", {
      method: "post",
      headers: this.getHeaders()
    });
    const body = `url[0]=${encodeURIComponent(clink)}&wp_path_id=${targetFolderCid}`;
    mylog("发送磁力离线添加任务...", body);
    const addUrl = `https://clouddownload.115.com/web/?ac=add_task_urls`;
    await request(addUrl, {
      method: "post",
      headers: this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" }),
      body
    });
    const taskCountUrl = `https://clouddownload.115.com/web/?ac=task_count`;
    let tryCount = 0;
    const maxTryCount = 15;
    let pollDelay = 600;
    while (tryCount < maxTryCount) {
      await new Promise((resolve) => setTimeout(resolve, pollDelay));
      tryCount++;
      const countRes = await request(taskCountUrl, {
        method: "post",
        headers: this.getHeaders({ "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" })
      });
      const downloadingCount = countRes?.downloading_count;
      if (downloadingCount === 0 || downloadingCount === void 0) {
        mylog(`第 ${tryCount} 次轮询确认：离线任务处理完毕`);
        break;
      }
      pollDelay = Math.min(pollDelay + 300, 2e3);
    }
    return await this.getNewCacheVideos();
  }
};
function extractShareInfo(shareurl) {
  if (!api.is115ShareLink(shareurl)) return null;
  const match = shareurl.match(/\/s\/([^?]+)\?password=([^&#/]+)/);
  return match ? {
    shareId: match[1],
    password: match[2]
  } : null;
}
var api115_default = api;

// ok影视js源/my/release/lib/guangyaApi.js
var TAG = "[光鸭API]";
var mylog2 = getMylog("光鸭API");
var DEFAULT_CLIENT_ID = "aMe-8VSlkrbQXpUR";
var GUANGYA_TOKEN_CACHE_KEY = "guangyaApi_token";
var memoryTokenStore = {
  token_type: "Bearer",
  access_token: "",
  refresh_token: "",
  expires_in: 7200,
  sub: "",
  updatedAt: 0
};
var guangyaConfig = {
  client_id: DEFAULT_CLIENT_ID,
  refresh_token: "",
  access_token: "",
  // 可选：持久化保存回调 async (tokenObj) => {}
  onTokenUpdated: null,
  // 可选：启动时读取持久化数据回调 async () => tokenObj | null
  loadSavedToken: null
};
var refreshPromise = null;
var initPromise = null;
var UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";
function parseShareLink(shareLink) {
  if (!shareLink || typeof shareLink !== "string") return { shareId: "", code: "" };
  const shareId = shareLink.match(/\/s\/([^?]+)/)?.[1] || "";
  const code = shareLink.match(/[?&]code=([^&]+)/)?.[1] || "";
  return { shareId, code };
}
function safeJsonParse2(json) {
  try {
    return typeof json === "string" ? JSON.parse(json) : json;
  } catch (e) {
    return json;
  }
}
function parseJwtPayload(token) {
  try {
    if (!token || typeof token !== "string" || !token.includes(".")) return null;
    const base64Url = token.split(".")[1];
    const base64 = base64Url.replace(/-/g, "+").replace(/_/g, "/");
    const jsonStr = typeof atob === "function" ? atob(base64) : Buffer.from(base64, "base64").toString("utf-8");
    return JSON.parse(jsonStr);
  } catch (e) {
    return null;
  }
}
async function ensureInitialized() {
  if (initPromise) {
    await initPromise;
  }
  if (!memoryTokenStore.refresh_token && !memoryTokenStore.access_token) {
    const cached = LocalCache.getObject(GUANGYA_TOKEN_CACHE_KEY);
    if (cached && (cached.refresh_token || cached.access_token)) {
      memoryTokenStore = { ...memoryTokenStore, ...cached };
    }
  }
}
async function getValidAccessToken(forceRefresh = false) {
  await ensureInitialized();
  const token = memoryTokenStore.access_token;
  const currentTime = Math.floor(Date.now() / 1e3);
  const payload = parseJwtPayload(token);
  const expiresAt = payload?.exp ? payload.exp : (memoryTokenStore.updatedAt || 0) + (memoryTokenStore.expires_in || 0);
  const isNeedRefresh = forceRefresh || !token || currentTime >= expiresAt - 300;
  if (!isNeedRefresh) return token;
  if (refreshPromise) {
    return await refreshPromise;
  }
  refreshPromise = refreshAccessToken();
  return await refreshPromise;
}
async function refreshAccessToken() {
  const url = "https://account.guangyapan.com/v1/auth/token";
  const currentRefreshToken = memoryTokenStore.refresh_token || guangyaConfig?.refresh_token;
  if (!currentRefreshToken) {
    console.error(`${TAG} ❌ 缺少 refresh_token，无法刷新`);
    return "";
  }
  let clientId = guangyaConfig?.client_id;
  if (!clientId && memoryTokenStore.access_token) {
    clientId = parseJwtPayload(memoryTokenStore.access_token)?.aud || "";
  }
  if (!clientId) {
    clientId = DEFAULT_CLIENT_ID;
  }
  const postData = {
    client_id: clientId,
    grant_type: "refresh_token",
    refresh_token: currentRefreshToken
  };
  let rawRes = await http(url, {
    method: "post",
    headers: { "Content-Type": "application/json" },
    data: postData,
    postType: "json"
  });
  const res = safeJsonParse2(rawRes?.content);
  mylog2("🔄 刷新 Token 响应:", res?.access_token ? "获取成功" : res);
  if (res?.access_token) {
    const newPayload = parseJwtPayload(res.access_token);
    memoryTokenStore = {
      token_type: res.token_type || "Bearer",
      access_token: res.access_token,
      // 若服务端下发了新的 refresh_token 则立即更新，否则保留当前的
      refresh_token: res.refresh_token || currentRefreshToken,
      expires_in: res.expires_in || 7200,
      sub: res.sub || newPayload?.sub || memoryTokenStore.sub,
      updatedAt: Math.floor(Date.now() / 1e3)
    };
    mylog2("✅ Token 刷新成功！");
    LocalCache.set(GUANGYA_TOKEN_CACHE_KEY, memoryTokenStore);
    if (typeof guangyaConfig.onTokenUpdated === "function") {
      try {
        await guangyaConfig.onTokenUpdated({ ...memoryTokenStore });
      } catch (saveErr) {
        console.error(`${TAG} ⚠️ 持久化保存 Token 失败:`, saveErr);
      }
    }
    return memoryTokenStore.access_token;
  } else {
    throw new Error(`光鸭网盘：刷新 Token 失败（refresh_token 已过期或失效）: ${res?.msg || ""}`);
  }
}
async function authReq(url, data = {}, method = "post") {
  let token = await getValidAccessToken(false);
  const buildOptions = (t) => ({
    method,
    headers: {
      "Content-Type": "application/json",
      "referer": "https://www.guangyapan.com/",
      "Authorization": "Bearer " + t
    },
    data,
    postType: "json"
  });
  let rawRes = await http(url, buildOptions(token));
  let res = safeJsonParse2(rawRes?.content);
  const isUnauthorized = rawRes?.status === 401 || rawRes?.code === 401 || rawRes?.code === "401" || res?.code === 401 || res?.code === 10001 || typeof res?.msg === "string" && /token|unauthorized|登录|过期/i.test(res.msg);
  if (isUnauthorized) {
    mylog2("⚠️ 接口返回鉴权失效，尝试强制刷新 Token 并重试...");
    token = await getValidAccessToken(true);
    if (token) {
      rawRes = await http(url, buildOptions(token));
      res = safeJsonParse2(rawRes?.content);
    }
    const stillUnauthorized = rawRes?.status === 401 || rawRes?.code === 401 || rawRes?.code === "401" || res?.code === 401 || res?.code === 10001 || typeof res?.msg === "string" && /token|unauthorized|登录|过期/i.test(res.msg);
    if (stillUnauthorized) {
      throw new Error(`光鸭网盘：登录凭证已失效 (401)，请重新配置 refresh_token`);
    }
  }
  return res;
}
function isVideoFileName(filename = "") {
  return /\.(mp4|mkv|avi|flv|ts|mov|rmvb|wmv|m3u8|iso)$/i.test(filename);
}
async function getAllFilesRecursive(apiInstance, targetId) {
  let list = await apiInstance.getFileList(targetId);
  if (!Array.isArray(list) || list.length === 0) return [];
  let allFiles = [];
  for (const file of list) {
    const isDirectory = file.resType == 2 || !file.ext && !file.fileSize;
    if (isDirectory) {
      const subFiles = await getAllFilesRecursive(apiInstance, file.fileId);
      allFiles.push(...subFiles);
    } else {
      allFiles.push(file);
    }
  }
  return allFiles;
}
function filterVideoFiles(filesList = []) {
  return filesList.filter((file) => {
    const mime = file.mimeType || file.mineType || "";
    const fileName = file.fileName || "";
    const fileSize = file.fileSize || file.size || 0;
    return mime.includes("video") || isVideoFileName(fileName) || fileSize > 5 * 1024 * 1024;
  });
}
var GuangyaApi = {
  /**
   * 初始化配置（支持传入 onTokenUpdated 和 loadSavedToken 实现持久化）
   */
  init(config = {}) {
    guangyaConfig = {
      ...guangyaConfig,
      ...config,
      client_id: config?.client_id || guangyaConfig.client_id || DEFAULT_CLIENT_ID
    };
    initPromise = (async () => {
      if (typeof guangyaConfig.loadSavedToken === "function") {
        try {
          const saved = await guangyaConfig.loadSavedToken();
          if (saved && saved.refresh_token) {
            memoryTokenStore = { ...memoryTokenStore, ...saved };
            LocalCache.set(GUANGYA_TOKEN_CACHE_KEY, memoryTokenStore);
            mylog2("📂 已从本地持久化存储恢复最新 Token");
            return;
          }
        } catch (e) {
          console.error(`${TAG} 读取持久化 Token 失败:`, e);
        }
      }
      if (!config.refresh_token && !config.access_token) {
        const cached = LocalCache.getObject(GUANGYA_TOKEN_CACHE_KEY);
        if (cached && cached.refresh_token) {
          memoryTokenStore = { ...memoryTokenStore, ...cached };
          return;
        }
      }
      if (config.access_token) {
        const payload = parseJwtPayload(config.access_token);
        memoryTokenStore.access_token = config.access_token;
        memoryTokenStore.sub = config.sub || payload?.sub || "";
        memoryTokenStore.expires_in = config.expires_in || 7200;
        memoryTokenStore.updatedAt = payload?.iat || Math.floor(Date.now() / 1e3);
      }
      if (config.refresh_token) {
        memoryTokenStore.refresh_token = config.refresh_token;
      }
      if (memoryTokenStore.refresh_token || memoryTokenStore.access_token) {
        LocalCache.set(GUANGYA_TOKEN_CACHE_KEY, memoryTokenStore);
      }
    })();
    return initPromise;
  },
  /**
   * 获取当前内存中的最新 Token 状态（方便外部手动备份）
   */
  getCurrentTokenState() {
    return { ...memoryTokenStore };
  },
  async checkCookie() {
    try {
      await ensureInitialized();
      if (!memoryTokenStore.refresh_token && !memoryTokenStore.access_token) {
        return { valid: false, msg: "未配置光鸭 Token" };
      }
      const token = await getValidAccessToken(false);
      if (!token) {
        return { valid: false, msg: "光鸭 Token 无效或已过期" };
      }
      return { valid: true, msg: "有效" };
    } catch (err) {
      return { valid: false, msg: err?.message || "光鸭 Token 校验失败" };
    }
  },
  /**
   * 准备全新的缓存文件夹（清理旧文件夹，创建新文件夹）
   */
  async prepareCacheFolder(folderName = "ftv-cache") {
    const rootFiles = await this.getFileList("");
    const oldFolders = rootFiles.filter((item) => item.fileName.includes(folderName) && item.resType == 2);
    if (oldFolders.length > 0) {
      const oldIds = oldFolders.map((f) => f.fileId);
      mylog2(`🧹 发现历史缓存文件夹 (数量: ${oldIds.length})，正在清理...`);
      await this.deleteFiles(oldIds, true);
    }
    const newFolderId = await this.createFolder("", folderName);
    mylog2(`已成功重建当次缓存文件夹, FolderId: ${newFolderId}`);
    return newFolderId;
  },
  async get_share_summary(shareLink) {
    const { shareId } = parseShareLink(shareLink);
    if (!shareId) return null;
    const apiurl = `https://api.guangyapan.com/userres/v1/get_share_summary`;
    let res = safeJsonParse2((await http(apiurl, { method: "post", data: { shareId }, postType: "json" }))?.content);
    return res?.data?.title || "";
  },
  isGuangyaShareLink(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    return /guangya|yws\.pw/i.test(url.trim());
  },
  isShareLink(url) {
    return this.isGuangyaShareLink(url);
  },
  async detail_getVodPlayInfo_fromShareLinks(links, isFinal = true) {
    const linkList = Array.isArray(links) ? links : [links];
    const jsonStr = await this.getVodDetailFromShareLinks(linkList);
    const obj = safeJsonParse2(jsonStr);
    const list = obj?.list || [];
    if (!isFinal) return list;
    return list.length > 0 ? list[0] : null;
  },
  async pushDetail(links, customVod = {}) {
    const linkList = Array.isArray(links) ? links : [links];
    const jsonStr = await this.getVodDetailFromShareLinks(linkList, customVod?.vod_name || "");
    const obj = safeJsonParse2(jsonStr);
    const list = obj?.list || [];
    if (list.length === 0) return JSON.stringify({ list: [] });
    const vod = {
      ...list[0],
      ...customVod,
      vod_play_from: list[0].vod_play_from || customVod.vod_play_from || "",
      vod_play_url: list[0].vod_play_url || customVod.vod_play_url || "",
      vod_content: [customVod.vod_content, list[0].vod_content].filter(Boolean).join("\n")
    };
    return JSON.stringify({ list: [vod] });
  },
  async play(videoInfo, flag = "") {
    return await this.playGuangyaFromVideoFileInfo(videoInfo);
  },
  async getVodDetailFromShareLinks(shareUrlArray, defaultName = "") {
    await this.prepareCacheFolder("ftv-cache");
    if (!Array.isArray(shareUrlArray) || shareUrlArray.length === 0) {
      return JSON.stringify({
        list: [{
          vod_id: "",
          vod_name: defaultName || "光鸭网盘",
          vod_play_from: "光鸭网盘",
          vod_play_url: "",
          vod_pic: "https://img.icons8.com/color/480/video-playlist.png",
          vod_content: ""
        }]
      });
    }
    let detectedVodName = defaultName;
    if (!detectedVodName && shareUrlArray[0]) {
      detectedVodName = await this.get_share_summary(shareUrlArray[0]);
    }
    const promises = shareUrlArray.map(async (url) => {
      const videos = await GuangyaApi.get_share_VideoListFromShareLink(url);
      if (videos && videos.length > 0) {
        const sortedVideos = sortVideoList(videos);
        return sortedVideos.map((file) => {
          const videoName = formatVideoName(file.fileName, file.fileSize || file.size);
          const minimalParam = JSON.stringify({ fileId: file.fileId, accessToken: file.accessToken });
          return `${videoName}$${minimalParam}`;
        });
      }
      return [];
    });
    const results = await Promise.all(promises);
    const playList = results.flat();
    if (!detectedVodName && playList.length > 0) {
      detectedVodName = playList[0].split("$")[0];
    }
    const primaryLink = shareUrlArray[0] || "";
    let vod = {
      vod_id: primaryLink,
      vod_name: detectedVodName || "光鸭网盘资源",
      vod_remarks: "",
      vod_play_from: "光鸭网盘",
      vod_play_url: playList.join("#"),
      vod_pic: "https://img.icons8.com/color/480/video-playlist.png",
      vod_content: primaryLink
    };
    return JSON.stringify({ list: [vod] });
  },
  /**
   * 解析磁力/离线链接并生成 TVBox 详情（按文件大小从大到小排序）
   */
  async getVodDetailFromClink(clink, defaultName = "") {
    const cacheFolderId = await this.prepareCacheFolder("ftv-cache");
    const videoFiles = await this.getAllVideoInfoFromClink(clink, cacheFolderId);
    videoFiles.sort((a, b) => (b.fileSize || b.size || 0) - (a.fileSize || a.size || 0));
    const playList = videoFiles.map((file) => {
      const cleanName = (file.fileName || "未知集数").replace(/\.(mp4|mkv|avi|flv|ts|mov|rmvb|wmv|m3u8|iso)$/i, "").trim();
      const playParam = { fileId: file.fileId, gcid: file.gcid, fileName: cleanName || file.fileName };
      return `[${formatSize(file.fileSize)}]${cleanName}$${JSON.stringify(playParam)}`;
    });
    const firstVideo = videoFiles[0] || {};
    const vodName = defaultName || firstVideo.fileName || "推送磁力";
    let vod = {
      vod_id: clink,
      vod_name: vodName,
      vod_play_from: `光鸭离线(${videoFiles.length})`,
      vod_play_url: playList.join("#"),
      vod_pic: firstVideo?.thumbnail ? firstVideo.thumbnail + (firstVideo.thumbnail.includes("&w=") ? "" : "&w=3840&h=2160") : "https://img.icons8.com/color/480/video-playlist.png",
      vod_content: clink
    };
    mylog2(`🚀 [推送detail] vodResult (视频数:${videoFiles.length})`);
    return JSON.stringify({ list: [vod] });
  },
  async playGuangyaFromMyFid(myFid, useProxy = true) {
    const playurl = await GuangyaApi.getDownloadUrlFromFileId(myFid);
    const header = { "User-Agent": UA };
    if (!useProxy) return { url: playurl, header };
    return JSON.stringify({ parse: 0, url: playurl, header });
  },
  async playGuangyaFromVideoFileInfo(videoFileInfo) {
    let fileId = typeof videoFileInfo === "string" ? safeJsonParse2(videoFileInfo)?.fileId : videoFileInfo?.fileId;
    const accessToken = typeof videoFileInfo === "string" ? safeJsonParse2(videoFileInfo)?.accessToken : videoFileInfo?.accessToken;
    if (accessToken && fileId) {
      const newVideoFileInfo = await GuangyaApi.restore_share(accessToken, [fileId]);
      if (!newVideoFileInfo) {
        return JSON.stringify({ msg: "转存失败" });
      }
      fileId = newVideoFileInfo.fileId;
    }
    if (!fileId) {
      return JSON.stringify({ parse: 0, url: "" });
    }
    const playurl = await GuangyaApi.getDownloadUrlFromFileId(fileId);
    const header = { "User-Agent": UA };
    this.checkAndAutoCleanAsync();
    return JSON.stringify({ parse: 0, url: playurl, header });
  },
  async getFileList(parentId = "", page = 1, pageSize = 9999) {
    const url = `https://api.guangyapan.com/userres/v1/file/get_file_list`;
    const postData = { pageSize, orderBy: 3, sortType: 1, parentId, page: Math.max(0, Number(page) - 1) };
    const res = await authReq(url, postData);
    if (res && res.code !== void 0 && res.code !== 0 && res.code !== 200) {
      throw new Error(`光鸭网盘获取文件列表失败: ${res.msg || "未知错误"}`);
    }
    return res?.data?.list || [];
  },
  async checkToken() {
    const token = await getValidAccessToken();
    if (!token) throw new Error("光鸭网盘：缺少有效 Token 或 refresh_token 已失效");
    return { valid: true, msg: "有效" };
  },
  async createFolder(parentId = "", folderName = "ftv-cache") {
    const url = `https://api.guangyapan.com/userres/v1/file/create_dir`;
    const postData = { dirName: folderName, parentId, failIfNameExist: false };
    const obj = await authReq(url, postData);
    const fileId = obj?.data?.fileId;
    if (!fileId && obj?.msg !== "success") {
      throw new Error(`光鸭网盘创建文件夹失败: ${obj?.msg || "未知错误"}`);
    }
    return fileId || "";
  },
  /**
   * 解析离线资源时保留【全量文件索引】，确保全部文件转存离线
   */
  async resolve(ciLink) {
    const url = `https://api.guangyapan.com/cloudcollection/v1/resolve_res`;
    const res = await authReq(url, { url: ciLink });
    if (!res || res.code == 117) return null;
    let newName = "";
    let subfiles = [];
    let fileIndexes = [];
    const resType = res.data?.resType;
    if (resType == 1) {
      subfiles = res.data?.btResInfo?.subfiles || [];
      newName = res.data?.btResInfo?.fileName || "";
    } else if (resType == 3) {
      newName = res.data?.emuleResInfo?.fileName || "";
    }
    if (subfiles.length > 0) {
      fileIndexes = subfiles.map((file) => file.fileIndex);
    }
    return { newName, fileIndexes };
  },
  async createTaskWithResolved(ciLink, resolved, cacheFolderFId) {
    mylog2(`createTaskWithResolved ciLink`, ciLink);
    mylog2(`⚡ 开始创建离线任务，目标文件夹: ${cacheFolderFId}, 解析结果:`, resolved);
    if (!resolved) return "";
    const { fileIndexes, newName } = resolved;
    const url = `https://api.guangyapan.com/cloudcollection/v1/create_task`;
    const postData = { fileIndexes, url: ciLink, parentId: cacheFolderFId, newName };
    mylog2(`⚡ 创建离线任务，请求数据:`, postData);
    const res = await authReq(url, postData);
    mylog2(`⚡ 创建离线任务响应:`, res);
    return res?.data?.taskId || "";
  },
  /**
   * 轮询时按【全量文件数】判断，完成后过滤视频返回
   */
  async getAllVideoInfoFromClink(clink, targetFolderId = "") {
    const folderId = targetFolderId || await this.createFolder("", "ftv-cache");
    const resolved = await this.resolve(clink);
    if (!resolved || !folderId) return [];
    const expectedCount = resolved.fileIndexes?.length || 1;
    const taskId = await this.createTaskWithResolved(clink, resolved, folderId);
    if (!taskId) return [];
    mylog2(`⚡ 开始极速轮询离线结果，目标【总文件数】: ${expectedCount}`);
    const allFiles = await pollForFileFast(async () => {
      const files = await getAllFilesRecursive(this, folderId);
      mylog2(`⚡ 轮询中，已成功落盘总文件数: ${files.length} / ${expectedCount}`);
      if (files.length >= expectedCount) {
        return files;
      }
      return null;
    });
    const finalAllFiles = allFiles && allFiles.length > 0 ? allFiles : await getAllFilesRecursive(this, folderId);
    const videoFiles = filterVideoFiles(finalAllFiles);
    mylog2(`🎯 全量文件数: ${finalAllFiles.length}，成功提取视频文件数: ${videoFiles.length}`);
    return videoFiles;
  },
  async getDownloadUrlFromFileId(fileId = "") {
    if (!fileId) throw new Error("光鸭网盘：fileId 为空");
    const url = `https://api.guangyapan.com/userres/v1/get_res_download_url`;
    const res = await authReq(url, { fileId });
    const playUrl = res?.data?.signedURL || "";
    if (!playUrl) {
      throw new Error(`光鸭网盘：获取直链失败: ${res?.msg || "未知错误"}`);
    }
    return playUrl;
  },
  async deleteFiles(fileIds = [], autoClearRecycle = false) {
    if (!fileIds || fileIds.length === 0) return true;
    const url = "https://api.guangyapan.com/userres/v1/file/delete_file";
    const res = await authReq(url, { fileIds });
    if (autoClearRecycle) {
      await this.clearRrecycleBin().catch((e) => {
        mylog2("清空回收站异常，忽略继续执行", e);
      });
    }
    return res?.msg === "success";
  },
  async clearRrecycleBin() {
    try {
      const url = `https://api.guangyapan.com/userres/v1/file/clear_recycle_bin`;
      const res = await authReq(url, {});
      mylog2("🧹 异步清空回收站完成");
      return res?.msg === "success";
    } catch (e) {
      mylog2("清空回收站失败", e);
    }
  },
  checkAndAutoCleanAsync() {
    setTimeout(async () => {
      try {
        if (Math.random() < 0.1) {
          await this.clearRrecycleBin();
        }
      } catch (e) {
      }
    }, 1e3);
  },
  async get_share_page_files_list(shareLink, parentId = "", accessToken) {
    const apiurl = `https://api.guangyapan.com/userres/v1/get_share_page_files_list`;
    const postbody = { pageSize: 999, accessToken, orderBy: 0, sortType: 0, parentId };
    let res = safeJsonParse2((await http(apiurl, { method: "post", data: postbody, postType: "json" }))?.content);
    return res?.data?.list || [];
  },
  async getAllVideosFromShareLink(shareLink, folderId = "", accessToken) {
    const fileList = await this.get_share_page_files_list(shareLink, folderId, accessToken);
    if (!Array.isArray(fileList) || fileList.length === 0) return [];
    let allVideos = [];
    for (const file of fileList) {
      const mime = file.mimeType || file.mineType || "";
      if (file.resType == 2) {
        const subVideos = await this.getAllVideosFromShareLink(shareLink, file.fileId, accessToken);
        allVideos.push(...subVideos);
      } else if (mime.includes("video") || isVideoFileName(file.fileName) || file.fileSize && file.fileSize > 10 * 1024 * 1024) {
        file.accessToken = accessToken;
        allVideos.push(file);
      }
    }
    return allVideos;
  },
  async get_share_VideoListFromShareLink(shareLink) {
    const accessToken = await this.get_share_access_token(shareLink);
    if (!accessToken) throw new Error("光鸭网盘：无法获取分享链接的访问令牌");
    return await this.getAllVideosFromShareLink(shareLink, "", accessToken);
  },
  async get_share_access_token(shareLink) {
    const { shareId, code } = parseShareLink(shareLink);
    if (!shareId) throw new Error("光鸭网盘：无法解析分享链接");
    const apiurl = `https://api.guangyapan.com/userres/v1/get_share_access_token`;
    let res = safeJsonParse2((await http(apiurl, { method: "post", data: { shareId, code }, postType: "json" }))?.content);
    return res?.data?.accessToken || "";
  },
  /**
   * 优化转存落盘的轮询匹配
   */
  async restore_share(accessToken, fileIds = [""], parentId = "") {
    let targetParentId = parentId;
    if (!targetParentId) {
      const rootFiles = await this.getFileList("");
      const cacheDir = rootFiles.find((item) => item.fileName === "ftv-cache" && item.resType == 2);
      targetParentId = cacheDir ? cacheDir.fileId : await this.createFolder("", "ftv-cache");
    }
    const apiurl = `https://api.guangyapan.com/userres/v1/restore_share`;
    const postbody = { accessToken, fileIds, parentId: targetParentId };
    const res = await authReq(apiurl, postbody);
    if (res?.msg !== "success") {
      throw new Error(`光鸭网盘转存失败: ${res?.msg || "未知错误"}`);
    }
    return await pollForFileFast(async () => {
      const files = await this.getFileList(targetParentId);
      return files.length > 0 ? files[0] : null;
    });
  }
};
async function pollForFileFast(doFn, maxTimeoutMs = 2 * 60 * 1e3) {
  const startTime = Date.now();
  let attempt = 0;
  while (true) {
    attempt++;
    try {
      const res = await doFn();
      if (res) {
        mylog2(`⚡ 第 ${attempt} 次成功！(耗时: ${((Date.now() - startTime) / 1e3).toFixed(1)}s)`);
        return res;
      }
    } catch (e) {
      console.error(`⚠️ 第 ${attempt} 次轮询请求异常:`, e);
    }
    if (maxTimeoutMs > 0 && Date.now() - startTime >= maxTimeoutMs) {
      console.warn(`⏳ 轮询已超时 (${maxTimeoutMs / 1e3}s)`);
      return null;
    }
    const delay = attempt <= 3 ? 200 : attempt <= 8 ? 500 : attempt <= 15 ? 1e3 : 2e3;
    await new Promise((resolve) => setTimeout(resolve, delay));
  }
}
var guangyaApi_default = GuangyaApi;

// ok影视js源/my/release/lib/baiduApi.js
import "assets://js/lib/crypto-js.js";
var mylog3 = getMylog("baiduApi");
var DEFAULT_USER_AGENT2 = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
var NETDISK_USER_AGENT = "netdisk;P2SP;2.2.91.136;android-android;";
var SUBTITLE_REGEX = /\.(srt|ass|scc|stl|ttml)$/i;
var sha1 = (message) => globalThis.CryptoJS.SHA1(message).toString();
var request2 = async (url, options = {}, retry = 3) => {
  const method = (options.method || "get").toLowerCase();
  const res = await http(url, {
    ...options,
    method,
    headers: baiduApi.getHeaders(options.headers || {})
  });
  if ([429, 503].includes(res?.status) && retry > 0) {
    const waitTime = (4 - retry) * 1e3;
    await new Promise((resolve) => setTimeout(resolve, waitTime));
    return request2(url, options, retry - 1);
  }
  const data = safeJsonParse(res?.content);
  if (!data) {
    throw new Error("百度网盘：响应解析失败，未能获取有效 JSON 数据");
  }
  return data;
};
var baiduApi = {
  _cookie: "",
  _uid: null,
  _shareTokenCache: {},
  setCookie(newCookie) {
    this._cookie = (newCookie || "").replace(/[\r\n]/g, "").trim();
    this._uid = null;
    LocalCache.set("baiduApi_cookie", this._cookie);
    if (this._cookie) {
      mylog3("✅ 百度网盘 Cookie 已配置生效");
    }
  },
  getCookie() {
    if (!this._cookie) {
      this._cookie = LocalCache.get("baiduApi_cookie") || "";
    }
    return this._cookie;
  },
  getHeaders(extraHeaders = {}) {
    return {
      "User-Agent": DEFAULT_USER_AGENT2,
      Referer: "https://pan.baidu.com",
      Cookie: this.getCookie(),
      ...extraHeaders
    };
  },
  async checkCookie() {
    const cookie = this.getCookie();
    if (!cookie) return { valid: false, msg: "未配置 Cookie" };
    try {
      const uid = await this.getUid();
      if (!uid) {
        return { valid: false, msg: "Cookie 无效或登录已过期" };
      }
      return { valid: true, msg: "有效", uid };
    } catch (err) {
      return { valid: false, msg: err.message || "Cookie 校验失败" };
    }
  },
  isBaiduShareLink(url) {
    if (typeof url !== "string" || !url.trim()) return false;
    return /pan\.baidu\.com\/(s\/|wap\/init\?surl=)([^?&#]+)/i.test(url.trim());
  },
  isShareLink(url) {
    return this.isBaiduShareLink(url);
  },
  async getUid() {
    if (this._uid) return this._uid;
    const url = "https://mbd.baidu.com/userx/v1/info/get?appname=baiduboxapp&fields=%5B%22bg_image%22,%22member%22,%22uid%22,%22avatar%22,%22avatar_member%22%5D&client&clientfrom&lang=zh-cn&tpl&ttt";
    const data = await request2(url, { method: "get" });
    this._uid = data?.data?.fields?.uid || null;
    return this._uid;
  },
  /**
   * 验证分享链接提取码并更新 Cookie 中的 BDCLND
   */
  async verifyShare(shareData) {
    const url = `https://pan.baidu.com/share/verify?t=${Date.now()}&surl=${encodeURIComponent(shareData.shareId)}`;
    const body = `pwd=${encodeURIComponent(shareData.sharePwd || "")}`;
    const shareVerify = await request2(url, {
      method: "post",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body
    });
    if (shareVerify.errno !== 0) {
      if (shareVerify.errno === -62 || shareVerify.errno === -9) {
        mylog3("提取码错误");
      }
      mylog3("验证提取码失败:", shareVerify.errno);
    }
    if (shareVerify.randsk) {
      let cookie = this.getCookie().replace(/BDCLND=[^;]*;?\s*/g, "");
      if (cookie.length > 0 && !cookie.endsWith(";")) cookie += "; ";
      cookie += `BDCLND=${shareVerify.randsk}`;
      this.setCookie(cookie);
      mylog3("已更新 randsk 到 Cookie 中的 BDCLND");
    }
    return shareVerify;
  },
  /**
   * 获取分享令牌及根目录文件列表
   */
  async getShareToken(shareData) {
    const shareVerify = await this.verifyShare(shareData);
    const listUrl = `https://pan.baidu.com/share/list?shorturl=${encodeURIComponent(shareData.shareId)}&root=1&page=1&num=100`;
    const listData = await request2(listUrl, { method: "get" });
    if (listData.errno !== 0) {
      if (listData.errno === -9) {
        mylog3("提取码错误");
      }
      throw new Error(`获取分享文件列表失败 (errno: ${listData.errno})`);
    }
    this._shareTokenCache[shareData.shareId] = {
      ...shareVerify,
      list: listData.list || [],
      uk: listData.uk || listData.share_uk,
      shareid: listData.share_id || shareVerify.share_id,
      randsk: shareVerify.randsk,
      timestamp: listData.timestamp || Date.now()
    };
    return this._shareTokenCache[shareData.shareId];
  },
  /**
   * 解析分享链接并递归获取视频文件列表（含匹配字幕）
   */
  async getFilesByShareUrl(shareInfo) {
    const shareData = typeof shareInfo === "string" ? extractShareInfo2(shareInfo) : shareInfo;
    if (!shareData) return { videos: [], movieName: "" };
    const cachedData = await this.getShareToken(shareData);
    if (!cachedData) return { videos: [], movieName: "" };
    const movieName = cachedData.list?.[0]?.server_filename || "";
    const videos = [];
    const subtitles = [];
    const classifyItem = (item, path) => {
      const name = item.server_filename || "";
      const fileInfo = {
        fid: item.fs_id,
        file_name: name,
        size: item.size || 0,
        path,
        file: true
      };
      if (VIDEO_REGEX.test(name)) {
        videos.push(fileInfo);
      } else if (SUBTITLE_REGEX.test(name)) {
        subtitles.push(fileInfo);
      }
    };
    const processDirectory = async (dirPath, dirFsId, parentPath = "") => {
      const shareDir = `/sharelink${cachedData.shareid}-${dirFsId}${dirPath}`;
      const query = [
        `sekey=${encodeURIComponent(cachedData.randsk || "")}`,
        `uk=${encodeURIComponent(cachedData.uk || "")}`,
        `shareid=${encodeURIComponent(cachedData.shareid || "")}`,
        "page=1",
        "num=100",
        `dir=${encodeURIComponent(shareDir)}`
      ].join("&");
      const dirListData = await request2(`https://pan.baidu.com/share/list?${query}`, { method: "get" });
      if (dirListData.errno !== 0 || !Array.isArray(dirListData.list)) {
        return;
      }
      const subTasks = [];
      for (const item of dirListData.list) {
        if (item.isdir === 1 || item.isdir === "1") {
          subTasks.push(
            processDirectory(
              `${dirPath}/${item.server_filename}`,
              item.fs_id,
              `${parentPath}/${item.server_filename}`
            )
          );
        } else {
          classifyItem(item, parentPath);
        }
      }
      if (subTasks.length > 0) await Promise.all(subTasks);
    };
    const rootTasks = [];
    for (const item of cachedData.list) {
      if (item.isdir === 1 || item.isdir === "1") {
        const dirPath = `/${item.server_filename}`;
        rootTasks.push(processDirectory(dirPath, item.fs_id, dirPath));
      } else {
        classifyItem(item, "");
      }
    }
    if (rootTasks.length > 0) await Promise.all(rootTasks);
    const getBaseName = (fileName) => {
      const idx = fileName.lastIndexOf(".");
      return idx === -1 ? fileName : fileName.slice(0, idx);
    };
    const subtitleMap = /* @__PURE__ */ new Map();
    for (const sub of subtitles) {
      const base = getBaseName(sub.file_name);
      if (!subtitleMap.has(base)) subtitleMap.set(base, []);
      subtitleMap.get(base).push(sub);
    }
    const panVideos = videos.map((video) => {
      const element = {
        ...video,
        shareId: shareData.shareId,
        subtitles: subtitleMap.get(getBaseName(video.file_name)) || []
      };
      return {
        name: element.file_name,
        panType: "百度",
        remark: `[${formatSize(element.size)}]`,
        data: element
      };
    });
    return { videos: panVideos, movieName };
  },
  /**
   * 获取原画直链地址
   */
  async getDirectPlayUrl(uk, shareid, fsid, randsk) {
    const cookie = this.getCookie();
    const bduss = cookie.match(/BDUSS=([^;]+)/)?.[1];
    if (!bduss) {
      throw new Error("Cookie 中缺少 BDUSS，无法获取直链");
    }
    const uid = await this.getUid();
    if (!uid) {
      throw new Error("获取百度用户 UID 失败");
    }
    const devuid = "73CED981D0F186D12BC18CAE1684FFD5|VSRCQTF6W";
    const time = String(Date.now());
    const rand = sha1(
      sha1(bduss) + uid + "ebrcUYiuxaZv2XGu7KIYKxUrqfnOfpDF" + time + devuid + "11.30.2ae5821440fab5e1a61a025f014bd8972"
    );
    const query = [
      `shareid=${encodeURIComponent(shareid)}`,
      `uk=${encodeURIComponent(uk)}`,
      `fid=${encodeURIComponent(fsid)}`,
      `sekey=${encodeURIComponent(randsk || "")}`,
      "origin=dlna",
      `devuid=${encodeURIComponent(devuid)}`,
      "clienttype=1",
      "channel=android_12_zhao_bd-netdisk_1024266h",
      "version=11.30.2",
      `time=${time}`,
      `rand=${rand}`
    ].join("&");
    const response = await request2(`https://pan.baidu.com/share/list?${query}`, {
      method: "get",
      headers: {
        "User-Agent": NETDISK_USER_AGENT,
        Cookie: cookie
      }
    });
    if (response.errno === 0 && Array.isArray(response.list) && response.list.length > 0) {
      return response.list[0].dlink || null;
    }
    return null;
  },
  /**
   * 获取视频播放地址
   */
  async getPlayUrl(data) {
    if (!this.getCookie()) {
      return { urls: [], error: "请先配置百度网盘 Cookie" };
    }
    try {
      const cachedData = this._shareTokenCache[data.shareId];
      if (!cachedData) {
        return { urls: [], error: "未找到分享信息，请重新获取文件列表" };
      }
      const directUrl = await this.getDirectPlayUrl(
        cachedData.uk,
        cachedData.shareid,
        data.fid,
        cachedData.randsk
      );
      if (!directUrl) {
        return { urls: [], error: "获取播放地址失败" };
      }
      return {
        urls: [
          {
            name: "原画",
            url: directUrl,
            headers: {
              "User-Agent": NETDISK_USER_AGENT,
              Referer: "https://pan.baidu.com"
            }
          }
        ]
      };
    } catch (error) {
      return { urls: [], error: error.message || String(error) };
    }
  },
  /**
   * 详情页：从百度分享链接列表生成 OK 影视播放线路信息
   */
  async detail_getVodPlayInfo_fromShareLinks(baiduLinks = []) {
    let result = {
      vod_name: "",
      vod_play_from: "",
      vod_play_url: "",
      vod_content: ""
    };
    const playFromList = [];
    const playUrlList = [];
    const validLinks = baiduLinks.filter((link) => this.isBaiduShareLink(link));
    const linkResults = await Promise.all(
      validLinks.map(async (shareLink, i) => {
        try {
          const { videos, movieName } = await this.getFilesByShareUrl(shareLink);
          return { i, shareLink, videos, movieName };
        } catch (err) {
          mylog3(`解析百度分享链接失败: ${shareLink}`, err?.message || err);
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
        const cachedData = this._shareTokenCache[videos[0].data.shareId] || {};
        const rawList = videos.map((v) => v.data);
        const sortedVideos = typeof sortVideoList === "function" ? sortVideoList(rawList) : rawList;
        const currentUrls = sortedVideos.map((v) => {
          const videoInfoObj = {
            fid: v.fid,
            shareId: v.shareId,
            uk: cachedData.uk,
            shareid: cachedData.shareid,
            randsk: cachedData.randsk
          };
          const videoName = formatVideoName(v.file_name, v.size);
          return `${videoName}$${JSON.stringify(videoInfoObj)}`;
        });
        if (currentUrls.length > 0) {
          playUrlList.push(currentUrls.join("#"));
          const basePrefix = baiduLinks.length > 1 ? `百度#${i + 1}` : "百度";
          playFromList.push(`${basePrefix} (${sortedVideos.length})`);
        }
      } catch (err) {
        mylog3(`组装百度分享链接结果失败: ${shareLink}`, err?.message || err);
      }
    }
    return {
      ...result,
      vod_name: result.vod_name || "百度网盘视频",
      vod_play_from: playFromList.join("$$$"),
      vod_play_url: playUrlList.join("$$$")
    };
  },
  /**
   * 播放页：根据详情页传入的 videoInfo 返回 OK 影视标准播放 JSON 字符串
   */
  async playBaiduVideoFromDetailVideoInfo(videoInfo) {
    const info = typeof videoInfo === "string" ? safeJsonParse(videoInfo) : videoInfo;
    if (!info || !info.fid) {
      return JSON.stringify({ parse: 0, url: "", error: "无效的视频参数" });
    }
    let directUrl = null;
    if (info.uk && info.shareid) {
      directUrl = await this.getDirectPlayUrl(info.uk, info.shareid, info.fid, info.randsk);
    } else {
      const playRes = await this.getPlayUrl(info);
      directUrl = playRes?.urls?.[0]?.url || null;
    }
    if (!directUrl) {
      return JSON.stringify({ parse: 0, url: "", error: "获取百度网盘播放地址失败" });
    }
    return JSON.stringify({
      parse: 0,
      url: directUrl,
      header: {
        "User-Agent": NETDISK_USER_AGENT,
        Referer: "https://pan.baidu.com"
      }
    });
  },
  async play(videoInfo, flag = "") {
    return await this.playBaiduVideoFromDetailVideoInfo(videoInfo);
  },
  /**
   * 推送详情到 OK 影视
   */
  async pushDetail(baiduLinks, customVod = {}) {
    const playInfo = await this.detail_getVodPlayInfo_fromShareLinks(baiduLinks);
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
function extractShareInfo2(shareUrl) {
  try {
    const cleanUrl = decodeURIComponent(shareUrl).replace(/\s+/g, "");
    const match = cleanUrl.match(/pan\.baidu\.com\/(s\/|wap\/init\?surl=)([^?&#]+)/i);
    if (!match) return null;
    const shareId = match[2].replace(/^1+/, "").split("?")[0].split("#")[0];
    if (!shareId) return null;
    const pwdMatch = cleanUrl.match(/(提取码|密码|pwd)=([^&\s]{4})/i);
    return {
      shareId,
      sharePwd: pwdMatch ? pwdMatch[2] : ""
    };
  } catch (e) {
    return null;
  }
}
var baiduApi_default = baiduApi;

// ok影视js源/my/release/lib/panCookieManager.js
import ckMapConfig from "../ckMap.js";
var mylog4 = getMylog("panCookieManager");
var PAN_KEYS = ["quarkck", "quarkck_novip", "guangya", "_115ck", "_115pwd", "baiduck"];
var SNAPSHOT_KEY = "pan_snapshot_v2";
var SNAPSHOT_TTL = 30 * 60 * 1e3;
var CHECK_KEY_PREFIX = "pan_check_";
var CHECK_TTL = 30 * 60 * 1e3;
var INIT_FAIL_AT = "pan_init_fail_at";
var INIT_FAIL_MSG = "pan_init_fail_msg";
var INIT_FAIL_COOLDOWN = 60 * 1e3;
var PAN_JSON_MISSING_AT = "pan_json_missing_at";
var lastInitTag = "";
var initPansPromise = null;
var isFresh = (at, ttl) => Number(at) > 0 && Date.now() - Number(at) < ttl;
var panStatus = {
  quark: { valid: false, msg: "未校验" },
  guangya: { valid: false, msg: "未校验" },
  pan115: { valid: false, msg: "未校验" },
  baidu: { valid: false, msg: "未校验" },
  uc: { valid: true, msg: "免登录模式" }
};
var isAbsoluteUrl = (url) => typeof url === "string" && /^(https?:\/\/|file:\/\/|\/|[a-zA-Z]:[\\/])/i.test(url.trim());
var isRelativeFilePath = (val) => typeof val === "string" && (val.includes("/") || val.includes("\\") || /\.(txt|json)$/i.test(val.trim()));
function resolveRelativeUrl(baseUrl, target) {
  if (!target || typeof target !== "string") return target;
  const trimmed = target.trim();
  if (!trimmed || isAbsoluteUrl(trimmed) || !isAbsoluteUrl(baseUrl)) return trimmed;
  const normalizedBase = baseUrl.split(/[?#]/)[0].replace(/\\/g, "/");
  const isUriScheme = /^(https?:\/\/|file:\/\/)/i.test(normalizedBase);
  const minParts = isUriScheme ? 3 : 1;
  const baseParts = normalizedBase.split("/");
  baseParts.pop();
  for (const part of trimmed.replace(/\\/g, "/").split("/")) {
    if (!part || part === ".") continue;
    if (part === "..") {
      if (baseParts.length > minParts) baseParts.pop();
    } else {
      baseParts.push(part);
    }
  }
  return baseParts.join("/");
}
function detectBaseAnchorUrl() {
  const root = detectSrcRoot();
  mylog4("🔎 [detectBaseAnchorUrl] 探测到的 src 根目录:", root || "(无)");
  if (isAbsoluteUrl(root)) {
    const derived = `${String(root).replace(/\/+$/, "")}/ckMap.js`;
    if (LocalCache.get("panUtils_ckMapUrl") !== derived) {
      LocalCache.set("panUtils_ckMapUrl", derived);
    }
    mylog4("🧭 [detectBaseAnchorUrl] 推导当前根锚点地址:", derived);
    return derived;
  }
  const cached = LocalCache.get("panUtils_ckMapUrl");
  if (isAbsoluteUrl(cached)) {
    mylog4("💾 [detectBaseAnchorUrl] 动态探测失败，回退命中缓存锚点 URL:", cached);
    return cached;
  }
  mylog4("❌ [detectBaseAnchorUrl] 未能探测到脚本根地址");
  return "";
}
async function readPanFile(baseAnchorUrl) {
  if (!isAbsoluteUrl(baseAnchorUrl)) return {};
  if (isFresh(LocalCache.get(PAN_JSON_MISSING_AT), SNAPSHOT_TTL)) return {};
  const panJsonUrl = resolveRelativeUrl(baseAnchorUrl, "config/pan.json");
  try {
    const res = await http(panJsonUrl, { timeout: 3e3 });
    const parsed = typeof res?.content === "string" ? safeJsonParse(res.content) : null;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      const cleaned = {};
      for (const key of PAN_KEYS) {
        const val = parsed[key];
        if (typeof val === "string" ? val.trim() : val && typeof val === "object") cleaned[key] = val;
      }
      if (!Object.keys(cleaned).length) {
        LocalCache.set(PAN_JSON_MISSING_AT, String(Date.now()));
        mylog4("ℹ️ [pan.json] 存在但没有有效字段，回退到分文件配置");
        return {};
      }
      LocalCache.set(PAN_JSON_MISSING_AT, "0");
      mylog4("✅ [pan.json] 单文件配置加载成功，字段:", Object.keys(cleaned).join(", "));
      return cleaned;
    }
    LocalCache.set(PAN_JSON_MISSING_AT, String(Date.now()));
    mylog4("ℹ️ [pan.json] 不存在或内容为空，回退到分文件配置");
    return {};
  } catch (err) {
    LocalCache.set(PAN_JSON_MISSING_AT, String(Date.now()));
    mylog4("ℹ️ [pan.json] 读取失败，回退到分文件配置:", err?.message || err);
    return {};
  }
}
function readSnapshot() {
  const snap = LocalCache.getObject(SNAPSHOT_KEY);
  if (snap && snap.values && isFresh(snap.at, SNAPSHOT_TTL)) return snap;
  return null;
}
function writeSnapshot(values) {
  LocalCache.set(SNAPSHOT_KEY, { at: Date.now(), values });
}
async function resolvePanConfig(ext) {
  const extObj = ext && typeof ext === "object" && !Array.isArray(ext) ? ext : {};
  const customMapUrl = typeof ext === "string" && ext.trim() ? ext.trim() : extObj.ckMap || "";
  let baseAnchorUrl = isAbsoluteUrl(customMapUrl) ? customMapUrl : detectBaseAnchorUrl();
  if (isAbsoluteUrl(customMapUrl)) {
    LocalCache.set("panUtils_ckMapUrl", customMapUrl);
  }
  mylog4("🔍 [resolvePanConfig] 收到 ext:", ext, "锚点 URL:", baseAnchorUrl || "(空)");
  let remoteMap = {};
  if (isAbsoluteUrl(customMapUrl)) {
    try {
      mylog4("🌐 [resolvePanConfig] 开始请求自定义映射配置:", customMapUrl);
      const res = await http(customMapUrl, { timeout: 5e3 });
      const parsed = typeof res?.content === "string" ? safeJsonParse(res.content) : res?.content;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        remoteMap = parsed;
        mylog4("✅ [resolvePanConfig] 自定义映射配置加载成功，包含字段:", Object.keys(remoteMap));
      } else {
        mylog4("⚠️ [resolvePanConfig] 自定义映射配置内容解析为空或非对象:", res?.content);
      }
    } catch (err) {
      mylog4(`❌ [resolvePanConfig] 读取自定义映射配置 [${customMapUrl}] 失败:`, err?.message || err);
    }
  }
  const panFile = await readPanFile(baseAnchorUrl);
  const merged = { ...ckMapConfig || {}, ...panFile, ...remoteMap, ...extObj };
  if (isAbsoluteUrl(baseAnchorUrl)) {
    for (const key of PAN_KEYS) {
      if (isRelativeFilePath(merged[key]) && !isAbsoluteUrl(merged[key])) {
        merged[key] = resolveRelativeUrl(baseAnchorUrl, merged[key]);
      }
    }
  }
  const pathSummary = {};
  for (const key of PAN_KEYS) pathSummary[key] = merged[key] || "";
  mylog4("📦 [resolvePanConfig] 最终网盘配置路径:\n" + JSON.stringify(pathSummary, null, 2));
  return merged;
}
async function fetchConfigValue(val, label, fallback = "") {
  if (!val) return fallback;
  const looksLikeLocalRelPath = isRelativeFilePath(val) && !/[=;]/.test(val);
  if (isAbsoluteUrl(val) || looksLikeLocalRelPath) {
    try {
      const res = await http(val, { timeout: 5e3 });
      return res?.content ? res.content : fallback;
    } catch (err) {
      mylog4(`⚠️ [initPans] 拉取 ${label} 失败 (${val}):`, err?.message || err);
      return fallback;
    }
  }
  if (isRelativeFilePath(val)) {
    mylog4(`⚠️ [initPans] 跳过非绝对路径 ${label}:`, val);
    return fallback;
  }
  return typeof val === "string" ? val : JSON.stringify(val);
}
function parseGuangyaConfig(raw) {
  if (raw && typeof raw === "object") return raw;
  const trimmed = String(raw || "").replace(/[\r\n]/g, "").trim();
  if (!trimmed) return {};
  return trimmed.startsWith("{") ? safeJsonParse(trimmed) : { refresh_token: trimmed };
}
async function initPans(ext, Tag = "", force = false) {
  mylog4(`${Tag} init${force ? " (强制刷新)" : ""}`);
  if (!force && lastInitTag) {
    mylog4("已经初始化过了:", lastInitTag);
    return;
  }
  if (initPansPromise) return await initPansPromise;
  initPansPromise = (async () => {
    const startAt = Date.now();
    let snapshotHit = false;
    try {
      let values = null;
      const snapshot = force ? null : readSnapshot();
      if (snapshot) {
        values = snapshot.values;
        snapshotHit = true;
        mylog4(`⚡ [initPans] 命中本地快照（${Math.round((Date.now() - snapshot.at) / 1e3)}s 前写入），跳过配置读取`);
      } else {
        const cfg = await resolvePanConfig(ext);
        const pwdSource = cfg._115pwd || (isAbsoluteUrl(cfg._115ck) ? cfg._115ck.replace(/115ck\.txt$/, "115pwd.txt") : "");
        const [quarkCk2, quarkVipCk2, guangyaRaw2, _115Ck2, _115Pwd2, baiduCk2] = await Promise.all([
          fetchConfigValue(cfg.quarkck, "quarkck"),
          fetchConfigValue(cfg.quarkck_novip, "quarkck_novip"),
          fetchConfigValue(cfg.guangya, "guangya", "{}"),
          fetchConfigValue(cfg._115ck, "_115ck"),
          fetchConfigValue(pwdSource, "_115pwd"),
          fetchConfigValue(cfg.baiduck, "baiduck")
        ]);
        values = {
          quarkck: quarkCk2,
          quarkck_novip: quarkVipCk2,
          guangya: guangyaRaw2,
          _115ck: _115Ck2,
          _115pwd: _115Pwd2,
          baiduck: baiduCk2
        };
        writeSnapshot(values);
      }
      const { quarkck: quarkCk, quarkck_novip: quarkVipCk, guangya: guangyaRaw, _115ck: _115Ck, _115pwd: _115Pwd, baiduck: baiduCk } = values;
      mylog4("📋 [initPans] 配置读取结果:", {
        quark: quarkCk ? maskCookieString(quarkCk) : "(空)",
        quark_vip: quarkVipCk ? maskCookieString(quarkVipCk) : "(空)",
        guangya: guangyaRaw && guangyaRaw !== "{}" ? maskCookieString(String(guangyaRaw)) : "(空)",
        _115: _115Ck ? maskCookieString(_115Ck) : "(空)",
        _115pwd: _115Pwd ? "***" : "(空)",
        baidu: baiduCk ? maskCookieString(baiduCk) : "(空)"
      });
      const guangyaConfig2 = parseGuangyaConfig(guangyaRaw);
      const activeQuarkCk = quarkCk || quarkVipCk;
      await Promise.all([
        activeQuarkCk ? quarkApi_default.setCookie(activeQuarkCk) : Promise.resolve(),
        quarkVipCk ? quarkApi_default.setNoVipCookie(quarkVipCk) : Promise.resolve(),
        Object.keys(guangyaConfig2).length > 0 ? guangyaApi_default.init(guangyaConfig2) : Promise.resolve(),
        _115Ck ? api115_default.setCookie(_115Ck) : Promise.resolve(),
        _115Pwd ? api115_default.setPassword(_115Pwd) : Promise.resolve(),
        baiduCk ? baiduApi_default.setCookie(baiduCk) : Promise.resolve()
      ]);
      panStatus.uc = { valid: true, msg: "免登录模式" };
      lastInitTag = Tag || "initialized";
      LocalCache.set(INIT_FAIL_AT, "0");
      LocalCache.set(INIT_FAIL_MSG, "");
      mylog4(`✅ [initPans] 初始化完成 (${lastInitTag}${snapshotHit ? ", 快照" : ", 读配置"}, 耗时 ${Date.now() - startAt}ms)`);
    } catch (err) {
      lastInitTag = "";
      LocalCache.set(INIT_FAIL_AT, String(Date.now()));
      LocalCache.set(INIT_FAIL_MSG, String(err?.message || err || "初始化失败"));
      mylog4(`❌ [initPans] 初始化异常 (耗时 ${Date.now() - startAt}ms):`, err?.message || err);
      throw err;
    } finally {
      initPansPromise = null;
    }
  })();
  return await initPansPromise;
}
var PAN_NAME_MAP = {
  quark: "夸克网盘",
  115: "115网盘",
  baidu: "百度网盘",
  guangya: "光鸭网盘"
};
var statusKeyOf = (key) => key === "115" ? "pan115" : key;
function getCachedCheck(key, ttl = CHECK_TTL) {
  const item = LocalCache.getObject(CHECK_KEY_PREFIX + key);
  if (item && item.ok && isFresh(item.at, ttl)) return item;
  return null;
}
function writeCachedCheck(key, res) {
  const statusKey = statusKeyOf(key);
  if (res?.valid) {
    LocalCache.set(CHECK_KEY_PREFIX + key, { ok: true, at: Date.now() });
    if (panStatus[statusKey]) panStatus[statusKey] = { valid: true, msg: "有效(缓存)" };
  } else {
    LocalCache.set(CHECK_KEY_PREFIX + key, { ok: false, at: 0 });
    if (panStatus[statusKey]) panStatus[statusKey] = { valid: false, msg: res?.msg || "已失效" };
  }
}
var checkInflight = /* @__PURE__ */ new Map();
async function checkPanCredential(key, ttl = CHECK_TTL) {
  const cached = getCachedCheck(key, ttl);
  if (cached) {
    const statusKey = statusKeyOf(key);
    if (panStatus[statusKey]) panStatus[statusKey] = { valid: true, msg: "有效(缓存)" };
    return { valid: true, msg: "有效(缓存)", cached: true };
  }
  if (checkInflight.has(key)) return await checkInflight.get(key);
  const task = (async () => {
    let res = { valid: true, msg: "有效" };
    try {
      switch (key) {
        case "quark":
          res = await quarkApi_default.checkCookie();
          break;
        case "115":
          res = await api115_default.checkCookie();
          break;
        case "baidu":
          res = await baiduApi_default.checkCookie();
          break;
        case "guangya":
          res = await guangyaApi_default.checkCookie();
          break;
        default:
          return res;
      }
    } catch (err) {
      res = { valid: false, msg: err?.message || "校验异常" };
    }
    const finalRes = res || { valid: false, msg: "校验失败" };
    writeCachedCheck(key, finalRes);
    return finalRes;
  })();
  checkInflight.set(key, task);
  try {
    return await task;
  } finally {
    checkInflight.delete(key);
  }
}
async function ensurePanReadyByKeys(keys = [], options = {}) {
  const { throwOnInvalid = true, precheck = true, checkTtl = CHECK_TTL } = options;
  const uniqueKeys = [...new Set(keys.filter((k) => k && k !== "uc"))];
  if (!uniqueKeys.length) return;
  const startAt = Date.now();
  if (initPansPromise) {
    mylog4("⏳ [ensurePanReady] 正在初始化中，等待复用本次任务...");
    await initPansPromise;
  }
  if (!lastInitTag) {
    try {
      await initPans({}, "auto", false);
    } catch (err) {
      mylog4("⚠️ [ensurePanReady] 初始化失败，沿用现有凭证继续:", err?.message || err);
    }
  }
  if (!precheck) {
    mylog4(`⚡ [ensurePanReady] 乐观模式跳过预检 (${Date.now() - startAt}ms)`);
    return;
  }
  const cachedKeys = [];
  const needKeys = [];
  for (const key of uniqueKeys) {
    if (getCachedCheck(key, checkTtl)) {
      cachedKeys.push(key);
      const statusKey = statusKeyOf(key);
      if (panStatus[statusKey]) panStatus[statusKey] = { valid: true, msg: "有效(缓存)" };
    } else {
      needKeys.push(key);
    }
  }
  if (cachedKeys.length) mylog4(`⚡ [ensurePanReady] 命中校验缓存: ${cachedKeys.join(", ")}`);
  if (!needKeys.length) {
    mylog4(`✅ [ensurePanReady] 全部命中缓存，直接放行 (${Date.now() - startAt}ms)`);
    return;
  }
  const firstChecks = await Promise.all(needKeys.map(async (key) => [key, await checkPanCredential(key, checkTtl)]));
  const firstSummary = {};
  const invalidKeys = [];
  for (const [key, res] of firstChecks) {
    firstSummary[key] = res.valid ? res.cached ? "有效(缓存)" : "有效" : `失效(${res.msg})`;
    if (!res.valid) invalidKeys.push(key);
  }
  mylog4(`🔎 [ensurePanReady] 凭证有效性检查: ${JSON.stringify(firstSummary)} (${Date.now() - startAt}ms)`);
  if (invalidKeys.length === 0) {
    LocalCache.set(INIT_FAIL_AT, "0");
    LocalCache.set(INIT_FAIL_MSG, "");
    mylog4(`✅ [ensurePanReady] 所需网盘凭证均有效，直接放行 (${Date.now() - startAt}ms)`);
    return;
  }
  const failAt = LocalCache.get(INIT_FAIL_AT);
  if (isFresh(failAt, INIT_FAIL_COOLDOWN)) {
    const lastMsg = LocalCache.get(INIT_FAIL_MSG) || "上次初始化失败";
    mylog4(`⏸️ [ensurePanReady] 初始化失败冷却中（${Math.round((Date.now() - Number(failAt)) / 1e3)}s 前），跳过重试: ${lastMsg}`);
    if (throwOnInvalid) throw new Error(`网盘凭证不可用：${lastMsg}`);
    return;
  }
  mylog4(`⚡ [ensurePanReady] 检测到 [${invalidKeys.join(", ")}] 缓存凭证缺失或已失效，从用户配置重新加载...`);
  try {
    await initPans({}, "auto", true);
  } catch (err) {
    const msg = `网盘凭证加载失败：${err?.message || err}`;
    mylog4(`❌ [ensurePanReady] ${msg}`);
    if (throwOnInvalid) throw new Error(msg);
    return;
  }
  const rechecks = await Promise.all(invalidKeys.map(async (key) => [key, await checkPanCredential(key, checkTtl)]));
  const recheckSummary = {};
  const stillInvalid = [];
  for (const [key, res] of rechecks) {
    recheckSummary[key] = res.valid ? "有效" : `失效(${res.msg})`;
    if (!res.valid) {
      stillInvalid.push(`${PAN_NAME_MAP[key] || key}: ${res.msg || "未配置或已失效"}`);
    }
  }
  mylog4(`🔎 [ensurePanReady] 用户配置重载后二次校验结果: ${JSON.stringify(recheckSummary)} (${Date.now() - startAt}ms)`);
  if (stillInvalid.length > 0) {
    const errMsg = `网盘凭证未配置或已失效 -> ${stillInvalid.join("；")}`;
    LocalCache.set(INIT_FAIL_AT, String(Date.now()));
    LocalCache.set(INIT_FAIL_MSG, errMsg);
    mylog4(`❌ [ensurePanReady] ${errMsg}`);
    if (throwOnInvalid) {
      throw new Error(errMsg);
    }
  } else {
    LocalCache.set(INIT_FAIL_AT, "0");
    LocalCache.set(INIT_FAIL_MSG, "");
    mylog4(`✅ [ensurePanReady] 用户配置重载后凭证校验全部通过 (${Date.now() - startAt}ms)`);
  }
}

export {
  api115_default,
  guangyaApi_default,
  baiduApi_default,
  ensurePanReadyByKeys
};
