"""
@header({
  searchable: 1,
  filterable: 0,
  quickSearch: 1,
  title: '椰子4K',
  lang: 'hipy',
})
"""
# -*- coding: utf-8 -*-
# 椰子4K TVBox Python 源 v2（gRPC+protobuf，纯标准库：手写 HTTP/2、Ed25519、X25519、AES）
# v2 修复（2026-12-25，真机反馈只有独家-1 能播）：
#  1. 独家-8(zy1080_01) 服务端未配置解析(404)：改用 vod_1080 别名解析，实测出链。
#  2. VIP4K 清单里的分片/密钥域名 m3u8.meilinvps.com 恒 403，清单域名
#     m3u8-1.meilinvps.com 正常：HLS 一律走本地代理改写清单并换域名。
#  3. 独家-7/9 分片是 PNG 头伪装 TS、4K独家-4 分片 .png 后缀、独家-9 清单
#     pan1.php 无 .m3u8 后缀：本地代理剥 PNG 头、统一出 video/MP2T，
#     播放结果带 format 提示，另附直链作第二清晰度兜底。
#  4. 4K独家-2 直链是 .image 后缀 MP4：带 format=video/mp4 + #.mp4 尾缀。
#  5. 设备身份/会话/域名落壳子缓存，冷启动点播只剩一次解析请求；
#     Ed25519 改扩展坐标（原仿射坐标每步求逆，手机上慢一个量级）；
#     HTTP/2 连接复用，不再每请求重连 TLS。
#  6. http 路径的线(备用/QQ/QY)原版直连：备用直链恒 404、官方页嗅探多半
#     失败；实测它们同样要过 ParsePlayUrl 才出可播 m3u8，MG/BL 解析失败
#     再回落嗅探。解析失败不再把 yezi:// 令牌丢给嗅探器。
import socket, ssl, os as _os, base64 as _b64, struct, time, hashlib, hmac, base64, json, os, re, threading, urllib.request, urllib.parse, gzip, io, secrets, string

PKG="com.asjdhjhd.mgd.p4"; VER="1.0.3"; SAFE="AKgCM4C6ECGA4sk0GzerSvqh2oF9p_fp"
BOOT=["http://oss.xn--vhq504a1oxpsijky.com/yezi.txt","https://1848463092.cdn.123clouddisk.com/1848463092/cct/yezi.txt","https://1844283286.cdn.123clouddisk.com/1844283286/yybfyynb/yezi.txt"]

# AES encrypt pure
def _gf_mul(a,b):
    r=0
    while b:
        if b&1: r^=a
        a=((a<<1)^0x1b)&0xff if a&0x80 else (a<<1)&0xff; b>>=1
    return r
def _gf_inv(a):
    if a==0: return 0
    r=1
    for _ in range(254): r=_gf_mul(r,a)
    return r
SBOX=[]
for i in range(256):
    x=_gf_inv(i); s=x
    for _ in range(4):
        x=((x<<1)|(x>>7))&0xff; s^=x
    SBOX.append((s^0x63)&0xff)
assert SBOX[0]==0x63 and SBOX[1]==0x7c and SBOX[0x53]==0xed
RCON=[1,2,4,8,16,32,64,128,27,54,108,216,171,77]
def aes_key_expand(key):
    Nk=len(key)//4; Nr=Nk+6; w=[list(key[i*4:i*4+4]) for i in range(Nk)]
    for i in range(Nk,4*(Nr+1)):
        t=list(w[i-1])
        if i%Nk==0:
            t=[SBOX[t[1]]^RCON[i//Nk-1],SBOX[t[2]],SBOX[t[3]],SBOX[t[0]]]
        elif Nk>6 and i%Nk==4:
            t=[SBOX[c] for c in t]
        w.append([w[i-Nk][j]^t[j] for j in range(4)])
    return w,Nr
def aes_encrypt_block(key,block):
    w,Nr=aes_key_expand(key)
    s=[[block[r+4*c] for c in range(4)] for r in range(4)]
    def add(rnd):
        for c in range(4):
            for r in range(4): s[r][c]^=w[rnd*4+c][r]
    def sub():
        for r in range(4):
            for c in range(4): s[r][c]=SBOX[s[r][c]]
    def shift():
        for r in range(1,4): s[r]=s[r][r:]+s[r][:r]
    def xtime(a): return ((a<<1)^0x1b)&0xff if a&0x80 else (a<<1)&0xff
    def mix():
        for c in range(4):
            a=[s[r][c] for r in range(4)]
            s[0][c]=xtime(a[0])^xtime(a[1])^a[1]^a[2]^a[3]
            s[1][c]=a[0]^xtime(a[1])^xtime(a[2])^a[2]^a[3]
            s[2][c]=a[0]^a[1]^xtime(a[2])^xtime(a[3])^a[3]
            s[3][c]=xtime(a[0])^a[0]^a[1]^a[2]^xtime(a[3])
    add(0)
    for rnd in range(1,Nr):
        sub();shift();mix();add(rnd)
    sub();shift();add(Nr)
    return bytes(s[r][c] for c in range(4) for r in range(4))
def aes_ecb_b64(key_str,plain):
    key=key_str.encode(); data=plain.encode()
    pad=16-len(data)%16; data+=bytes([pad])*pad
    return base64.b64encode(b''.join(aes_encrypt_block(key,data[i:i+16]) for i in range(0,len(data),16))).decode()

# Ed25519 pure
_b=256; _q=2**255-19; _l=2**252+27742317777372353535851937790883648493
_d=-121665*pow(121666,_q-2,_q)%_q; _I=pow(2,(_q-1)//4,_q)
_By=4*pow(5,_q-2,_q)%_q; _Bx=pow((_By*_By-1)*pow(_d*_By*_By+1,_q-2,_q)%_q,(_q+3)//8,_q)
if (_Bx*_Bx-((_By*_By-1)*pow(_d*_By*_By+1,_q-2,_q)))%_q!=0: _Bx=_Bx*_I%_q
if _Bx&1: _Bx=_q-_Bx
_B=[_Bx%_q,_By%_q]
# 扩展坐标 (X,Y,Z,T)，x=X/Z, y=Y/Z, T=XY/Z：加法/倍点全程无求逆，
# 只在编码时求一次逆。原仿射坐标每步两次 pow 求逆，手机上一次签名数秒。
def _ed_ext(P):
    x,y=P; return [x%_q,y%_q,1,x*y%_q]
def _ed_add(P,Q):
    X1,Y1,Z1,T1=P; X2,Y2,Z2,T2=Q
    A=(Y1-X1)*(Y2-X2)%_q; B=(Y1+X1)*(Y2+X2)%_q
    C=2*_d*T1*T2%_q; D=2*Z1*Z2%_q
    E=(B-A)%_q; F=(D-C)%_q; G=(D+C)%_q; H=(B+A)%_q
    return [E*F%_q,G*H%_q,F*G%_q,E*H%_q]
def _ed_double(P):
    X1,Y1,Z1,T1=P
    A=X1*X1%_q; B=Y1*Y1%_q; C=2*Z1*Z1%_q; D=(-A)%_q
    E=((X1+Y1)*(X1+Y1)-A-B)%_q; G=(D+B)%_q; F=(G-C)%_q; H=(D-B)%_q
    return [E*F%_q,G*H%_q,F*G%_q,E*H%_q]
def _ed_mul(P,e):
    Q=[0,1,1,0]; P=_ed_ext(P)
    while e>0:
        if e&1: Q=_ed_add(Q,P)
        P=_ed_double(P); e>>=1
    return Q
def _ed_encode(P):
    X,Y,Z,T=P; zi=pow(Z,_q-2,_q); x=X*zi%_q; y=Y*zi%_q
    bits=[(y>>i)&1 for i in range(255)]+[x&1]
    return bytes(sum(bits[i*8+j]<<j for j in range(8)) for i in range(32))
def _ed_scalar(seed):
    h=hashlib.sha512(seed).digest(); a=int.from_bytes(h[:32],'little')
    a&= (1<<254)-8; a|=(1<<254); return a,h
def ed_public(seed):
    a,_=_ed_scalar(seed); return _ed_encode(_ed_mul(_B,a))
def ed_sign(seed,msg):
    a,h=_ed_scalar(seed); pk=_ed_encode(_ed_mul(_B,a))
    r=int.from_bytes(hashlib.sha512(h[32:]+msg).digest(),'little')%_l
    R=_ed_encode(_ed_mul(_B,r))
    k=int.from_bytes(hashlib.sha512(R+pk+msg).digest(),'little')%_l
    S=(r+k*a)%_l
    return R+S.to_bytes(32,'little')

def x25519(scalar,u_bytes):
    p=2**255-19; a24=121665
    k=bytearray(scalar); k[0]&=248; k[31]&=127; k[31]|=64
    n=int.from_bytes(k,'little'); u=int.from_bytes(u_bytes,'little')&((1<<255)-1)
    x1=u; x2=1; z2=0; x3=u; z3=1; swap=0
    for t in range(254,-1,-1):
        bit=(n>>t)&1; swap^=bit
        if swap: x2,x3=x3,x2; z2,z3=z3,z2
        swap=bit
        A=(x2+z2)%p; AA=A*A%p; B=(x2-z2)%p; BB=B*B%p; E=(AA-BB)%p
        C=(x3+z3)%p; D=(x3-z3)%p; DA=D*A%p; CB=C*B%p
        x3=(DA+CB)**2%p; z3=x1*(DA-CB)**2%p; x2=AA*BB%p; z2=E*(AA+a24*E)%p
    if swap: x2,x3=x3,x2; z2,z3=z3,z2
    return (x2*pow(z2,p-2,p)%p).to_bytes(32,'little')
def x25519_public(scalar): return x25519(scalar,(9).to_bytes(32,'little'))

def hkdf(ikm,info,n=32):
    prk=hmac.new(bytes(32),ikm,hashlib.sha256).digest(); out=b''; t=b''; i=1
    while len(out)<n:
        t=hmac.new(prk,t+info+bytes([i]),hashlib.sha256).digest(); out+=t; i+=1
    return out[:n]
def nonce():
    alpha="1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return ''.join(secrets.choice(alpha) for _ in range(16))

# protobuf
def pb_varint(v):
    v&= (1<<64)-1; out=bytearray()
    while True:
        b=v&0x7f; v>>=7
        if v: out.append(b|0x80)
        else: out.append(b); break
    return bytes(out)
class Pb:
    def __init__(self): self.b=bytearray()
    def v(self,f,val):
        self.b+=pb_varint(f<<3); self.b+=pb_varint(val); return self
    def s(self,f,val):
        if val is None or val=='': return self
        d=val.encode() if isinstance(val,str) else val
        self.b+=pb_varint((f<<3)|2); self.b+=pb_varint(len(d)); self.b+=d; return self
    def done(self): return bytes(self.b)
def pb_raw(data):
    fields={}; i=0
    def read_varint(i):
        shift=0; result=0
        while True:
            b=data[i]; i+=1; result|=(b&0x7f)<<shift
            if not b&0x80: break
            shift+=7
        return result,i
    while i<len(data):
        tag,i=read_varint(i); f=tag>>3; wt=tag&7
        if wt==0: val,i=read_varint(i); fields.setdefault(f,[]).append((wt,val))
        elif wt==2:
            ln,i=read_varint(i); val=data[i:i+ln]; i+=ln; fields.setdefault(f,[]).append((wt,val))
        elif wt==1: val=data[i:i+8]; i+=8; fields.setdefault(f,[]).append((wt,val))
        elif wt==5: val=data[i:i+4]; i+=4; fields.setdefault(f,[]).append((wt,val))
        else: break
    return fields
def decode_msg(data,schema):
    out={}
    for f,vals in pb_raw(data).items():
        sch=schema.get(f)
        if not sch: continue
        name,typ=sch[0],sch[1]; sub=sch[2] if len(sch)>2 else None
        def conv(wt,val):
            if typ=='s': return val.decode('utf-8','replace') if isinstance(val,bytes) else str(val)
            if typ=='i': return val if isinstance(val,int) else int.from_bytes(val,'little')
            if typ=='b': return bool(val)
            if typ=='d':
                import struct as st
                if wt==1: return st.unpack('<d',val)[0]
                if wt==5: return st.unpack('<f',val)[0]
                return float(val)
            if typ in ('m','rm'): return decode_msg(val,sub or {})
            if typ=='rs': return val.decode('utf-8','replace')
            if typ=='map':
                # map<string,string> entry: 1=key 2=value
                e=pb_raw(val); k=e.get(1,[(2,b'')])[0][1].decode('utf-8','replace'); v=e.get(2,[(2,b'')])[0][1]
                return (k, v.decode('utf-8','replace') if isinstance(v,bytes) else str(v))
            return val
        if typ=='rm':
            out.setdefault(name,[]).append(conv(*vals[0]) if False else decode_msg(vals[0][1],sub or {})) if False else None
            out[name]=[decode_msg(v[1],sub or {}) for v in vals]
        elif typ=='rs':
            out[name]=[v[1].decode('utf-8','replace') for v in vals]
        elif typ=='map':
            d={}
            for wt,val in vals:
                k,v=conv(wt,val); d[k]=v
            out[name]=d
        else:
            out[name]=conv(*vals[-1])
    return out

# HTTP2 minimal
STATIC={':authority':1,':method':2,':path':4,':scheme':6,'accept-charset':15,'accept-encoding':16,'accept-language':17,'accept-ranges':18,'accept':19,'access-control-allow-origin':20,'age':21,'allow':22,'authorization':23,'cache-control':24,'content-disposition':25,'content-encoding':26,'content-language':27,'content-length':28,'content-location':29,'content-range':30,'content-type':31,'cookie':32,'date':33,'etag':34,'expect':35,'expires':36,'from':37,'host':38,'if-match':39,'if-modified-since':40,'if-none-match':41,'if-range':42,'if-unmodified-since':43,'last-modified':44,'link':45,'location':46,'max-forwards':47,'proxy-authenticate':48,'proxy-authorization':49,'range':50,'referer':51,'refresh':52,'retry-after':53,'server':54,'set-cookie':55,'strict-transport-security':56,'transfer-encoding':57,'user-agent':58,'vary':59,'via':60,'www-authenticate':61}
def hpack_int(val,prefix,first):
    maxv=(1<<prefix)-1
    if val<maxv: return bytes([first|val])
    out=bytearray([first|maxv]); val-=maxv
    while val>=128:
        out.append((val&0x7f)|0x80); val>>=7
    out.append(val); return bytes(out)
def hpack_str(s):
    d=s.encode(); return hpack_int(len(d),7,0)+d
def encode_headers(headers):
    out=bytearray()
    for name,val in headers:
        idx=STATIC.get(name,0)
        if idx:
            out+=hpack_int(idx,4,0x00)
        else:
            out+=hpack_int(0,4,0x00); out+=hpack_str(name)
        out+=hpack_str(val)
    return bytes(out)
def h2_frame(typ,flags,sid,payload):
    return len(payload).to_bytes(3,'big')+bytes([typ,flags])+sid.to_bytes(4,'big')+payload
class H2:
    def __init__(self,host,port=443,timeout=15):
        ctx=ssl.create_default_context(); ctx.set_alpn_protocols(['h2'])
        proxy=_os.environ.get('https_proxy') or _os.environ.get('HTTPS_PROXY') or ''
        if proxy:
            pu=urllib.parse.urlparse(proxy)
            raw=socket.create_connection((pu.hostname,pu.port or 3128),timeout=timeout)
            auth=''
            if pu.username:
                auth='Proxy-Authorization: Basic '+_b64.b64encode(f"{urllib.parse.unquote(pu.username)}:{urllib.parse.unquote(pu.password or '')}".encode()).decode()+'\r\n'
            raw.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{auth}Proxy-Connection: Keep-Alive\r\n\r\n".encode())
            resp=b''
            while b'\r\n\r\n' not in resp:
                chunk=raw.recv(4096)
                if not chunk: raise IOError('proxy closed')
                resp+=chunk
            if b' 200 ' not in resp.split(b'\r\n')[0]: raise IOError('proxy '+resp[:100].decode('utf-8','replace'))
        else:
            raw=socket.create_connection((host,port),timeout=timeout)
        self.sock=ctx.wrap_socket(raw,server_hostname=host)
        self.sock.settimeout(timeout); self.buf=b''; self.next_sid=1
        self.sock.sendall(b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n')
        settings=b''.join(struct.pack('>HI',k,v) for k,v in [(1,4096),(2,0),(3,0),(4,16777216),(5,16384),(6,16384)])
        # java sends weird settings; use standard
        self.sock.sendall(h2_frame(4,0,0,settings))
    def readn(self,n):
        while len(self.buf)<n:
            chunk=self.sock.recv(65536)
            if not chunk: raise IOError('closed')
            self.buf+=chunk
        out,self.buf=self.buf[:n],self.buf[n:]; return out
    def read_frame(self):
        h=self.readn(9); ln=int.from_bytes(h[:3],'big'); typ=h[3]; flags=h[4]; sid=int.from_bytes(h[5:],'big')&0x7fffffff
        payload=self.readn(ln) if ln else b''
        return typ,flags,sid,payload
    def post(self,path,host,headers,body):
        sid=self.next_sid; self.next_sid+=2
        hdrs=[(':method','POST'),(':scheme','https'),(':authority',host),(':path',path)]+headers
        self.sock.sendall(h2_frame(1,0x4,sid,encode_headers(hdrs)))
        i=0
        while i<len(body):
            chunk=body[i:i+16384]; i+=len(chunk)
            self.sock.sendall(h2_frame(0,1 if i>=len(body) else 0,sid,chunk))
        if not body: self.sock.sendall(h2_frame(0,1,sid,b''))
        if sid==1:
            self.sock.sendall(h2_frame(8,0,0,struct.pack('>I',8388608)))
        self.sock.sendall(h2_frame(8,0,sid,struct.pack('>I',8388608)))
        data=bytearray(); done=False; length=0
        while not done:
            typ,flags,fsid,payload=self.read_frame()
            if fsid not in (0,sid): continue
            if typ==0 and fsid==sid:
                data+=payload; length+=len(payload)
                if length>=32768:
                    self.sock.sendall(h2_frame(8,0,sid,struct.pack('>I',length))); length=0
                if flags&1: done=True
            elif typ==1 and fsid==sid:
                if flags&1: done=True
            elif typ==3 and fsid==sid:
                raise IOError('RST_STREAM '+payload.hex())
            elif typ==4 and not flags&1:
                self.sock.sendall(h2_frame(4,1,0,b''))
            elif typ==7:
                raise IOError('GOAWAY')
            elif typ==6 and not flags&1:
                self.sock.sendall(h2_frame(6,1,0,payload))
        return bytes(data)
    def close(self):
        try: self.sock.close()
        except: pass

class Client:
    def __init__(self,spider=None):
        self.domain=''; self.search_domain=''; self.watch_domain=''
        self.epoch=0; self.session_key=None; self.session_expire=0
        uid=str(__import__('uuid').uuid4())
        self.device_id=hashlib.sha256(f"juzi-device-v1|{uid}".encode()).hexdigest()
        self.seed=os.urandom(32); self.ready=False
        self.spider=spider; self._conns={}; self._lock=threading.RLock()
        self._load_cache()
    # 设备身份/会话落壳子缓存：冷启动点播省掉 bootstrap+enroll+handshake
    # 三趟网络（原版每冷启动四趟，点播 15 秒超时内很容易耗光）。
    def _load_cache(self):
        try:
            get=getattr(self.spider,'getCache',None)
            if not get: return
            v=get('yezi4k_session_v2')
            if isinstance(v,str): v=json.loads(v)
            if not isinstance(v,dict): return
            if v.get('device_id') and v.get('seed'):
                self.device_id=v['device_id']; self.seed=bytes.fromhex(v['seed'])
            self.epoch=int(v.get('epoch') or 0)
            if v.get('session_key'):
                self.session_key=bytes.fromhex(v['session_key'])
                self.session_expire=int(v.get('session_expire') or 0)
            self.domain=v.get('domain') or ''; self.search_domain=v.get('search_domain') or ''
            self.watch_domain=v.get('watch_domain') or ''
        except Exception:
            pass
    def _save_cache(self):
        try:
            put=getattr(self.spider,'setCache',None)
            if not put: return
            put('yezi4k_session_v2',{
                'device_id':self.device_id,'seed':self.seed.hex(),'epoch':self.epoch,
                'session_key':self.session_key.hex() if self.session_key else '',
                'session_expire':self.session_expire,'domain':self.domain,
                'search_domain':self.search_domain,'watch_domain':self.watch_domain})
        except Exception:
            pass
    def ensure_domain(self,force=False):
        if self.domain and not force: return self.domain
        for u in BOOT:
            try:
                txt=urllib.request.urlopen(u,timeout=6).read().decode()
                cfg=json.loads(txt)
                if cfg.get('domain'):
                    self.domain=cfg['domain'].rstrip('/'); self.search_domain=(cfg.get('search_domain') or self.domain).rstrip('/'); self.watch_domain=(cfg.get('watch_domain') or self.domain).rstrip('/')
                    self._save_cache()
                    return self.domain
            except Exception: pass
        if self.domain: return self.domain
        raise IOError('bootstrap fail')
    def app_auth(self):
        ts=int(time.time()*1000)
        plain=f"pkg={urllib.parse.quote_plus(PKG)}&ver={urllib.parse.quote_plus(VER)}&ts={ts}"
        return [('x-pkg',PKG),('x-ver',VER),('x-app-auth',aes_ecb_b64(SAFE,plain))]
    def device_sign(self,path,extra):
        if not self.session_key or self.session_expire<int(time.time()*1000)+60000:
            self.handshake()
        ts=int(time.time()*1000); nc=nonce()
        msg=f"{self.device_id}\n{self.epoch}\n{path}\n{ts}\n{nc}\n{extra or ''}"
        sign=hmac.new(self.session_key,msg.encode(),hashlib.sha256).hexdigest()
        return [('x-device-id',self.device_id),('x-device-epoch',str(self.epoch)),('x-sign-ts',str(ts)),('x-sign-nonce',nc),('x-sign',sign)]
    def grpc(self,path,body,signed=False,extra=''):
        self.ensure_domain()
        framed=b'\x00'+len(body).to_bytes(4,'big')+body
        last=None
        with self._lock:
            for attempt in range(2):
                base=self.search_domain if path.startswith('/api.v1.SearchService/') and self.search_domain else self.domain
                host=urllib.parse.urlparse(base).hostname; port=urllib.parse.urlparse(base).port or 443
                headers=[('te','trailers'),('content-type','application/grpc'),('user-agent','grpc-dart/5.2.0 (dart/3.11.5)'),('grpc-timeout','12000m'),('grpc-accept-encoding','identity,gzip'),('accept-encoding','identity')]
                headers+=self.app_auth()
                if signed: headers+=self.device_sign(path,extra)
                h2=self._conns.get(host)
                try:
                    if h2 is None:
                        h2=H2(host,port,12); self._conns[host]=h2
                    resp=h2.post(path,host,headers,framed)
                    if resp: return self.unframe(resp)
                    raise IOError('empty resp')
                except Exception as e:
                    last=e
                    self._conns.pop(host,None)
                    if h2: h2.close()
                    if attempt==0:
                        # 缓存域名可能已轮换：刷新一次再重试
                        try: self.ensure_domain(force=True)
                        except Exception: pass
        raise last
    def unframe(self,data):
        out=bytearray(); i=0
        while i+5<=len(data):
            flag=data[i]; ln=int.from_bytes(data[i+1:i+5],'big'); i+=5
            chunk=data[i:i+ln]; i+=ln
            if flag&1: chunk=gzip.decompress(chunk)
            out+=chunk
        return bytes(out)
    def api(self,path,pb,schema,signed=False,extra=''):
        resp=decode_msg(self.grpc(path,pb.done(),signed,extra),schema)
        if resp.get('code',0) not in (0,200): raise IOError(f"{path} code={resp.get('code')} msg={resp.get('msg')}")
        return resp
    def enroll(self):
        ts=int(time.time()*1000); pub=ed_public(self.seed).hex()
        msg=f"juzi-enroll-v1\n{self.device_id}\n{pub}\n{ts}"
        sig=base64.b64encode(ed_sign(self.seed,msg.encode())).decode()
        pb=Pb().s(1,self.device_id).s(2,pub).s(3,f"android/{VER}").s(4,VER).v(5,ts).s(6,nonce()).s(7,sig)
        schema={1:('code','i'),2:('msg','s'),3:('deviceEpoch','i'),4:('sessionTtlSec','i')}
        resp=decode_msg(self.grpc('/api.v1.AppConfigService/DeviceEnroll',pb.done()),schema)
        if resp.get('code',0) not in (0,200): raise IOError(f"enroll {resp}")
        self.epoch=resp.get('deviceEpoch',0); self._save_cache(); return self.epoch
    def session_handshake(self):
        priv=os.urandom(32); pub=x25519_public(priv).hex(); ts=int(time.time()*1000); nc=nonce()
        msg=f"juzi-session-v1\n{self.device_id}\n{self.epoch}\n{pub}\n{nc}\n{ts}"
        sig=base64.b64encode(ed_sign(self.seed,msg.encode())).decode()
        pb=Pb().s(1,self.device_id).v(2,self.epoch).s(3,pub).s(4,nc).v(5,ts).s(6,sig)
        schema={1:('code','i'),2:('msg','s'),3:('srvSessionPubKey','s'),4:('ttlSec','i')}
        resp=decode_msg(self.grpc('/api.v1.AppConfigService/SessionHandshake',pb.done()),schema)
        if resp.get('code',0) not in (0,200): raise IOError(f"session {resp}")
        srv=bytes.fromhex(resp['srvSessionPubKey'])
        shared=x25519(priv,srv)
        self.session_key=hkdf(shared,b'juzi-session-v1',32)
        ttl=resp.get('ttlSec') or 1800
        self.session_expire=int(time.time()*1000)+ttl*1000
        self._save_cache()
        return True
    def handshake(self):
        self.ensure_domain()
        if not self.epoch: self.enroll()
        try:
            return self.session_handshake()
        except Exception:
            # 缓存的 epoch 可能已失效：重新 enroll 一次再握手
            self.epoch=0; self.enroll()
            return self.session_handshake()
    def ensure_ready(self):
        if self.session_key and self.session_expire>int(time.time()*1000)+60000:
            self.ready=True; return
        self.handshake(); self.ready=True


# ---------------- TVBox spider ----------------
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        pass

# 真机已证能播的独家-1 置前，其后 4K 线、其余独家线、官方嗅探线、备用线。
LINE_SCORE = {"独家-1":100,"4K独家-4":95,"4K独家-2":90,"4K独家-5":88,"VIP4K":85,
              "独家-8":80,"独家-7":75,"独家-9":70,"独家-11":65,"独家-12":60,
              "MG":40,"QQ":40,"QY":40,"BL":40,"备用":0}
# 服务端未给该播放器配解析(404)，但换别名可解（2026-12-25 实测）。
PARSE_ALIAS = {'zy1080_01': 'vod_1080'}
HLS_SOURCES = {'zijianm3u8','newxfyun','vod_1080','zy1080_01','PAN1','qsvip','bfzym3u8'}
MP4_SOURCES = {'tocyyds','pylg'}
OFFICIAL_HOSTS = ('v.qq.com','iqiyi.com','youku.com','mgtv.com','bilibili.com',
                  'tv.sohu.com','le.com','wasu.cn','1905.com')
# 清单里写死的分片域名恒 403，清单自身域名正常（2026-12-25 实测）。
HOST_REWRITE = {'m3u8.meilinvps.com': 'm3u8-1.meilinvps.com'}
UA = 'Mozilla/5.0'
SCH_ITEM={1:('vodId','i'),2:('vodName','s'),3:('vodPic','s'),4:('vodRemarks','s'),5:('vodScore','d'),6:('vodYear','s'),7:('vodArea','s'),8:('vodClass','s'),9:('vodLevel','i'),10:('typeId','i'),11:('vodBlurb','s'),13:('vodActor','s')}
SCH_HOME_VIDEO={1:('vodId','i'),2:('vodName','s'),3:('vodPic','s'),4:('vodRemarks','s'),5:('vodScore','d'),6:('vodYear','s'),7:('vodArea','s'),10:('typeId','i'),11:('typeName','s')}
SCH_TAB={1:('tabId','i'),2:('tabName','s'),3:('tabType','s'),4:('mode','i'),
         5:('banners','rm',{2:('name','s'),3:('image','s'),6:('targetId','i'),7:('title','s')}),
         6:('blocks','rm',{1:('blockId','i'),3:('name','s'),4:('videos','rm',SCH_HOME_VIDEO)}),
         7:('typeId','i')}
SCH_HOME={1:('code','i'),2:('msg','s'),3:('data','rm',SCH_TAB),4:('revision','i'),5:('notModified','b')}
SCH_LIST={1:('code','i'),2:('msg','s'),3:('data','rm',SCH_HOME_VIDEO),4:('total','i'),5:('hasMore','b'),6:('redirect','b')}
SCH_SEARCH={1:('code','i'),2:('msg','s'),3:('data','rm',SCH_ITEM),4:('total','i'),5:('hasNext','b')}
SCH_EP={1:('episode','i'),2:('title','s'),3:('path','s')}
SCH_SRC={1:('source','s'),2:('sourceCn','s'),3:('episodes','rm',SCH_EP),4:('episodeCount','i'),5:('parseEnabled','b')}
SCH_DETAIL={1:('code','i'),2:('msg','s'),3:('data','m',{
    1:('vodId','i'),2:('vodName','s'),3:('vodPic','s'),4:('vodRemarks','s'),5:('vodLevel','i'),
    6:('vodScore','d'),7:('vodHits','i'),8:('vodYear','s'),9:('vodArea','s'),10:('vodLang','s'),
    11:('vodClass','s'),12:('vodDirector','s'),13:('vodActor','s'),14:('vodContent','s'),
    15:('vodPlayFrom','s'),16:('vodPlayUrl','s'),17:('typeId','i'),18:('typeName','s'),
    19:('playSources','rm',SCH_SRC)}),4:('notModified','b')}
SCH_PARSE={1:('code','i'),2:('msg','s'),3:('data','m',{1:('url','s'),3:('parsedBy','s'),4:('fromCache','b'),15:('headers','map')})}

def _pic(u):
    u=(u or '').strip()
    if not u: return ''
    if u.lower().startswith('http://'): u='https://'+u[7:]
    return u

def _vod(it):
    return {
        'vod_id': str(it.get('vodId') or ''),
        'vod_name': it.get('vodName') or '',
        'vod_pic': _pic(it.get('vodPic')),
        'vod_remarks': it.get('vodRemarks') or (('%.1f' % it['vodScore']) if it.get('vodScore') else ''),
        'vod_year': it.get('vodYear') or '',
        'vod_area': it.get('vodArea') or '',
        'type_name': it.get('typeName') or '',
    }

_PROXY_BASE = ''

def _capture_proxy_base(spider):
    """getProxyUrl() 给真实端口(无 /proxy 后缀)，带 &siteKey= 直达本站，
    多 py 源切换时代理请求不落到别的源上。"""
    global _PROXY_BASE
    try:
        getter = getattr(spider, 'getProxyUrl', None)
        base = str(getter() or '').strip() if getter else ''
        if base.startswith('http'):
            if 'do=py' not in base:
                base += ('&' if '?' in base else '?') + 'do=py'
            key = str(getattr(spider, 'siteKey', '') or '').strip()
            if key and 'siteKey=' not in base:
                base += '&siteKey=' + urllib.parse.quote(key, safe='')
            _PROXY_BASE = base
    except Exception:
        pass
    return _PROXY_BASE

def _proxy_url(kind, upstream):
    if not _PROXY_BASE:
        return ''
    return '%s&type=%s&url=%s&file=%s' % (
        _PROXY_BASE, kind, urllib.parse.quote(upstream, safe=''),
        'playlist.m3u8' if kind == 'hls' else 'seg.ts')

def _rewrite_host(url):
    try:
        p = urllib.parse.urlparse(url)
        host = HOST_REWRITE.get((p.hostname or '').lower())
        if host:
            netloc = host + ((':%s' % p.port) if p.port else '')
            return urllib.parse.urlunparse(p._replace(netloc=netloc))
    except Exception:
        pass
    return url

def _fetch_bytes(url, timeout=15, limit=48 << 20):
    # 部分分片路径含未编码中文，urllib 直接发会 UnicodeEncodeError
    p = urllib.parse.urlparse(url)
    url = urllib.parse.urlunparse(p._replace(
        path=urllib.parse.quote(p.path, safe='/%'),
        query=urllib.parse.quote(p.query, safe='=&%+/:;@!$*,~')))
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)

def _strip_ts_prefix(body):
    """PNG/JPEG 头伪装的 TS 分片：剥到 TS 同步字节对齐处。"""
    if not body or body[0] == 0x47:
        return body
    for i in range(min(4096, len(body) - 376)):
        if body[i] == 0x47 and body[i + 188] == 0x47 and body[i + 376] == 0x47:
            return body[i:]
    return body

def _is_hls(source, url):
    if source in HLS_SOURCES:
        return True
    if source in MP4_SOURCES:
        return False
    u = url.lower()
    return '.m3u8' in u or '/m3u8/' in u or 'm.php' in u

class Spider(_BaseSpider):
    _client = None
    _tabs = None
    _playlist_cache = {}

    def getName(self):
        return '椰子4K'

    def init(self, extend=''):
        self.extend = extend
        _capture_proxy_base(self)
        return {}

    def destroy(self):
        return {}

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return any(k in u for k in ('.m3u8', '.mp4', '.flv', '.mkv', '.ts'))

    def manualVideoCheck(self):
        return False

    def _c(self):
        if Spider._client is None:
            Spider._client = Client(self)
        elif Spider._client.spider is None:
            Spider._client.spider = self
        c = Spider._client
        c.ensure_ready()
        return c

    def _home_tabs(self):
        if Spider._tabs is None:
            r = self._c().api('/api.v1.HomeService/GetHomeTabs', Pb(), SCH_HOME)
            Spider._tabs = r.get('data') or []
        return Spider._tabs

    def homeContent(self, filter=False):
        classes = []
        try:
            for t in self._home_tabs():
                name = t.get('tabName') or ''
                if name in ('首页', 'Netflix') or not t.get('typeId'):
                    continue
                classes.append({'type_id': '%s_%s' % (t.get('tabId'), t.get('typeId')), 'type_name': name})
        except Exception:
            pass
        return {'class': classes, 'list': self.homeVideoContent().get('list', [])}

    def homeVideoContent(self):
        videos = []
        try:
            tabs = self._home_tabs()
            seen = set()
            for t in tabs:
                for b in t.get('blocks') or []:
                    for v in b.get('videos') or []:
                        vid = v.get('vodId')
                        if vid and vid not in seen:
                            seen.add(vid); videos.append(_vod(v))
                if videos:
                    break
        except Exception:
            pass
        return {'list': videos[:60]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = int(pg or 1)
        try:
            tab, _, typeid = str(tid).partition('_')
            pb = Pb().v(1, int(tab or 0)).v(2, page).v(3, 30)
            if typeid:
                pb.v(9, int(typeid))
            r = self._c().api('/api.v1.HomeService/GetCategoryVideos', pb, SCH_LIST)
            lst = [_vod(x) for x in r.get('data') or []]
            total = r.get('total') or len(lst)
            return {'page': page, 'pagecount': max(page, (total + 29) // 30), 'limit': 30, 'total': total, 'list': lst}
        except Exception:
            return {'page': page, 'pagecount': page, 'limit': 30, 'total': 0, 'list': []}

    def detailContent(self, ids):
        out = []
        for vid in ids or []:
            try:
                r = self._c().api('/api.v1.VideoService/GetVideoDetail', Pb().v(1, int(vid)), SCH_DETAIL)
                d = r.get('data') or {}
                sources = d.get('playSources') or []
                def score(s):
                    name = s.get('sourceCn') or ''
                    if name in LINE_SCORE:
                        return LINE_SCORE[name]
                    if '4K' in name.upper():
                        return 85
                    return 60
                sources = sorted(sources, key=score, reverse=True)
                froms, urls, seen_from = [], [], set()
                for s in sources:
                    eps = s.get('episodes') or []
                    if not eps:
                        continue
                    # 服务端未配解析且无别名的线恒 404，不上架假线
                    if not s.get('parseEnabled') and (s.get('source') or '') not in PARSE_ALIAS \
                            and not str(eps[0].get('path') or '').startswith('http'):
                        continue
                    # 备用(bfzym3u8) 2026-12-25 实测：解析出清单但分片源站
                    # 全域名 404，整线已死，不上架；源站恢复后再放回。
                    if (s.get('source') or '') == 'bfzym3u8':
                        continue
                    name = s.get('sourceCn') or s.get('source') or '线路'
                    if name in seen_from:
                        continue
                    seen_from.add(name)
                    froms.append(s.get('sourceCn') or s.get('source') or '线路')
                    parts = []
                    for e in eps:
                        token = base64.urlsafe_b64encode(('%s|%s|%s|%s' % (
                            s.get('source') or '', e.get('path') or '', vid, e.get('episode') or 1)).encode()).decode()
                        title = (e.get('title') or ('第%s集' % e.get('episode'))).replace('$', '').replace('#', '')
                        parts.append('%s$yezi://%s' % (title, token))
                    urls.append('#'.join(parts))
                out.append({
                    'vod_id': str(d.get('vodId') or vid),
                    'vod_name': d.get('vodName') or '',
                    'vod_pic': _pic(d.get('vodPic')),
                    'vod_remarks': d.get('vodRemarks') or '',
                    'vod_year': d.get('vodYear') or '',
                    'vod_area': d.get('vodArea') or '',
                    'vod_lang': d.get('vodLang') or '',
                    'vod_actor': d.get('vodActor') or '',
                    'vod_director': d.get('vodDirector') or '',
                    'vod_content': d.get('vodContent') or '',
                    'type_name': d.get('typeName') or '',
                    'vod_play_from': '$$$'.join(froms),
                    'vod_play_url': '$$$'.join(urls),
                })
            except Exception:
                continue
        return {'list': out}

    def searchContent(self, key, quick=False, pg='1'):
        page = int(pg or 1)
        try:
            r = self._c().api('/api.v1.SearchService/SearchVod',
                              Pb().s(1, key).v(2, page).v(3, 30), SCH_SEARCH)
            lst = [_vod(x) for x in r.get('data') or []]
            return {'page': page, 'pagecount': page + (1 if r.get('hasNext') else 0),
                    'limit': 30, 'total': r.get('total') or len(lst), 'list': lst}
        except Exception:
            return {'page': page, 'pagecount': page, 'limit': 30, 'total': 0, 'list': []}

    def _play_result(self, source, url, header=None):
        """HLS 走本地代理改写清单（换死域名/剥伪装头/统一格式），直链作
        第二清晰度兜底；MP4 直链带 format 提示。"""
        header = dict(header or {'User-Agent': UA})
        if _is_hls(source, url):
            direct = url if '.m3u8' in url.lower() else url + '#.m3u8'
            _capture_proxy_base(self)
            proxy = _proxy_url('hls', url)
            if proxy:
                return {'parse': 0, 'playUrl': '',
                        'url': json.dumps(['代理线', proxy, '直链', direct], ensure_ascii=False),
                        'header': header, 'format': 'application/x-mpegURL'}
            return {'parse': 0, 'playUrl': '', 'url': direct,
                    'header': header, 'format': 'application/x-mpegURL'}
        path = urllib.parse.urlparse(url).path.lower()
        if path.endswith(('.image', '.jpg', '.jpeg', '.png', '.webp')):
            url = url + '#.mp4'
        return {'parse': 0, 'playUrl': '', 'url': url,
                'header': header, 'format': 'video/mp4'}

    def playerContent(self, flag, id, vipFlags=None):
        _capture_proxy_base(self)
        try:
            token = id[7:] if str(id).startswith('yezi://') else str(id)
            raw = base64.urlsafe_b64decode(token + '=' * (-len(token) % 4)).decode()
            source, path, vid, episode = raw.split('|', 3)
        except Exception:
            # 不是本站令牌（直链推送等）：原样交壳子
            if str(id).startswith('http'):
                return self._play_result('', str(id))
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {'User-Agent': UA}}
        # http 路径也必须先过解析：备用直链恒 404、QQ/QY 官方页嗅探失败，
        # ParsePlayUrl 实测都出可播 m3u8；MG/BL 解析失败再回落嗅探。
        parse_source = PARSE_ALIAS.get(source, source)
        last = None
        for attempt in range(2):
            try:
                extra = '%s\n%s\n%s\n%s' % (parse_source, path, vid, episode)
                pb = Pb().s(1, parse_source).s(2, path).v(3, int(vid)).v(4, int(episode))
                r = self._c().api('/api.v1.ParseService/ParsePlayUrl', pb, SCH_PARSE,
                                  signed=True, extra=extra)
                data = r.get('data') or {}
                url = data.get('url') or ''
                if url.startswith('http'):
                    header = {'User-Agent': UA}
                    if isinstance(data.get('headers'), dict):
                        for k, v in data['headers'].items():
                            if k and v and k.lower() != 'tvbox-format':
                                header[k] = v
                    return self._play_result(source, url, header)
                last = IOError('parse empty url')
            except Exception as e:
                last = e
                if '解析失败' in str(e) or '未配置解析' in str(e):
                    break  # 服务端明确解不了，重试无意义
                if attempt == 0:
                    # 会话可能已失效：清掉重握手再试一次
                    c = Spider._client
                    if c is not None:
                        c.session_key = None; c.session_expire = 0; c.ready = False
        if path.startswith('http'):
            host = (urllib.parse.urlparse(path).hostname or '').lower()
            if any(host == h or host.endswith('.' + h) for h in OFFICIAL_HOSTS):
                return {'parse': 1, 'playUrl': '', 'url': path,
                        'header': {'User-Agent': UA}}
            return self._play_result(source, path)
        return {'parse': 0, 'playUrl': '', 'url': '', 'header': {'User-Agent': UA}}

    # ---------- 本地代理：HLS 清单改写 + 分片剥伪装头 ----------
    def localProxy(self, param=None):
        try:
            param = param or {}
            kind = str(param.get('type') or '')
            url = str(param.get('url') or '')
            p = urllib.parse.urlparse(url)
            host = (p.hostname or '').lower()
            if p.scheme not in ('http', 'https') or not host or host in ('localhost',) \
                    or host.startswith(('127.', '10.', '192.168.')) \
                    or re.match(r'172\.(1[6-9]|2\d|3[01])\.', host):
                return [404, 'text/plain', b'bad url', {}]
            if kind == 'hls':
                return self._proxy_playlist(url)
            if kind == 'seg':
                return self._proxy_segment(url)
            return [404, 'text/plain', b'not found', {}]
        except Exception:
            return [502, 'text/plain', b'proxy error', {}]

    proxy = localProxy

    def _proxy_playlist(self, url):
        now = time.time()
        hit = Spider._playlist_cache.get(url)
        if hit and now - hit[0] < 120:
            text = hit[1]
        else:
            body = _fetch_bytes(_rewrite_host(url), timeout=12, limit=8 << 20)
            text = body.decode('utf-8', 'replace')
            if '#EXTM3U' not in text:
                return [502, 'text/plain', b'not a playlist', {}]
            if len(Spider._playlist_cache) > 64:
                Spider._playlist_cache.clear()
            Spider._playlist_cache[url] = (now, text)
        _capture_proxy_base(self)
        out, prev_stream_inf = [], False
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith('#'):
                if 'URI="' in s:
                    def _sub(m):
                        uri = urllib.parse.urljoin(url, m.group(1))
                        kind = 'hls' if ('EXT-X-MEDIA' in s or 'I-FRAME' in s) else 'seg'
                        return 'URI="%s"' % (_proxy_url(kind, _rewrite_host(uri)) or uri)
                    s = re.sub(r'URI="([^"]+)"', _sub, s)
                out.append(s)
                prev_stream_inf = s.startswith('#EXT-X-STREAM-INF')
            else:
                uri = _rewrite_host(urllib.parse.urljoin(url, s))
                kind = 'hls' if (prev_stream_inf or '.m3u8' in uri.lower()) else 'seg'
                out.append(_proxy_url(kind, uri) or uri)
                prev_stream_inf = False
        return [200, 'application/vnd.apple.mpegurl',
                ('\n'.join(out) + '\n').encode(),
                {'Cache-Control': 'no-cache'}]

    def _proxy_segment(self, url):
        body = _fetch_bytes(_rewrite_host(url), timeout=20)
        if not body:
            return [502, 'text/plain', b'empty segment', {}]
        if '.key' in urllib.parse.urlparse(url).path.lower() or len(body) <= 64:
            return [200, 'application/octet-stream', body, {}]
        head = body[:200].lstrip()
        if head.startswith(b'{') or head.startswith(b'<'):
            return [502, 'text/plain', b'upstream error body', {}]
        return [200, 'video/MP2T', _strip_ts_prefix(body),
                {'Cache-Control': 'max-age=3600'}]
