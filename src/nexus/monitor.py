"""Local RSS/Atom keyword monitoring for one isolated program database."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import re
import socket
import time
import http.client
import ssl
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from nexus.store import Store

MAX_FEED_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 20


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def resolve_public_https(url: str):
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError("only absolute HTTPS feed URLs without credentials are allowed")
    try:
        port = parsed.port or 443
    except ValueError as error:
        raise ValueError("invalid feed URL port") from error
    if port != 443:
        raise ValueError("only the standard HTTPS port is allowed")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ]
        except OSError as error:
            raise ValueError("feed host could not be resolved") from error
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("feed host must resolve only to public IP addresses")
    return parsed, list(dict.fromkeys(str(address) for address in addresses))


def request_feed_url(url: str):
    parsed, addresses = resolve_public_https(url)
    host = parsed.hostname
    port = parsed.port or 443
    target = parsed.path or "/"
    if parsed.query:
        target += "?" + parsed.query
    last_error = None
    for address in addresses:
        connection = None
        try:
            raw_socket = socket.create_connection((address, port), timeout=TIMEOUT_SECONDS)
            tls_socket = ssl.create_default_context().wrap_socket(
                raw_socket, server_hostname=host
            )
            connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT_SECONDS)
            connection.sock = tls_socket
            connection.request(
                "GET",
                target,
                headers={
                    "User-Agent": "NexusInvestigationSuite/0.1 (local public-feed monitor)",
                    "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                return response.status, response.getheader("Location"), b""
            content_length = response.getheader("Content-Length")
            if content_length and int(content_length) > MAX_FEED_BYTES:
                raise ValueError("feed exceeds the 2 MiB size limit")
            body = response.read(MAX_FEED_BYTES + 1)
            return response.status, None, body
        except (OSError, http.client.HTTPException) as error:
            last_error = error
        finally:
            if connection:
                connection.close()
    raise ValueError("could not connect to the public feed host") from last_error


def fetch_feed(url: str) -> bytes:
    current = url
    for _ in range(6):
        status, redirect_to, body = request_feed_url(current)
        if status in {301, 302, 303, 307, 308}:
            if not redirect_to:
                raise ValueError("feed redirect did not include a location")
            current = urljoin(current, redirect_to)
            continue
        if status < 200 or status >= 300:
            raise ValueError(f"feed returned HTTP {status}")
        if len(body) > MAX_FEED_BYTES:
            raise ValueError("feed exceeds the 2 MiB size limit")
        if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
            raise ValueError("feed declarations are not accepted")
        return body
    raise ValueError("feed exceeded the redirect limit")

def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].casefold()


def child_link(element: ET.Element) -> str:
    links = [child for child in element if local_name(child.tag) == "link"]
    links.sort(key=lambda child: 0 if child.attrib.get("rel", "alternate").casefold() in {"", "alternate"} else 1)
    for child in links:
        if child.attrib.get("href"):
            return child.attrib["href"].strip()
        if child.text and child.text.strip():
            return child.text.strip()
    return ""


def child_text(element: ET.Element, *names: str) -> str:
    wanted = set(names)
    for child in element:
        if local_name(child.tag) in wanted:
            text = " ".join(part.strip() for part in child.itertext() if part.strip())
            if text:
                return text
            if local_name(child.tag) == "link" and child.attrib.get("href"):
                return child.attrib["href"].strip()
    return ""


def parse_feed(body: bytes) -> list[dict[str, str]]:
    root = ET.fromstring(body)
    entries = [item for item in root.iter() if local_name(item.tag) in {"item","entry"}]
    result = []
    for entry in entries:
        title = child_text(entry, "title")
        link = child_link(entry)
        guid = child_text(entry, "guid", "id")
        published = child_text(entry, "pubdate", "published", "updated", "date")
        summary = child_text(entry, "description", "summary", "content", "encoded")
        summary = html.unescape(re.sub(r"<[^>]*>"," ",summary))
        summary = re.sub(r"\s+"," ",summary).strip()
        parsed_link = urlparse(link)
        if title and parsed_link.scheme in {"http", "https"} and parsed_link.netloc:
            result.append({
                "title":title[:500],"url":link,"guid":guid,
                "published_text":published[:200],"summary":summary[:3000],
            })
    return result


def matching_terms(text: str, keywords: list[str]) -> list[str]:
    found = []
    for term in keywords:
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)",re.IGNORECASE)
        if pattern.search(text):
            found.append(term)
    return found


class FeedMonitor:
    def __init__(self, store: Store) -> None:
        self.store = store

    def run_once(self) -> dict:
        result = {"program":self.store.program,"checked_at":utc_now(),"feeds":[]}
        for feed in self.store.list_feeds():
            started_at = utc_now()
            item_count = 0
            new_hits = 0
            try:
                entries = parse_feed(fetch_feed(feed["url"]))
                item_count = len(entries)
                for entry in entries:
                    terms = matching_terms(entry["title"]+" "+entry["summary"],feed["keywords"])
                    if not terms:
                        continue
                    canonical = json.dumps(entry,sort_keys=True,ensure_ascii=False)
                    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                    # Include the payload digest so a changed feed item is preserved as a new version.
                    entry_key = digest
                    hit_id = self.store.save_monitor_hit(
                        feed["id"],entry_key,entry["title"],entry["url"],
                        entry["published_text"],entry["summary"],terms,digest,
                    )
                    if hit_id:
                        new_hits += 1
                self.store.record_monitor_run(
                    feed["id"],"success",item_count,new_hits,"",started_at
                )
                result["feeds"].append({
                    "name":feed["name"],"status":"success",
                    "items_seen":item_count,"new_hits":new_hits,
                })
            except (OSError,ValueError,ET.ParseError,http.client.HTTPException) as error:
                error_type = type(error).__name__
                self.store.record_monitor_run(
                    feed["id"],"error",item_count,new_hits,error_type,started_at
                )
                result["feeds"].append({
                    "name":feed["name"],"status":"error","error_type":error_type,
                })
        return result

    def run_forever(self, interval_hours: float):
        if not 1 <= interval_hours <= 168:
            raise ValueError("interval_hours must be between 1 and 168")
        while True:
            yield self.run_once()
            time.sleep(interval_hours*3600)
