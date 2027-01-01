"""Opt-in supervised HTTPS source capture. Text is untrusted, never executable.

Exact host-configured URL allowlist; no redirects, proxies, credentials, query
strings or private-address connections. A fixed subprocess enforces a wall limit.
"""
import hashlib
from datetime import datetime, timezone
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
from urllib.parse import urlsplit

_MAX_BYTES=131072
_MAX_TEXT=12000
_HOST=re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",re.ASCII)

def validate_url(url):
    if not isinstance(url,str) or not 1<=len(url)<=2048 or not url.isascii() or any(ord(c)<33 or ord(c)>126 for c in url) or "\\" in url:
        raise ValueError("Invalid research URL")
    parts=urlsplit(url)
    if (parts.scheme!="https" or not parts.hostname or not _HOST.fullmatch(parts.hostname)
        or parts.netloc!=parts.hostname or parts.query or parts.fragment or "?" in url or "#" in url
        or parts.path.startswith("//")):
        raise ValueError("Use an exact public HTTPS hostname and path without query, port or credentials")
    try:
        ipaddress.ip_address(parts.hostname)
    except ValueError:
        pass
    else:
        raise ValueError("IP literals are not allowed")
    if not any(c.isalpha() for c in parts.hostname.rsplit(".",1)[-1]):
        raise ValueError("Numeric hostnames are not allowed")
    return parts.hostname,parts.path or "/"

def public_address(host):
    entries=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    addresses=[]
    for entry in entries:
        addr=ipaddress.ip_address(entry[4][0])
        if (not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback
            or addr.is_link_local or getattr(addr,"ipv4_mapped",None) is not None):
            raise PermissionError("Non-public address denied")
        # Only connect using IPv4 in this alpha. IPv6 transition/NAT64
        # addresses may be translated to a different network by local routing.
        if addr.version==4:addresses.append(str(addr))
    if not addresses:
        raise OSError("No supported public IPv4 address")
    return addresses[0]

class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,address):
        super().__init__(host,443,timeout=8,context=ssl.create_default_context())
        self._address=address
    def connect(self):
        # Connect only to the vetted numeric address. TLS verifies the URL hostname.
        self.sock=socket.create_connection((self._address,443),self.timeout)
        try:
            self.sock=self._context.wrap_socket(self.sock,server_hostname=self.host)
        except BaseException:
            self.sock.close()
            raise

class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocked=[]
        self.text=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","head","noscript","svg","template"):
            self.blocked.append(tag)
        elif not self.blocked and tag in ("p","div","li","br","h1","h2","h3","section","article"):
            self.text.append("\n")
    def handle_endtag(self,tag):
        if self.blocked and tag==self.blocked[-1]:
            self.blocked.pop()
        elif not self.blocked and tag in ("p","div","li","h1","h2","h3","section","article"):
            self.text.append("\n")
    def handle_data(self,data):
        if not self.blocked:self.text.append(data)

def capture_public_source(url):
    host,path=validate_url(url)
    address=public_address(host)
    conn=_PinnedHTTPS(host,address)
    try:
        conn.request("GET",path,headers={"Accept":"text/plain, text/markdown, text/html, application/json","Accept-Encoding":"identity","User-Agent":"AlumiCitadel-source-preview/0.1","Connection":"close"})
        response=conn.getresponse()
        if response.status!=200:
            raise ValueError("Only successful direct responses are accepted")
        if response.getheader("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Compressed response denied")
        mime=response.getheader("Content-Type","").split(";",1)[0].strip().lower()
        if mime not in ("text/plain","text/markdown","text/html","application/json"):
            raise ValueError("Unsupported source content type")
        raw=response.read(_MAX_BYTES+1)
    finally:
        conn.close()
    if len(raw)>_MAX_BYTES:
        raise ValueError("Source byte limit exceeded")
    text=raw.decode("utf-8")
    if mime=="text/html":
        parser=_TextOnly()
        parser.feed(text)
        parser.close()
        text=" ".join("".join(parser.text).split())
    if not text.strip():
        raise ValueError("Empty source")
    truncated=len(text)>_MAX_TEXT
    text=text[:_MAX_TEXT]
    return {"origin":url,"captured_utc":datetime.now(timezone.utc).isoformat(),"media_type":mime,
            "raw_sha256":hashlib.sha256(raw).hexdigest(),"text_sha256":hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "text":text,"truncated":truncated,"requires_human_review":True,
            "claims_verified":False,"source_authenticity_verified":False}

def validate_report(report,url):
    keys={"origin","captured_utc","media_type","raw_sha256","text_sha256","text","truncated",
          "requires_human_review","claims_verified","source_authenticity_verified"}
    if not isinstance(report,dict) or set(report)!=keys or report["origin"]!=url:
        raise ValueError("Invalid source report")
    if report["requires_human_review"] is not True or report["claims_verified"] is not False or report["source_authenticity_verified"] is not False:
        raise ValueError("Source review status invalid")
    if type(report["truncated"]) is not bool or report["media_type"] not in ("text/plain","text/markdown","text/html","application/json"):
        raise ValueError("Source metadata invalid")
    text=report["text"]
    if not isinstance(text,str) or not text.strip() or len(text)>_MAX_TEXT:
        raise ValueError("Source text invalid")
    for key in ("raw_sha256","text_sha256"):
        if not isinstance(report[key],str) or not re.fullmatch(r"[0-9a-f]{64}",report[key]):
            raise ValueError("Source fingerprint invalid")
    if hashlib.sha256(text.encode("utf-8")).hexdigest()!=report["text_sha256"]:
        raise ValueError("Source text integrity mismatch")
    if not isinstance(report["captured_utc"],str):
        raise ValueError("Invalid source timestamp")
    stamp=datetime.fromisoformat(report["captured_utc"])
    if stamp.utcoffset()!=timezone.utc.utcoffset(stamp):
        raise ValueError("Expected UTC source timestamp")
    return report

class SourceFetcher:
    def __init__(self,urls):
        urls=tuple(urls)
        if not 1<=len(urls)<=8 or len(set(urls))!=len(urls):
            raise ValueError("Configure 1..8 unique exact URLs")
        for url in urls:validate_url(url)
        self._urls=frozenset(urls)
    def capture(self,url):
        if url not in self._urls:
            raise PermissionError("Research URL not approved by host")
        # Fixed trusted module; no shell, no inherited proxy variables, bounded wall time.
        env={key:os.environ[key] for key in ("SYSTEMROOT","WINDIR","PATH","HOME","USERPROFILE","TEMP","TMP") if key in os.environ}
        try:
            result=subprocess.run([sys.executable,"-m","alumicitadel.research","--worker"],
                input=json.dumps({"url":url}).encode(),capture_output=True,timeout=20,check=True,shell=False,env=env)
        except (OSError,subprocess.SubprocessError) as exc:
            raise RuntimeError("Source capture failed or exceeded time limit") from exc
        if len(result.stdout)>100000:
            raise ValueError("Source report too large")
        report=json.loads(result.stdout)
        return json.dumps(validate_report(report,url),ensure_ascii=True)

if __name__=="__main__":
    if sys.argv[1:]!=["--worker"]:
        raise SystemExit("Use the supervised host skill")
    try:
        payload=json.loads(sys.stdin.buffer.read(4097))
        report=capture_public_source(payload["url"])
        print(json.dumps(report,ensure_ascii=True))
    except Exception:
        # No URL, raw source body or environment values in error logs.
        raise SystemExit("Source capture denied or failed")
