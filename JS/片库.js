import {
  defaultAction,
  safeJsonParse
} from "./chunk-TXWO7RHH.js";

// ok影视js源/my/release/js/片库.js
var HOST = "https://4k01.pianku.online";
var UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36";
var parseAPiUrl = "https://jx.lxyy.club/index.php?url=";
var HEADERS = {
  "User-Agent": UA
};
var VOD_ITEM_REG = /<div class="vod-item">[\s\S]*?<a href="\/voddetail\/(\d+)\.html" title="(.*?)"[\s\S]*?<img src="(.*?)"[\s\S]*?<span class="remarks">(.*?)<\/span>/g;
var CLEAN_TAG_REG = /<[^>]+>/g;
var DIRECT_URL_REG = /\.(m3u8|mp4)/i;
function buildUrl(path) {
  if (!path) return "";
  if (path.startsWith("http")) return path;
  return HOST + (path.startsWith("/") ? "" : "/") + path;
}
function mylog(...args) {
  console.log(`[片库网]`, ...args);
}
async function request(url, options = {}) {
  if (typeof http === "function") {
    return await http(url, options);
  }
  if (typeof req === "function") {
    const res = req(url, options);
    return res instanceof Promise ? await res : res;
  }
  throw new Error("未找到可用网络请求接口 (http/req)");
}
function getVodList(html) {
  if (!html) return [];
  const list = [];
  VOD_ITEM_REG.lastIndex = 0;
  let match;
  while ((match = VOD_ITEM_REG.exec(html)) !== null) {
    list.push({
      vod_id: match[1],
      vod_name: match[2],
      vod_pic: buildUrl(match[3]),
      vod_remarks: match[4].trim()
    });
  }
  mylog(`共提取到 ${list.length} 条数据`);
  return list;
}
async function init(cfg) {
  mylog("Spider Init Done");
}
async function home(filter) {
  mylog(`开始加载首页，filter=${filter}`);
  try {
    const classes = [
      { "type_id": "20", "type_name": "电影" },
      { "type_id": "37", "type_name": "剧集" },
      { "type_id": "43", "type_name": "动漫" },
      { "type_id": "45", "type_name": "综艺" }
    ];
    const filters = {
      "20": [{
        "key": "tid",
        "name": "分类",
        "value": [
          { "n": "全部", "v": "20" },
          { "n": "动作片", "v": "21" },
          { "n": "喜剧片", "v": "22" },
          { "n": "爱情片", "v": "23" },
          { "n": "科幻片", "v": "24" },
          { "n": "恐怖片", "v": "25" },
          { "n": "剧情片", "v": "26" },
          { "n": "战争片", "v": "27" },
          { "n": "惊悚片", "v": "28" },
          { "n": "犯罪片", "v": "29" },
          { "n": "冒险篇", "v": "30" },
          { "n": "动画片", "v": "31" },
          { "n": "悬疑片", "v": "32" },
          { "n": "武侠片", "v": "33" },
          { "n": "奇幻片", "v": "34" },
          { "n": "纪录片", "v": "35" },
          { "n": "其他片", "v": "36" }
        ]
      }]
    };
    const res = await request(HOST, { headers: HEADERS });
    const vodList = getVodList(res.content);
    return JSON.stringify({
      class: classes,
      filters: filter ? filters : {},
      list: vodList
    });
  } catch (e) {
    mylog(e.message);
    return JSON.stringify({ class: [], list: [] });
  }
}
async function homeVod() {
  mylog("获取首页推荐视频");
  try {
    const res = await request(HOST, { headers: HEADERS });
    const vodList = getVodList(res.content);
    return JSON.stringify({ list: vodList });
  } catch (e) {
    mylog(e.message);
    return JSON.stringify({ list: [] });
  }
}
async function category(tid, pg, filter, extend) {
  let realTid = extend && extend.tid ? extend.tid : tid;
  const page = pg || "1";
  const url = page === "1" ? `${HOST}/vodtype/${realTid}.html` : `${HOST}/vodtype/${realTid}-${page}.html`;
  mylog(`请求分类 URL: ${url}`);
  try {
    const res = await request(url, { headers: HEADERS });
    const html = res.content;
    const vodList = getVodList(html);
    let pagecount = parseInt(page) + 1;
    let total = 0;
    const pageMatch = html.match(/尾页.*?href=".*?-(\d+)\.html"/);
    if (pageMatch) {
      pagecount = parseInt(pageMatch[1]);
      total = pagecount * 24;
    }
    return JSON.stringify({ list: vodList, pagecount: Number(pagecount) || 1 });
  } catch (e) {
    mylog(e.message);
    return JSON.stringify({ list: [], page: 1, pagecount: 1, limit: 24, total: 0 });
  }
}
async function detail(id) {
  const url = `${HOST}/voddetail/${id}.html`;
  mylog(`获取详情页 URL: ${url}`);
  try {
    const res = await request(url, { headers: HEADERS });
    const html = res.content || "";
    const getMatch = (re) => {
      const m = html.match(re);
      return m ? m[1].trim() : "";
    };
    const title = getMatch(/<h1[^>]*class="detail-title"[^>]*>(.*?)(?:<span|<\/h1>)/s);
    let pic = getMatch(/class="detail-poster"[^>]*>[\s\S]*?<img src="(.*?)"/);
    if (pic) pic = buildUrl(pic);
    const remarks = getMatch(/class="detail-remarks"[^>]*>(.*?)<\/span>/);
    const content = getMatch(/class="detail-desc"[^>]*>[\s\S]*?<p>(.*?)<\/p>/);
    let director = "", actor = "", area = "", year = "";
    const metaRegex = /<(?:span|p|div)[^>]*>(导演|主演|地区|年份)[：:](.*?)(?:<\/span>|<\/p>|<\/div>)/g;
    let metaMatch;
    while ((metaMatch = metaRegex.exec(html)) !== null) {
      const key = metaMatch[1];
      const val = metaMatch[2].replace(CLEAN_TAG_REG, "").trim();
      if (key === "导演") director = val;
      else if (key === "主演") actor = val;
      else if (key === "地区") area = val;
      else if (key === "年份") year = val;
    }
    const playFromList = [];
    const tabRegex = /class="source-tab-item[^"]*"[^>]*>(.*?)<\/span>/g;
    let tabMatch;
    while ((tabMatch = tabRegex.exec(html)) !== null) {
      let from = tabMatch[1].trim();
      if (from.includes("自营4K60帧") || from.includes("自营4k60帧")) {
        from = `⚡${from}(注意直连)`;
      }
      playFromList.push(from);
    }
    const playUrlList = [];
    const panes = html.split('class="source-pane');
    for (let i = 1; i < panes.length; i++) {
      const paneHtml = panes[i].split("</div>")[0] || panes[i];
      const episodes = [];
      const epRegex = /href="(\/vodplay\/[^"]+)"[^>]*>(.*?)<\/a>/g;
      let epMatch;
      while ((epMatch = epRegex.exec(paneHtml)) !== null) {
        const epName = epMatch[2].replace(CLEAN_TAG_REG, "").trim();
        const epUrl = buildUrl(epMatch[1]);
        episodes.push(`${epName}$${epUrl}`);
      }
      if (episodes.length > 0) {
        playUrlList.push(episodes.join("#"));
      }
    }
    if (playFromList.length === 0 && playUrlList.length > 0) {
      playUrlList.forEach((_, i) => playFromList.push(`线路 ${i + 1}`));
    }
    if (playFromList.length > 1 && playFromList.length === playUrlList.length) {
      const normalFrom = [], normalUrl = [];
      const backupFrom = [], backupUrl = [];
      for (let i = 0; i < playFromList.length; i++) {
        if (playFromList[i].includes("备用")) {
          backupFrom.push(playFromList[i]);
          backupUrl.push(playUrlList[i]);
        } else {
          normalFrom.push(playFromList[i]);
          normalUrl.push(playUrlList[i]);
        }
      }
      playFromList.splice(0, playFromList.length, ...normalFrom, ...backupFrom);
      playUrlList.splice(0, playUrlList.length, ...normalUrl, ...backupUrl);
    }
    const vod = {
      vod_id: id,
      vod_name: title,
      vod_pic: pic,
      vod_type_name: "",
      vod_year: year,
      vod_area: area,
      vod_remarks: remarks,
      vod_actor: actor,
      vod_director: director,
      vod_content: content,
      vod_play_from: playFromList.join("$$$"),
      vod_play_url: playUrlList.join("$$$")
    };
    mylog(`成功解析视频详情: ${title}`);
    return JSON.stringify({ list: [vod] });
  } catch (e) {
    mylog(e.message);
    return JSON.stringify({ list: [] });
  }
}
async function search(key, quick, pg) {
  const encodedKey = encodeURIComponent(key);
  const url = `${HOST}/vodsearch/-------------.html?wd=${encodedKey}`;
  mylog(`开始搜索关键词: ${key} -> URL: ${url}`);
  try {
    const res = await request(url, { headers: HEADERS });
    const vodList = getVodList(res.content);
    return JSON.stringify({
      list: vodList,
      page: 1,
      pagecount: 1
    });
  } catch (e) {
    mylog(e.message);
    return JSON.stringify({ list: [] });
  }
}
function formatUrl(url) {
  if (!url) return "";
  return url.replace(/\\/g, "").replace(/^(https?:\/)((?!\/))/i, "$1/");
}
function extractConfig(html) {
  const videoMatch = html.match(/data-video="([^"]+)"/);
  const codeMatch = html.match(/data-code="([^"]*)"/);
  return {
    video: videoMatch ? videoMatch[1] : null,
    code: codeMatch ? codeMatch[1] : ""
  };
}
function isDirectVideoUrl(url) {
  return DIRECT_URL_REG.test(url);
}
function randomHex32() {
  let hex = "";
  for (let i = 0; i < 32; i++) {
    hex += Math.floor(Math.random() * 16).toString(16);
  }
  return hex;
}
async function resolveQlPlayer(qlUrl) {
  try {
    mylog("请求 qlplayer:", qlUrl);
    const res = await request(qlUrl, { headers: HEADERS });
    const html = res?.content || "";
    const apiTokenMatch = html.match(/apiToken\s*:\s*["']([^"']+)["']/);
    if (!apiTokenMatch) {
      mylog("未在 qlplayer 页面找到 apiToken");
      return "";
    }
    const resolveUrl = `https://svip.qlplayer.cyou/api/resolve.php?token=${encodeURIComponent(apiTokenMatch[1])}`;
    mylog("请求 qlplayer resolve:", resolveUrl);
    const res2 = await request(resolveUrl, { headers: HEADERS });
    mylog("qlplayer resolve 响应:", res2);
    const data = safeParseJSON(res2?.content || "{}");
    const finalUrl = formatUrl(data.url || "");
    mylog("qlplayer 解析结果:", finalUrl);
    return finalUrl;
  } catch (e) {
    mylog("qlplayer 解析失败:", e.message);
    return "";
  }
}
async function parseViaLxart(entryPath) {
  try {
    const entryPageUrl = buildUrl(entryPath);
    mylog("请求 lxart entry:", entryPageUrl);
    const res0 = await request(entryPageUrl, { headers: HEADERS });
    const html0 = res0?.content || "";
    const bindingMatch = html0.match(/<script[^>]*id=["']lx-binding-data["'][^>]*>([\s\S]*?)<\/script>/i);
    if (!bindingMatch) return "";
    const binding = safeJsonParse(bindingMatch[1].trim());
    const target = (binding.target || "").replace(/\\u0026/g, "&");
    const browser = binding.browser || randomHex32();
    const entryMatch = target.match(/[?&]entry=([^&]+)/);
    if (!entryMatch) return "";
    const entry = decodeURIComponent(entryMatch[1]);
    const jxHeaders = {
      ...HEADERS,
      "Content-Type": "application/json",
      "Origin": "https://jx.lxyy.club",
      "Referer": "https://jx.lxyy.club/"
    };
    const res1 = await request("https://jx.lxyy.club/entry.php", {
      method: "post",
      headers: jxHeaders,
      body: JSON.stringify({ entry, page: "", browser })
    });
    const authData = safeJsonParse(res1?.content || "{}");
    if (!authData.authorization) return "";
    const res2 = await request("https://jx.lxyy.club/parse.php", {
      method: "post",
      headers: jxHeaders,
      body: JSON.stringify({
        authorization: authData.authorization,
        browser,
        recovery: "",
        caller: HOST + "/",
        interface: "",
        excluded: []
      })
    });
    const parseData = safeJsonParse(res2?.content || "{}");
    mylog("parse.php:", parseData);
    if (!parseData.success || !parseData.url) return "";
    const parsedUrl = formatUrl(parseData.url);
    if (isDirectVideoUrl(parsedUrl) || parseData.format === "hls") {
      return parsedUrl;
    }
    if (parsedUrl.includes("web-guard.php")) {
      const guardUrl = parsedUrl.startsWith("http") ? parsedUrl : `https://jx.lxyy.club/${parsedUrl.replace(/^\/+/, "")}`;
      const res3 = await request(guardUrl, { headers: { ...HEADERS, "Referer": "https://jx.lxyy.club/" } });
      const guardHtml = res3?.content || "";
      const targetMatch = guardHtml.match(/data-target="([^"]+)"/);
      if (targetMatch) {
        const webTarget = targetMatch[1].replace(/&amp;/g, "&");
        if (webTarget.includes("qlplayer.cyou")) {
          return await resolveQlPlayer(webTarget);
        }
      }
    }
    return parsedUrl;
  } catch (e) {
    mylog("lxart 解析失败:", e.message);
    return "";
  }
}
async function parseVideoUrl(url) {
  try {
    const resoleUrl = parseAPiUrl + encodeURIComponent(url);
    mylog("解析地址", resoleUrl);
    const res1 = await request(resoleUrl, { headers: HEADERS });
    const html1 = res1?.content || "";
    const { video, code } = extractConfig(html1);
    const parseUrl = "https://jx.lxyy.club/public.php";
    const browser = randomHex32();
    const excluded = [];
    let interfaceId = "";
    const deadline = Date.now() + 18e3;
    while (Date.now() < deadline) {
      const payload = {
        url: video || url,
        code: code || "",
        browser,
        interface: interfaceId,
        excluded,
        caller: resoleUrl
      };
      mylog({ payload });
      mylog("请求 public.php", parseUrl);
      const res = await request(parseUrl, {
        method: "post",
        headers: {
          ...HEADERS,
          "Content-Type": "application/json"
        },
        body: JSON.stringify(payload)
      });
      const data = safeJsonParse(res.content || "{}");
      mylog("data", data);
      const currentId = data.interface_id || interfaceId;
      if (currentId && !excluded.includes(currentId)) {
        excluded.push(currentId);
      }
      if (data.success && data.url) {
        const finalUrl = formatUrl(data.url);
        mylog("finalUrl", finalUrl);
        if (data.format === "web" && finalUrl.includes("qlplayer.cyou")) {
          const resolved = await resolveQlPlayer(finalUrl);
          if (resolved) return resolved;
        } else if (data.format !== "web") {
          return finalUrl;
        }
      }
      const interfaces = Array.isArray(data.interfaces) ? data.interfaces : [];
      const nextRoute = interfaces.find((r) => r && r.id && !excluded.includes(r.id) && r.type === "json") || interfaces.find((r) => r && r.id && !excluded.includes(r.id));
      if (!nextRoute) break;
      interfaceId = nextRoute.id;
      mylog(`线路 ${currentId} 解析失败，重试切换线路: ${nextRoute.name} (${interfaceId})`);
    }
    return "";
  } catch (e) {
    mylog("视频解析失败:", e.message);
    return "";
  }
}
async function play(flag, id, flags) {
  const playUrl = buildUrl(id);
  mylog(`开始获取播放地址: ${playUrl}`);
  try {
    const res = await request(playUrl, { headers: HEADERS });
    const html = res.content || "";
    const match = html.match(/player_aaaa\s*=\s*(\{[\s\S]*?\})/);
    if (match && match[1]) {
      const playerData = safeJsonParse(match[1]);
      const targetUrl = playerData.url || "";
      if (isDirectVideoUrl(targetUrl)) {
        mylog("是直连，", targetUrl);
        return JSON.stringify({ parse: 0, url: targetUrl });
      }
      const lxartMatch = html.match(/data-lxart-player="([^"]+)"/);
      if (lxartMatch) {
        const lxartUrl = await parseViaLxart(lxartMatch[1].replace(/&amp;/g, "&"));
        if (lxartUrl) {
          return JSON.stringify({ parse: 0, url: lxartUrl });
        }
      }
      const finalPlayUrl = await parseVideoUrl(targetUrl);
      return JSON.stringify({ parse: 0, url: finalPlayUrl });
    } else {
      mylog("未在网页 HTML 中找到 player_aaaa 匹配项");
    }
  } catch (e) {
    mylog(`网络请求失败: ${e.message}`);
  }
  return JSON.stringify({ parse: 0, url: "" });
}
var __default = {
  init,
  home,
  homeVod,
  category,
  detail,
  search,
  play,
  action: defaultAction
};
export {
  __default as default
};
