"""WordPress REST delivery. No OAuth, PHP plugin or remote scheduling required."""
from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlsplit

import httpx

from . import PostProvider, ProviderError

BAD_ADDRESS = "Use the site's public HTTPS address without a login, port, query or fragment."
BAD_LOGIN = "WordPress refused the application password. Check the user and posting permissions."
UNCERTAIN = "WordPress may already have the article. Retry to look it up. No second article will be created."


def site_address(raw):
    try:
        url = urlsplit(raw.strip())
        host = (url.hostname or "").encode("idna").decode("ascii").lower()
        if (url.scheme == "https" and not (url.username is not None or url.password or url.query or url.fragment)
                and url.port in (None, 443) and "." in host and re.fullmatch(r"[a-z0-9.-]{1,253}", host)
                and re.fullmatch(r"(/[A-Za-z0-9_-]+)*/?", url.path)
                and not re.search(r"[\s\\\x00-\x1f]", raw.strip())):
            return "https://" + host + url.path.rstrip("/")
    except (AttributeError, UnicodeError, ValueError):
        pass
    raise ProviderError(BAD_ADDRESS, False)


def _resolve(host):
    try:
        addresses = [ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    except (ValueError, OSError) as exc:
        raise ProviderError("Could not look up this WordPress address.") from exc
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified for ip in addresses):
        raise ProviderError(BAD_ADDRESS, False)
    # Use the verified address directly. Preserve TLS hostname verification and the original virtual host.
    return str(next((ip for ip in addresses if ip.version == 4), addresses[0]))


class Site:
    def __init__(self, secrets, transport=None):
        self.url = site_address(secrets.get("site_url", ""))
        self.user = secrets.get("username", "").strip()
        password = secrets.get("app_password", "").strip()
        if not self.user or ":" in self.user or not password:
            raise ProviderError("Enter a WordPress username and application password.", False)
        self.host = urlsplit(self.url).hostname
        self.ip = _resolve(self.host)
        self.transport = transport
        self.auth = httpx.BasicAuth(self.user, password)

    def request(self, path, method="GET", **kw):
        url = httpx.URL(self.url + "/wp-json/" + ("wp/v2/" + path if path else "")).copy_with(host=self.ip)
        headers = {"Host": self.host, "Accept": "application/json", "Accept-Encoding": "identity", **kw.pop("headers", {})}
        try:
            with httpx.Client(transport=self.transport, follow_redirects=False, trust_env=False, timeout=25) as client:
                with client.stream(method, url, headers=headers, auth=self.auth if path else None,
                                   extensions={"sni_hostname": self.host}, **kw) as response:
                    code = response.status_code
                    if code in (401, 403):
                        raise ProviderError(BAD_LOGIN, False)
                    if code == 404:
                        raise ProviderError("This address is missing the WordPress REST API at /wp-json/.", False)
                    if 300 <= code < 400:
                        raise ProviderError("Use the final WordPress site address. Redirects are disabled.", False)
                    if not 200 <= code < 300:
                        raise ProviderError(f"WordPress returned {code}. Check the site and category.", code >= 500 or code == 429)
                    import json
                    buf = bytearray()
                    for block in response.iter_bytes(chunk_size=65536):
                        if len(buf) + len(block) > 2_000_000:
                            raise ProviderError("WordPress returned too much data.", False)
                        buf.extend(block)
                    return json.loads(buf)
        except (OSError, httpx.HTTPError, ValueError) as exc:
            raise ProviderError("Could not confirm the WordPress response. Check the site and try again.") from exc

    def receipt(self, row, slug):
        if (not isinstance(row, dict) or row.get("slug") != slug or row.get("status") not in ("draft", "publish")
                or type(row.get("id")) is not int or row["id"] <= 0):
            raise ProviderError("Check the post with this slug in WordPress. Its status or identity changed.", False)
        link = str(row.get("link", ""))
        try:
            parsed = urlsplit(link)
            safe = (parsed.scheme == "https" and parsed.netloc.lower() == self.host
                    and not re.search(r"[\s\\\x00-\x1f]", link))
        except ValueError:
            safe = False
        if not safe:
            raise ProviderError("WordPress returned an unexpected link. Check the post directly on the site.", False)
        return {"external_id": str(row["id"]), "url": link, "website": row["status"]}


def render(text):
    """No raw HTML, scripts, shortcodes or unresolved player tokens are passed through."""
    if re.search(r"{{(?:video|t:|date)|\]\(\s*(?!https?://)[a-z]+:", text, re.I):
        raise ProviderError("Resolve the article placeholders and use HTTPS links before scheduling.", False)
    body = html.escape(text, quote=False)
    body = re.sub(r"\[([^\[\]\n]+)\]\((https://[^\s()<>\"']+)\)", r'<a href="\2">\1</a>', body)
    body = body.replace("[", "&#91;").replace("]", "&#93;")
    body = re.sub(r"^#{1,3} (.+)$", r"<h2>\1</h2>", body, flags=re.M)
    return re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", body)


class WordPressPosts(PostProvider):
    key, label = "wordpress", "Website (WordPress)"
    carries = frozenset({"text", "image"})
    fields = ("site_url", "username", "app_password")

    def __init__(self, transport=None):
        self.transport = transport

    def check(self, ch, secrets):
        site = Site(secrets, self.transport)
        root = site.request("")
        user = site.request("users/me", params={"_fields": "id,name"})
        if not isinstance(root, dict) or not isinstance(user, dict) or type(user.get("id")) is not int:
            raise ProviderError("Unable to verify the WordPress account.", False)
        return {"external_id": f"{site.url}#{user['id']}",
                "external_name": f"{site.url} · {str(root.get('name', 'Website'))[:70]} as {str(user.get('name', 'user'))[:50]}"}

    def send(self, ch, secrets, item):
        opts = item.website
        if not opts or not opts.get("slug") or item.media_kind == "video":
            raise ProviderError("Only a reviewed article can go to the website.", False)
        site = Site(secrets, self.transport)
        if not str(ch.external_id).startswith(site.url + "#"):
            raise ProviderError("Recheck this WordPress login.", False)
        slug = opts["slug"]
        fields = "id,slug,status,link"
        wanted = "publish" if opts.get("publish") else "draft"
        body = {"title": html.escape(item.title, quote=False), "content": render(item.text),
                "status": wanted, "slug": slug, "excerpt": html.escape(opts.get("excerpt", ""), quote=False)}
        if opts.get("category"):
            body["categories"] = [opts["category"]]
        matches = site.request("posts", params={"slug": slug, "status": "any", "context": "edit", "_fields": fields})
        if not isinstance(matches, list) or len(matches) > 1:
            raise ProviderError("Could not identify a single matching post. Check WordPress.", False)
        saved = opts.get("external_id")
        if matches:
            existing = site.receipt(matches[0], slug)
            if not opts.get("started") or (saved and existing["external_id"] != saved):
                raise ProviderError("That address already belongs to another post. Check WordPress.", False)
            if existing["website"] == wanted:
                return existing
            if wanted != "publish":
                raise ProviderError("This article is already public. Check the existing post in WordPress.", False)
        elif opts.get("started"):
            raise ProviderError(UNCERTAIN, False)
        if opts.get("featured"):
            path = item.thumbnail_path or item.media_path
            mime = item.thumbnail_mime if item.thumbnail_path else item.media_mime
            ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime)
            if not ext or not path or not path.is_file() or path.stat().st_size > 10_000_000:
                raise ProviderError("Choose an available, approved JPG, PNG or WebP under 10 MB.", False)
            image_id = opts.get("image_id")
            if not image_id:
                uploaded = site.request("media", "POST", headers={"Content-Type": mime,
                                         "Content-Disposition": f'attachment; filename="{slug}.{ext}"'},
                                        params={"_fields": "id"}, content=path.read_bytes())
                if not isinstance(uploaded, dict) or type(uploaded.get("id")) is not int:
                    raise ProviderError("Check the featured image in WordPress.", False)
                image_id = uploaded["id"]
                opts["save"](image_id=image_id)
            body["featured_media"] = image_id
        elif matches:
            body["featured_media"] = 0
        endpoint = "posts/" + existing["external_id"] if matches else "posts"
        opts["save"](started=True)
        try:
            posted = site.request(endpoint, "POST", json=body, params={"_fields": fields})
        except ProviderError as exc:
            if not matches and not exc.retryable and str(exc) == BAD_LOGIN:
                opts["save"](started=False)
            raise
        result = site.receipt(posted, slug)
        if result["website"] != wanted or (matches and result["external_id"] != existing["external_id"]):
            raise ProviderError("Check the article status in WordPress before continuing.", False)
        return result
