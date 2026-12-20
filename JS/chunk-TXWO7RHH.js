// ok影视js源/my/release/lib/localCache.js
var LocalCache = {
  // 默认命名空间
  _rule: "ftv",
  // 内存兜底字典（在无宿主注入 local 时确保不抛 ReferenceError 崩溃）
  _memoryFallback: {},
  get(key, defaultValue = "") {
    try {
      if (typeof local !== "undefined" && local && typeof local.get === "function") {
        const val = local.get(this._rule, key);
        return val !== null && val !== void 0 && val !== "" ? val : defaultValue;
      }
    } catch (_) {
    }
    return this._memoryFallback[key] !== void 0 ? this._memoryFallback[key] : defaultValue;
  },
  set(key, value) {
    const str = typeof value === "object" ? JSON.stringify(value) : String(value);
    try {
      if (typeof local !== "undefined" && local && typeof local.set === "function") {
        local.set(this._rule, key, str);
        return;
      }
    } catch (_) {
    }
    this._memoryFallback[key] = str;
  },
  getObject(key) {
    try {
      const val = this.get(key);
      return val ? JSON.parse(val) : null;
    } catch (e) {
      return null;
    }
  },
  remove(key) {
    try {
      if (typeof local !== "undefined" && local && typeof local.delete === "function") {
        local.delete(this._rule, key);
        return;
      }
    } catch (_) {
    }
    delete this._memoryFallback[key];
  }
};

// ok影视js源/my/release/lib/utils.js
var mylog = getMylog("util");
var VIDEO_REGEX = /(mp4|mkv|flv|avi|mov|m3u8|iso|ts|webm|flac|mp3|m4a|wav|aac|ts)/i;
function isVideoOrMusic(ico) {
  let index = (ico + "").lastIndexOf(".");
  if (index >= 0) {
    ico = ico.slice(index);
  }
  return VIDEO_REGEX.test(ico);
}
function formatSize(bytes) {
  if (!bytes || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return (bytes / Math.pow(1024, i)).toFixed(i >= 3 ? 2 : 1) + units[i];
}
function formatVideoName(fileName, size) {
  if (!fileName) return "未知文件";
  let raw = fileName.replace(/\.(mkv|mp4|avi|flv|rmvb|ts|torrent|iso|m3u8|webm)$/i, "").trim();
  let sizeStr = formatSize(size);
  return sizeStr ? `${raw} [${sizeStr}]` : raw;
}
function sortVideoList(list) {
  if (!Array.isArray(list) || list.length <= 1) return list;
  function getEpOrder(item) {
    const name = item.file_name || item.fileName || item.n || "";
    const se = name.match(/S(\d{1,2})\s*E(\d{1,4})/i);
    if (se) {
      return parseInt(se[1], 10) * 1e5 + parseInt(se[2], 10);
    }
    const ep = name.match(/(?:第\s*(\d{1,4})\s*[集话期]|EP?\s*(\d{1,4})|\[(\d{1,3})\]|(?:\s+-\s+|\b)(\d{1,3})(?=\s+|$))/i);
    if (ep) {
      const num = parseInt(ep[1] || ep[2] || ep[3] || ep[4], 10);
      if (num < 1900 && num !== 720 && num !== 1080 && num !== 2160) {
        return num;
      }
    }
    return null;
  }
  return list.slice().sort((a, b) => {
    const orderA = getEpOrder(a);
    const orderB = getEpOrder(b);
    if (orderA !== null && orderB !== null) {
      return orderA - orderB;
    }
    if (orderA !== null && orderB === null) return -1;
    if (orderA === null && orderB !== null) return 1;
    const nameA = a.file_name || a.fileName || a.n || "";
    const nameB = b.file_name || b.fileName || b.n || "";
    return nameA.localeCompare(nameB, void 0, { numeric: true, sensitivity: "base" });
  });
}
function parseSourceFromStackLine(line) {
  const locMatch = line.match(/\(([^()]+?):\d+(?::\d+)?\)/) || line.match(/\s+([^\s()]+?):\d+(?::\d+)?$/);
  if (!locMatch || !locMatch[1]) return "";
  let filePath = locMatch[1];
  try {
    filePath = decodeURIComponent(filePath);
  } catch {
  }
  const base = filePath.split(/[\\/]/).pop() || "";
  return base.replace(/\.js$/i, "");
}
function getCallerInfo(skip = 1) {
  try {
    const atLines = (new Error().stack?.split("\n") || []).filter((line) => /^\s*at\s+/.test(line));
    const externalLine = atLines.slice(1 + skip).find((line) => {
      const src = parseSourceFromStackLine(line);
      return src && src !== "utils";
    });
    const targetLine = externalLine || atLines[1 + skip];
    if (targetLine) {
      const match = targetLine.match(/at\s+(?:async\s+)?([^\s(]+)/);
      return {
        fnName: match && match[1] ? match[1] : "anonymous",
        source: parseSourceFromStackLine(targetLine) || "unknown"
      };
    }
  } catch (e) {
  }
  return { fnName: "anonymous", source: "unknown" };
}
function getCallerFunctionName(skip = 1) {
  return getCallerInfo(skip + 1).fnName;
}
function backErr(err, pg = 1) {
  const { fnName: functionName, source: sourceName } = getCallerInfo();
  const targetUrl = err?.url || "";
  const errMsg = err?.message || err?.msg || (typeof err === "string" ? err : String(err));
  const curPg = parseInt(pg ?? err?.pg ?? err?.page, 10) || 1;
  const shortName = functionName.split(".").pop();
  console.log(`backErr in ${sourceName}.${functionName}${targetUrl ? ` (${targetUrl})` : ""} err:`, err);
  if (["category", "search"].includes(shortName)) {
    if (curPg > 1) {
      return JSON.stringify({ list: [] });
    }
    const detailLines = [
      `站源: ${sourceName}`,
      `方法: ${functionName}`,
      targetUrl ? `URL: ${targetUrl}` : "",
      `错误: ${errMsg}`
    ].filter(Boolean);
    const detailText = detailLines.join("\n");
    const summaryMsg2 = `[${sourceName}.${functionName}] ${errMsg}${targetUrl ? ` | ${targetUrl}` : ""}`;
    return JSON.stringify({
      list: [
        {
          vod_id: detailText,
          vod_name: `❌ ${errMsg}`,
          vod_pic: "",
          action: detailText,
          vod_remarks: `${sourceName} · ${functionName}`,
          vod_content: err?.stack ? `${detailText}

${err.stack}` : detailText,
          style: { type: "list" }
        }
      ],
      pagecount: 1,
      msg: summaryMsg2
    });
  }
  const summaryMsg = `[${sourceName}.${functionName}] ${errMsg}${targetUrl ? ` | ${targetUrl}` : ""}`;
  return JSON.stringify({ list: [], msg: summaryMsg });
}
async function defaultAction(args) {
  console.log("defaultAction:", args);
  let msg = "";
  if (typeof args === "string") {
    try {
      const parsed = JSON.parse(args);
      msg = parsed?.msg || parsed?.message || args;
    } catch {
      msg = args;
    }
  } else if (args && typeof args === "object") {
    msg = args.msg || args.message || JSON.stringify(args);
  }
  return JSON.stringify({ msg: msg || "未知错误" });
}
var PROXY_WORKER = "https://req.0256520.xyz/?url=";
function formatHttpOptions(options = {}) {
  if (!options || typeof options !== "object") return {};
  const opt = { ...options };
  if (opt.method) {
    const m = String(opt.method).trim().toLowerCase();
    if (m === "post") {
      opt.method = "post";
    } else if (m === "head" || m === "header") {
      opt.method = "header";
    } else {
      opt.method = "get";
    }
  } else {
    opt.method = "get";
  }
  const headers = { ...opt.headers || {} };
  opt.headers = headers;
  const ctKey = Object.keys(headers).find((k) => k.toLowerCase() === "content-type");
  if (opt.body !== void 0 && opt.body !== null) {
    opt.body = typeof opt.body === "string" ? opt.body : String(opt.body);
    delete opt.data;
    if (!ctKey) {
      headers["Content-Type"] = "application/x-www-form-urlencoded;charset=UTF-8";
    }
  } else if (opt.data !== void 0 && opt.data !== null) {
    if (typeof opt.data === "string") {
      opt.body = opt.data;
      delete opt.data;
      if (!ctKey) {
        headers["Content-Type"] = "application/x-www-form-urlencoded;charset=UTF-8";
      }
    } else if (typeof opt.data === "object") {
      if (!opt.postType) {
        const ctVal = ctKey ? String(headers[ctKey]).toLowerCase() : "";
        if (ctVal.includes("application/x-www-form-urlencoded")) {
          opt.postType = "form";
        } else if (ctVal.includes("multipart/form-data")) {
          opt.postType = "form-data";
        } else {
          opt.postType = "json";
        }
      }
    }
  }
  return opt;
}
function safeJsonParse(str) {
  if (!str) return str;
  if (typeof str === "object" && str.content !== void 0) {
    return safeJsonParse(str.content);
  }
  if (typeof str === "string") {
    const trimmed = str.trim();
    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      try {
        return JSON.parse(trimmed);
      } catch (e) {
        return str;
      }
    }
  }
  return str;
}
function maskValue(val, keep = 4) {
  if (val === null || val === void 0) return val;
  const str = typeof val === "string" ? val : String(val);
  if (!str) return str;
  if (str.length <= keep) return "***" + str;
  return "***" + str.slice(-keep);
}
function maskCookieString(cookieStr, keep = 4) {
  if (typeof cookieStr !== "string") return cookieStr;
  const parts = cookieStr.split(";");
  const maskedParts = parts.map((part) => {
    const trimmed = part.trim();
    if (!trimmed) return part;
    const eqIdx = trimmed.indexOf("=");
    if (eqIdx === -1) {
      return maskValue(trimmed, keep);
    }
    const key = trimmed.slice(0, eqIdx);
    const val = trimmed.slice(eqIdx + 1);
    return `${key}=${maskValue(val, keep)}`;
  });
  return maskedParts.join("; ");
}
var SENSITIVE_KEY_REGEX = /^(cookie|ck|_?115ck|quarkck|ucck|baiduck|token|access_token|refresh_token|password|pwd|auth|authorization|userToken|stoken|bdstoken|share_fid_token)$/i;
function maskLogItem(item, keep = 4, depth = 0, seen = /* @__PURE__ */ new WeakSet()) {
  if (item === null || item === void 0 || depth > 5) return item;
  if (typeof item === "string") {
    if (item.length > 25 && item.includes("=")) {
      return maskCookieString(item, keep);
    }
    return item;
  }
  if (typeof item !== "object") return item;
  if (seen.has(item)) return "[Circular]";
  seen.add(item);
  if (Array.isArray(item)) {
    return item.map((sub) => maskLogItem(sub, keep, depth + 1, seen));
  }
  const res = {};
  for (const [k, v] of Object.entries(item)) {
    if (SENSITIVE_KEY_REGEX.test(k)) {
      if (typeof v === "string") {
        res[k] = v.includes("=") && v.includes(";") ? maskCookieString(v, keep) : maskValue(v, keep);
      } else if (typeof v === "object" && v !== null) {
        res[k] = maskLogItem(v, keep, depth + 1, seen);
      } else {
        res[k] = v ? maskValue(String(v), keep) : v;
      }
    } else if (typeof v === "object" && v !== null) {
      res[k] = maskLogItem(v, keep, depth + 1, seen);
    } else {
      res[k] = v;
    }
  }
  return res;
}
function getMylog(Tag) {
  return function mylog2(...args) {
    let functionName = getCallerFunctionName();
    const safeArgs = args.map((arg) => maskLogItem(arg));
    console.log(`【${Tag}】[${functionName}方法打印日志]`, ...safeArgs);
  };
}
function isErrorReq(data) {
  if (!data || typeof data !== "object") return [false, ""];
  if (data.error) {
    return [true, typeof data.error === "string" ? data.error : JSON.stringify(data.error)];
  }
  if (data.code !== void 0 && data.code !== 200 && data.code !== 0 && data.code !== "200" && data.code !== "0") {
    let msg = data.msg || data.message || `API error code: ${data.code}`;
    return [true, msg];
  }
  return [false, ""];
}
var getMyRequest = (customOptions) => {
  let reqfn = async (url, options) => {
    let finalOptions = {
      method: options?.method || "GET",
      ...options,
      headers: {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36",
        ...options?.headers,
        ...customOptions?.headers
      }
    };
    let res = await http(url, formatHttpOptions(finalOptions));
    let data = safeJsonParse(res?.content);
    const [isErr, msg] = isErrorReq(data);
    if (isErr) {
      mylog(data);
      mylog(msg);
      const error = new Error(msg);
      error.url = url;
      throw error;
    }
    return data;
  };
  return reqfn;
};
function buildJsProxyUrl(queryObj = {}, fallbackSiteKey = "") {
  let base = "";
  if (typeof getProxy === "function") {
    try {
      base = getProxy(true) || getProxy(false) || getProxy() || "";
    } catch (_) {
      try {
        base = getProxy() || "";
      } catch (__) {
      }
    }
  }
  if (!base && typeof getPort === "function") {
    try {
      const p = getPort();
      if (p) base = `http://127.0.0.1:${p}/proxy?do=js`;
    } catch (_) {
    }
  }
  if (!base) base = "http://127.0.0.1:9978/proxy?do=js";
  if (fallbackSiteKey) {
    const enc = encodeURIComponent(fallbackSiteKey);
    base = /[?&]key=/.test(base) ? base.replace(/([?&]key=)[^&]*/, `$1${enc}`) : `${base}${base.includes("?") ? "&" : "?"}key=${enc}`;
    base = /[?&]siteKey=/.test(base) ? base.replace(/([?&]siteKey=)[^&]*/, `$1${enc}`) : `${base}&siteKey=${enc}`;
  }
  const qs = Object.entries(queryObj).filter(([, v]) => v !== void 0 && v !== null && String(v) !== "").map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&");
  return qs ? `${base}${base.includes("?") ? "&" : "?"}${qs}` : base;
}
var _cachedSrcRoot = null;
function pickScriptPathFromStack(stack) {
  const known = stack.match(/((?:https?:\/\/|file:\/\/|\/|[a-zA-Z]:[\\/])[^\s)"'<>]+?[\\/]lib[\\/](?:utils|panCookieManager|PanUtils|localCache)\.js)/i);
  if (known && known[1]) return known[1];
  const anyJs = stack.match(/((?:https?:\/\/|file:\/\/|\/|[a-zA-Z]:[\\/])[^\s)"'<>]+?\.js)(?::\d+){1,2}/i);
  return anyJs && anyJs[1] ? anyJs[1] : "";
}
function rootFromScriptPath(scriptPath) {
  const clean = String(scriptPath).split(/[?#]/)[0].replace(/\\/g, "/");
  if (/\/lib\/[^/]+\.js$/i.test(clean)) return clean.replace(/\/lib\/[^/]+\.js$/i, "");
  if (/\/js\/[^/]+\.js$/i.test(clean)) return clean.replace(/\/js\/[^/]+\.js$/i, "");
  return clean.replace(/\/[^/]+$/, "");
}
function detectSrcRoot() {
  if (_cachedSrcRoot !== null) return _cachedSrcRoot;
  let selfUrl = "";
  try {
    const metaUrl = typeof import.meta !== "undefined" ? import.meta?.url : "";
    if (metaUrl && typeof metaUrl === "string") selfUrl = metaUrl;
  } catch (_) {
  }
  if (!selfUrl) {
    try {
      selfUrl = pickScriptPathFromStack(new Error().stack || "");
    } catch (_) {
    }
  }
  _cachedSrcRoot = selfUrl ? rootFromScriptPath(selfUrl) : "";
  return _cachedSrcRoot;
}
function resolveLocalAssetUrl(relPath, fallbackUrl = "") {
  const cleanRel = String(relPath || "").replace(/\\/g, "/").replace(/^\.?\//, "");
  if (!cleanRel) return fallbackUrl;
  const root = detectSrcRoot();
  if (!root) return fallbackUrl;
  const fullPath = `${root}/${cleanRel}`;
  if (/^https?:\/\//i.test(fullPath)) {
    return fullPath;
  }
  if (typeof js2Proxy === "function" && typeof getPort === "function") {
    try {
      const p = getPort();
      if (p) {
        return `http://127.0.0.1:${p}/file?path=${encodeURIComponent(fullPath)}`;
      }
    } catch (_) {
    }
  }
  const fsPath = fullPath.replace(/^file:\/\//i, "");
  const sdMatch = fsPath.match(/^\/(?:storage\/emulated\/\d+|sdcard)\/(.+)$/i);
  if (sdMatch && sdMatch[1]) {
    let origin = "";
    if (typeof getProxy === "function") {
      try {
        const pUrl = getProxy(true) || getProxy(false) || getProxy() || "";
        const m = String(pUrl).match(/^(https?:\/\/[^/]+)/i);
        if (m && m[1]) origin = m[1];
      } catch (_) {
      }
    }
    if (!origin && typeof getPort === "function") {
      try {
        const p = getPort();
        if (p) origin = `http://127.0.0.1:${p}`;
      } catch (_) {
      }
    }
    if (!origin) origin = "http://127.0.0.1:9978";
    return `${origin}/file/${sdMatch[1]}`;
  }
  return fallbackUrl;
}

export {
  LocalCache,
  VIDEO_REGEX,
  isVideoOrMusic,
  formatSize,
  formatVideoName,
  sortVideoList,
  backErr,
  defaultAction,
  PROXY_WORKER,
  safeJsonParse,
  maskCookieString,
  getMylog,
  getMyRequest,
  buildJsProxyUrl,
  detectSrcRoot,
  resolveLocalAssetUrl
};
