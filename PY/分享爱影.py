      
# coding=utf-8
# !/usr/bin/python

"""

作者 丢丢喵 内容均从互联网收集而来 仅供交流学习使用 严禁用于商业用途 请于24小时内删除
         ====================Diudiumiao====================

修复说明(2026-12-03):
  1. 站点改版后各分类挂载的资源站已变化(hot_db->changzhang / short->xigua / 搜索->暴风),
     原代码统一使用已轮换的暴风域名导致列表id与详情id不在同一编号体系(点开显示错误影片),
     现改为按分类来源动态匹配 api_url,并在 vod_id 中携带来源前缀(cz_/xg_/bf_)。
  2. /api/info 解码逻辑与前端 m1() 对齐: 支持 enc_ 前缀(base64 + 逐字节 -index%5 位移)。
  3. 来源配置改为运行时从 /api/info 解析并缓存(1小时),失败时回退到内置默认值。
  4. 详情/搜索失败重试由100次降为10次,避免长时间假死。
  5. 详情页多线路聚合: 并发搜索线路配置中的直连线路,同名匹配后以 $$$ 合并,
     播放页可自由换线路;所有请求增加 timeout 防止挂死。
  6. 仅保留直连线路(厂长/极速/暴风/西瓜/优质), 解析线路(官N, 需第三方解析接口)已按要求移除。
     其中 优质(yyzy) 为备用兜底线路, 站点配置不含时自动追加。
  7. 弹幕支持: 线路配置了 danmakuApi 时在 playerContent 中返回 danmaku 字段
     (当前直连线路均无弹幕配置, 字段不会出现)。
  8. 暴风线镜像兜底: bf 主接口请求失败时自动切换镜像 bf2(内容/id完全一致),
     详情与搜索均生效, 聚合线路不重复展示镜像。

"""

from Crypto.Util.Padding import unpad
from Crypto.Util.Padding import pad
from urllib.parse import unquote
from Crypto.Cipher import ARC4
from urllib.parse import quote
from base.spider import Spider
from Crypto.Cipher import AES
from datetime import datetime
from bs4 import BeautifulSoup
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
import urllib.request
import urllib.parse
import datetime
import binascii
import requests
import base64
import json
import time
import re
import sys
import os

sys.path.append('..')

xurl = "https://iys.cc"

headerx = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/50.0.2661.87 Safari/537.36'
          }

headers = {
    'accept': 'application/json, text/plain, */*',
    'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
    'cache-control': 'no-cache',
    'pragma': 'no-cache',
    'priority': 'u=1, i',
    'referer': 'https://iys.cc/',
    'sec-ch-ua': '"Microsoft Edge";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"Windows"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0',
           }

# 内置默认来源(与 2026-12-03 站点配置一致, 仅作 /api/info 拉取失败时的回退)
DEFAULT_SOURCES = {
    'cz': 'https://api.changzhang.tv/api.php/provide/vod/from/changzhangm3u8/',
    'xg': 'https://caiji.xgzyapi.com/api.php/provide/vod/from/xiguam3u8/',
    'bf': 'https://bf.xoxowin86cisyap.com/api.php/provide/vod/',
    # 备用兜底(站点配置不含): 优质为新增直连线路; bf2 为暴风镜像(内容/id与bf完全一致), 仅在 bf 请求失败时启用
    'yy': 'https://api.yyzy-tv.vip/inc/apijson.php/provide/vod/',
    'bf2': 'https://apibfzy.com/api.php/provide/vod/',
}

DEFAULT_CAT_TAG = {}

# 内置默认线路 (tag, name, api, danmaku) — 仅直连线路
DEFAULT_LINES = [
    ('cz', '厂长', DEFAULT_SOURCES['cz'], ''),
    ('js', '极速', 'https://jszyapi.com/api.php/provide/vod/from/jsm3u8/', ''),
    ('bf', '暴风', DEFAULT_SOURCES['bf'], ''),
    ('xg', '西瓜', DEFAULT_SOURCES['xg'], ''),
    ('yy', '优质', DEFAULT_SOURCES['yy'], ''),
]

SOURCE_TTL = 3600
AGG_TTL = 600
REQ_TIMEOUT = 15


class Spider(Spider):

    def getName(self):
        return "丢丢喵"

    def _apply_line_defaults(self, lines, sources):
        # 暴风线挂镜像兜底; 优质线路若站点配置里没有则追加
        for l in lines:
            if l['tag'] == 'bf' and not l.get('fallback'):
                l['fallback'] = [sources.get('bf2') or DEFAULT_SOURCES['bf2']]
        yy_api = sources.get('yy') or DEFAULT_SOURCES['yy']
        if yy_api not in [l['api'] for l in lines]:
            lines.append(self._make_line('yy', '优质', yy_api, ''))
        return lines

    def _reset_state(self):
        self._sources = dict(DEFAULT_SOURCES)
        self._cat_tag = dict(DEFAULT_CAT_TAG)
        self._lines = self._apply_line_defaults(
            [self._make_line(t, n, a, d) for (t, n, a, d) in DEFAULT_LINES],
            self._sources)
        self._sources_time = 0
        self._agg_cache = {}

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self._reset_state()

    def init(self, extend):
        self._reset_state()

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeVideoContent(self):
        pass

    # ---------------- 线路配置 ----------------

    def _make_line(self, tag, name, api, danmaku, fallback=None):
        return {'tag': tag, 'name': name, 'api': api, 'danmaku': danmaku,
                'fallback': list(fallback or [])}

    def _parse_search_api(self, text):
        # 对齐前端 getResourceConfig(): name,api,excludeIds,enable,trySee,playerType,danmakuApi,jsonConfig...
        # jsonConfig 段内 '|||' 分隔多个 "名称,解析url"
        result = []
        for line in [l.strip() for l in (text or '').split('\n') if l.strip()]:
            parts = [p.strip() for p in line.split(',')]
            if len(parts) < 2 or not parts[1].startswith('http'):
                continue
            name, api = parts[0], parts[1]
            danmaku = ''
            json_cfg = []
            i = 6
            r6 = parts[6] if len(parts) > 6 else ''
            if '://' in r6 or r6 == '':
                danmaku = r6
                i = 7
            if len(parts) > i:
                seg = ','.join(parts[i:]).replace('|||', '\n')
                for item in [x.strip() for x in seg.split('\n') if x.strip()]:
                    pos = item.find(',')
                    if pos != -1:
                        jn, ju = item[:pos].strip(), item[pos + 1:].strip()
                        if ju.startswith('http'):
                            json_cfg.append((jn, ju))
            result.append({'name': name, 'api': api, 'danmaku': danmaku, 'parse': json_cfg})
        return result

    def fetch_site_config(self, force=False):
        # 从 /api/info 解析资源站与线路配置, 缓存 SOURCE_TTL 秒
        now = time.time()
        if not force and self._sources_time and now - self._sources_time < SOURCE_TTL:
            return self._sources, self._cat_tag
        sources = dict(DEFAULT_SOURCES)
        cat_tag = {}
        lines = []
        try:
            detail = requests.get(f'{xurl}/api/info', headers=headers, timeout=REQ_TIMEOUT)
            detail.encoding = "utf-8"
            data_json = self.decode_magic_string(detail.text.replace('"', ''))
            raw = data_json.get('data', {}) if isinstance(data_json, dict) else {}
            # 分类挂载的资源站
            field_urls = {}
            for field, tag in (('hot_db', 'cz'), ('short', 'xg')):
                value = raw.get(field, '')
                if not value or not isinstance(value, str):
                    continue
                lines_v = [l.strip() for l in value.split('\n') if l.strip()]
                api_url = ''
                cat_lines = []
                for line in lines_v:
                    if 'http' in line and api_url == '':
                        api_url = line
                    else:
                        cat_lines.append(line)
                if api_url:
                    sources[tag] = api_url
                    field_urls[tag] = api_url
                for line in cat_lines:
                    for item in line.split('|'):
                        if ',' in item:
                            parts = item.strip().split(',')
                            if len(parts) == 2:
                                cat_tag[parts[1].strip()] = tag
            # 搜索线路
            ss = raw.get('short_search', '')
            if ss and isinstance(ss, str):
                for line in ss.split('\n'):
                    line = line.strip()
                    if ',' in line:
                        parts = line.split(',', 1)
                        if parts[1].strip().startswith('http'):
                            sources['bf'] = sources.get('bf', parts[1].strip())
                            break
            # 组装线路: 仅保留直连线路, 带解析配置(jsonConfig)的线路(官N)跳过
            sa_lines = self._parse_search_api(raw.get('search_api', ''))
            oidx = 0
            for cfg in sa_lines:
                if cfg.get('parse'):
                    continue
                api = cfg['api']
                if api == field_urls.get('cz') or api == sources.get('cz'):
                    tag = 'cz'
                elif api == field_urls.get('xg') or api == sources.get('xg'):
                    tag = 'xg'
                else:
                    oidx += 1
                    tag = 'o%d' % oidx
                lines.append(self._make_line(tag, cfg['name'], api, cfg['danmaku']))
            seen_apis = {l['api'] for l in lines}
            for line in [l.strip() for l in (raw.get('short_search', '') or '').split('\n') if l.strip()]:
                parts = line.split(',', 1)
                if len(parts) == 2 and parts[1].strip().startswith('http'):
                    name, api = parts[0].strip(), parts[1].strip()
                    if api in seen_apis:
                        for l in lines:
                            if l['api'] == api:
                                l['name'] = name
                        continue
                    if api == sources.get('bf'):
                        tag = 'bf'
                    elif api == field_urls.get('xg') or api == sources.get('xg'):
                        tag = 'xg'
                    else:
                        oidx += 1
                        tag = 'o%d' % oidx
                    lines.append(self._make_line(tag, name, api, ''))
                    seen_apis.add(api)
            # bf 线路若未在任何配置中出现, 追加默认
            if sources.get('bf') not in seen_apis:
                lines.append(self._make_line('bf', '暴风', sources['bf'], ''))
            if not lines:
                raise ValueError('empty lines')
            self._sources = sources
            self._cat_tag = cat_tag if cat_tag else dict(DEFAULT_CAT_TAG)
            self._lines = self._apply_line_defaults(lines, sources)
            self._sources_time = now
        except Exception:
            self._sources = sources
            self._cat_tag = cat_tag if cat_tag else dict(DEFAULT_CAT_TAG)
            self._lines = self._apply_line_defaults(
                [self._make_line(t, n, a, d) for (t, n, a, d) in DEFAULT_LINES],
                sources)
            self._sources_time = now
        return self._sources, self._cat_tag

    def get_lines(self):
        self.fetch_site_config()
        return self._lines

    def get_source_for_cat(self, cid):
        sources, cat_tag = self.fetch_site_config()
        tag = cat_tag.get(str(cid))
        if not tag:
            tag = 'cz'
        return tag, sources.get(tag, DEFAULT_SOURCES[tag])

    def get_source_for_vod(self, vod_id):
        sources, cat_tag = self.fetch_site_config()
        vid = str(vod_id)
        if '_' in vid:
            tag = vid.split('_', 1)[0]
            if tag in sources:
                return tag, vid.split('_', 1)[1], sources[tag]
        tag = 'bf'
        return tag, vid, sources.get(tag, DEFAULT_SOURCES[tag])

    def line_by_name(self, name):
        for l in self.get_lines():
            if l['name'] == name:
                return l
        return None

    # ---------------- 解码 ----------------

    def decode_magic_string(self, encoded_str):
        def extract_b64_content(encoded_str):
            if "_" in encoded_str:
                parts = encoded_str.split('_')
                if parts[0] == 'enc' and len(parts) >= 2:
                    return parts[1]
            return encoded_str

        def add_padding(b64_content):
            missing_padding = len(b64_content) % 4
            if missing_padding:
                b64_content += '=' * (4 - missing_padding)
            return b64_content

        def decode_base64(b64_content):
            url_encoded_bytes = base64.b64decode(b64_content)
            return url_encoded_bytes.decode('utf-8')

        def decode_url_encoding(url_encoded_str):
            return urllib.parse.unquote(url_encoded_str)

        def parse_json(json_str):
            try:
                return json.loads(json_str)
            except json.JSONDecodeError:
                return json_str

        def decode_shifted(encoded_str):
            # 与前端 m1() 对齐: enc_<b64>_<suffix>, base64解码后逐字节减去 (index % 5)
            s = base64.b64decode(add_padding(encoded_str))
            shifted = bytes((b - i % 5) % 256 for i, b in enumerate(s))
            text = shifted.decode('utf-8')
            return decode_url_encoding(text)

        def decode_process(encoded_str):
            if "_" in encoded_str:
                parts = encoded_str.split('_')
                if parts[0] == 'enc' and len(parts) == 3:
                    return parse_json(decode_shifted(parts[1]))
            b64_content = extract_b64_content(encoded_str)
            padded_content = add_padding(b64_content)
            decoded_str = decode_base64(padded_content)
            unquoted_str = decode_url_encoding(decoded_str)
            return parse_json(unquoted_str)
        try:
            return decode_process(encoded_str)
        except Exception as e:
            return f"解码失败: {str(e)}"

    # ---------------- 页面逻辑 ----------------

    def homeContent(self, filter):
        def get_detail_data():
            detail = requests.get(f'{xurl}/api/info', headers=headers, timeout=REQ_TIMEOUT)
            detail.encoding = "utf-8"
            res5 = detail.text.replace('"', '')
            return self.decode_magic_string(res5)

        def extract_class_lines(source_str):
            if not source_str or not isinstance(source_str, str):
                return []
            lines = [l.strip() for l in source_str.split('\n') if l.strip()]
            cat_lines = []
            for line in lines:
                if 'http' not in line:
                    cat_lines.append(line)
            return cat_lines

        def parse_categories(cat_lines):
            categories = []
            for line in cat_lines:
                items = line.split('|')
                for item in items:
                    if ',' in item:
                        parts = item.strip().split(',')
                        if len(parts) == 2:
                            categories.append({
                                "type_id": parts[1].strip(),
                                "type_name": parts[0].strip()
                                             })
            return categories

        def add_unique_categories(all_classes, seen_ids, new_categories):
            for cat in new_categories:
                if cat['type_id'] not in seen_ids:
                    all_classes.append(cat)
                    seen_ids.add(cat['type_id'])
            return all_classes, seen_ids

        def process_data_json(data_json):
            all_classes = []
            seen_ids = set()
            if isinstance(data_json, dict) and 'data' in data_json:
                raw_data = data_json['data']
                if 'hot_db' in raw_data:
                    categories = parse_categories(extract_class_lines(raw_data['hot_db']))
                    all_classes, seen_ids = add_unique_categories(all_classes, seen_ids, categories)
                if 'short' in raw_data:
                    categories = parse_categories(extract_class_lines(raw_data['short']))
                    all_classes, seen_ids = add_unique_categories(all_classes, seen_ids, categories)
            return all_classes
        result = {"class": []}
        data_json = get_detail_data()
        all_classes = process_data_json(data_json)
        result['class'] = all_classes
        self.fetch_site_config(force=True)
        return result

    def categoryContent(self, cid, pg, filter, ext):
        def get_page_number(pg):
            return int(pg) if pg else 1

        def build_request_data(api_url, cid, page):
            return {
                'type': cid,
                'page': page,
                'api_url': api_url
                   }

        def fetch_category_data(api_url, cid, page):
            json_data = build_request_data(api_url, cid, page)
            detail = requests.post(f'{xurl}/api/hot', headers=headers, json=json_data, timeout=REQ_TIMEOUT)
            detail.encoding = "utf-8"
            return detail.json()

        def create_video_item(vod, tag):
            return {
                "vod_id": f"{tag}_{vod['id']}",
                "vod_name": vod['title'],
                "vod_pic": vod['cover'],
                "vod_remarks": vod.get('vod_remarks', '暂无备注')
                   }

        def process_video_list(data, tag):
            videos = []
            for vod in data['data']:
                video_item = create_video_item(vod, tag)
                videos.append(video_item)
            return videos

        def build_result(videos, pg):
            return {
                'list': videos,
                'page': pg,
                'pagecount': 9999,
                'limit': 90,
                'total': 999999
                   }
        page = get_page_number(pg)
        tag, api_url = self.get_source_for_cat(cid)
        data = fetch_category_data(api_url, cid, page)
        videos = process_video_list(data, tag)
        return build_result(videos, pg)

    def _find_in_search(self, line, name):
        # 在指定线路搜索并返回同名影片的播放地址(找不到返回 None)
        # 线路配置了 fallback(镜像) 时, 仅在请求失败时依次尝试, 内容一致的镜像不再重复匹配
        apis = [line.get('api')] + list(line.get('fallback') or [])
        items = None
        for api in apis:
            if not api:
                continue
            try:
                resp = requests.post(f'{xurl}/api/search', headers=headers,
                                     json={'api': api, 'keyword': name}, timeout=REQ_TIMEOUT)
                data = resp.json()
                if data.get('success') is False:
                    # iys 代理返回失败(上游不可达等), 尝试下一个接口
                    continue
                items = data.get('data') or []
                break
            except Exception:
                continue
        if items is None:
            return None
        for it in items:
            if str(it.get('vod_name', '')).strip() == name and it.get('vod_play_url'):
                return it['vod_play_url']
        for it in items:
            if name and name in str(it.get('vod_name', '')) and it.get('vod_play_url'):
                return it['vod_play_url']
        return None

    def _aggregate_lines(self, tag, name, primary_urls):
        # 主线路在前, 其余线路并发搜索同名影片合并
        cache_key = f"{tag}_{name}"
        cached = self._agg_cache.get(cache_key)
        now = time.time()
        if cached and now - cached[0] < AGG_TTL:
            return cached[1]
        segments = [(tag, primary_urls)]
        others = [l for l in self.get_lines() if l['tag'] != tag and l.get('api')]

        def worker(line):
            urls = self._find_in_search(line, name)
            return (line['tag'], urls) if urls else None

        try:
            with ThreadPoolExecutor(max_workers=6) as ex:
                for res in ex.map(worker, others):
                    if res:
                        segments.append(res)
        except Exception:
            pass
        # 按 get_lines 的配置顺序稳定排序(主线路始终第一)
        order = {l['tag']: i for i, l in enumerate(self.get_lines())}
        segments_sorted = [segments[0]] + sorted(segments[1:], key=lambda s: order.get(s[0], 99))
        self._agg_cache[cache_key] = (now, segments_sorted)
        return segments_sorted

    def detailContent(self, ids):
        def get_video_id(ids):
            return ids[0] if ids else ""

        def build_request_data(api_url, did):
            return {
                'api': api_url,
                'ids': did
                   }

        def fetch_detail_with_retry(json_data, max_retries=10):
            retry_count = 0
            while retry_count < max_retries:
                response = requests.post(f'{xurl}/api/detail', headers=headers, json=json_data, timeout=REQ_TIMEOUT)
                response.encoding = "utf-8"
                data = response.json()
                if data.get('success') is False and data.get('message') == '获取详情失败':
                    time.sleep(1)
                    retry_count += 1
                else:
                    return data
            return None

        def fetch_detail_multi(api_url, did):
            # 主接口重试失败后, 尝试镜像兜底(仅 bf 配置了 bf2, 内容/id 完全一致)
            apis = [api_url]
            if api_url == self._sources.get('bf'):
                mirror = self._sources.get('bf2') or DEFAULT_SOURCES['bf2']
                if mirror and mirror != api_url:
                    apis.append(mirror)
            last = None
            for i, api in enumerate(apis):
                data = fetch_detail_with_retry(build_request_data(api, did),
                                               max_retries=3 if i == 0 and len(apis) > 1 else 10)
                if data and data.get('data'):
                    return data
                last = data
            return last

        def build_result(videos):
            return {'list': videos}
        raw_id = get_video_id(ids)
        if not raw_id:
            return {}
        tag, did, api_url = self.get_source_for_vod(raw_id)
        data = fetch_detail_multi(api_url, did)
        if not data:
            return {}
        vod_data = data['data']
        vod_name = str(vod_data.get('vod_name', '') or '').strip()
        primary_urls = vod_data.get('vod_play_url', '')
        if vod_name and primary_urls:
            segments = self._aggregate_lines(tag, vod_name, primary_urls)
        else:
            segments = [(tag, primary_urls)]
        lines_map = {l['tag']: l['name'] for l in self.get_lines()}
        play_from = '$$$'.join(lines_map.get(t, '爱影视专线') for t, _ in segments)
        play_url = '$$$'.join(u for _, u in segments)
        video_item = {
            "vod_id": f"{tag}_{did}",
            "vod_name": vod_name,
            "vod_pic": vod_data.get('vod_pic', ''),
            "vod_director": vod_data.get('vod_director', ''),
            "vod_actor": vod_data.get('vod_actor', ''),
            "vod_remarks": vod_data.get('vod_remarks', ''),
            "vod_year": vod_data.get('vod_year', ''),
            "vod_area": vod_data.get('vod_area', ''),
            "vod_content": '😸丢丢为您介绍剧情📢' + str(vod_data.get('vod_content', '') or ''),
            "vod_play_from": play_from,
            "vod_play_url": play_url
               }
        return build_result([video_item])

    def playerContent(self, flag, id, vipFlags):
        result = {}
        result["parse"] = 0
        result["playUrl"] = ''
        result["url"] = id
        result["header"] = headerx
        # 弹幕: 线路配置了 danmakuApi 时附带
        line = self.line_by_name(flag) if flag else None
        if line and line.get('danmaku'):
            result["danmaku"] = line['danmaku'] + quote(str(id))
        return result

    def searchContentPage(self, key, quick, pg):
        def fetch_search_with_retry(json_data, max_retries=10):
            retry_count = 0
            while retry_count < max_retries:
                response = requests.post(f'{xurl}/api/search', headers=headers, json=json_data, timeout=REQ_TIMEOUT)
                response.encoding = "utf-8"
                data = response.json()
                if data.get('success') is False and data.get('message') == '搜索失败，请稍后再试':
                    time.sleep(1)
                    retry_count += 1
                else:
                    return data
            return None

        def fetch_search_multi(key):
            # 主接口(暴风)重试失败后, 尝试镜像兜底(bf2, 内容/id完全一致)
            sources, cat_tag = self.fetch_site_config()
            apis = [sources.get('bf', DEFAULT_SOURCES['bf'])]
            mirror = sources.get('bf2') or DEFAULT_SOURCES['bf2']
            if mirror and mirror != apis[0]:
                apis.append(mirror)
            for i, api in enumerate(apis):
                data = fetch_search_with_retry({'api': api, 'keyword': key},
                                               max_retries=2 if i == 0 and len(apis) > 1 else 10)
                if data and (data.get('data') or []):
                    return data
            return None

        def create_video_item(vod):
            return {
                "vod_id": f"bf_{vod['vod_id']}",
                "vod_name": vod['vod_name'],
                "vod_pic": vod['vod_pic'],
                "vod_remarks": vod.get('vod_remarks', '暂无备注')
                   }

        def process_search_results(data):
            videos = []
            if 'data' in data:
                for vod in data['data']:
                    video_item = create_video_item(vod)
                    videos.append(video_item)
            return videos

        def build_result(videos, pg):
            return {
                'list': videos,
                'page': pg,
                'pagecount': 9999,
                'limit': 90,
                'total': 999999
                   }
        sources, cat_tag = self.fetch_site_config()
        data = fetch_search_multi(key)
        if not data:
            return {"list": []}
        videos = process_search_results(data)
        return build_result(videos, pg)

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, '1')

    def localProxy(self, params):
        if params['type'] == "m3u8":
            return self.proxyM3u8(params)
        elif params['type'] == "media":
            return self.proxyMedia(params)
        elif params['type'] == "ts":
            return self.proxyTs(params)
        return None

    