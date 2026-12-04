"""Read public author listings without downloading full article text."""
from datetime import datetime, timedelta, timezone
from hashlib import sha1
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse
from concurrent.futures import ThreadPoolExecutor
from vaticanist_authors import article_bylines

AUTHOR_SOURCES = [
    ("Francesco Capozza", "Il Tempo", "https://www.iltempo.it/autore/francesco-capozza/"),
    ("Nico Spuntoni", "Il Giornale", "https://www.ilgiornale.it/autore/nico-spuntoni/"),
    ("Christopher Lamb", "CNN", "https://www.cnn.com/profiles/christopher-lamb"),
]


def cnn_url(value):
    parsed = urlparse(urljoin('https://www.cnn.com', value))
    if parsed.hostname not in {'www.cnn.com', 'edition.cnn.com', 'cnn.com'} or not re.fullmatch(r'/\d{4}/\d{2}/\d{2}/[^?#]+', parsed.path):
        return None
    return 'https://www.cnn.com'+parsed.path.rstrip('/')


class CNNMetadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta':
            key = a.get('property') or a.get('name')
            if key in {'og:title', 'og:description', 'article:published_time'}:
                self.values[key] = a.get('content', '')
        if tag == 'link' and a.get('rel') == 'canonical':
            self.values['canonical'] = a.get('href', '')


def parse_cnn_article(page, url, author, listing_url, topic_for, valid_title, retention_days=7, now=None):
    """The profile is a discovery source; each article must confirm its byline."""
    names = article_bylines(page, url)
    if author.casefold() not in {name.strip().casefold() for name in names}:
        return None
    parser = CNNMetadata()
    parser.feed(page)
    meta = parser.values
    link = cnn_url(meta.get('canonical') or url)
    if not link or urlparse(link).path != urlparse(url).path.rstrip('/'):
        return None
    title = ' '.join(meta.get('og:title', '').split())
    title = re.sub(r'\s*\|\s*CNN\s*$', '', title)
    if not valid_title(title):
        return None
    try:
        date = datetime.fromisoformat(meta.get('article:published_time', '').replace('Z', '+00:00'))
        now = now or datetime.now(timezone.utc)
        if date.tzinfo is None or not now-timedelta(days=retention_days) <= date <= now:
            return None
    except ValueError:
        return None
    context = title+' '+meta.get('og:description', '')
    if not re.search(r'\b(?:pope|vatican\w*|holy see|catholic\w*|church\w*|pontiff|prevost|safeguarding|rupnik)\b', context, re.I):
        return None
    return {'id':sha1((title.lower()+'cnn').encode()).hexdigest()[:16],
            'title':title, 'url':link, 'article_url':link, 'source':'CNN',
            'author':author, 'author_url':listing_url, 'author_verified':True,
            'published':date.isoformat(), 'publisher_published':date.isoformat(), 'country':'Stati Uniti', 'language':'English',
            'topic':topic_for(title), 'kind':'news', 'cluster_size':1, 'origin':'direct',
            'direct_author_checked_at':now.isoformat()}


def fetch_cnn_author(config, fetch, topic_for, valid_title, retention_days=7):
    author, _, listing_url = config
    page = fetch(listing_url).decode('utf-8', 'replace')
    headings = [' '.join(re.sub('<[^>]+>', ' ', h).split()).casefold() for h in re.findall(r'<h1[^>]*>(.*?)</h1>', page, re.S)]
    if not any(h == author.casefold() or h.startswith(author.casefold()+' -') for h in headings):
        raise ValueError('CNN author profile unavailable or changed')
    now = datetime.now(timezone.utc)
    links = []
    for value in re.findall(r'(?:https://(?:www\.|edition\.)?cnn\.com)?/\d{4}/\d{2}/\d{2}/[^\s"<>\\]+', page):
        link = cnn_url(value)
        if not link or link in links:
            continue
        try:
            day = datetime.strptime(urlparse(link).path[1:11], '%Y/%m/%d').date()
            if not (now-timedelta(days=retention_days)).date() <= day <= now.date():
                continue
        except ValueError:
            continue
        links.append(link)
    links.sort(reverse=True)
    try:
        previous = json.loads(Path(__file__).with_name('news.json').read_text(encoding='utf-8'))
        known = {cnn_url(x.get('article_url') or x.get('url','')):x for x in previous.get('items',[]) if x.get('author') == author and x.get('author_verified')}
    except (OSError, ValueError):
        known = {}

    def read(link):
        old = known.get(link)
        try:
            if old and now-datetime.fromisoformat(old.get('direct_author_checked_at','')) < timedelta(hours=4):
                return dict(old)
        except ValueError:
            pass
        try:
            return parse_cnn_article(fetch(link).decode('utf-8', 'replace'), link, author, listing_url, topic_for, valid_title, retention_days, now)
        except Exception as error:
            print(f'CNN author article unavailable: {error}', flush=True)
            return dict(old) if old else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [item for item in pool.map(read, links[:12]) if item]


class AuthorListing(HTMLParser):
    """Only dated result cards inside the named author's listing."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.card = None
        self.cards = []
        self.heading = None
        self.title_depth = None
        self.author_depth = None
        self.page_author = ""
        self.void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def handle_starttag(self, tag, attrs):
        if tag in self.void:
            return
        self.depth += 1
        a = dict(attrs)
        if tag == "h1":
            self.heading = self.depth
        if "b-results-list" in a.get("class", "").split() and self.card is None:
            self.card = {"depth": self.depth, "title": "", "url": "", "published": "", "author": "", "context": ""}
        if self.card is None:
            return
        if tag == "h2":
            self.title_depth = self.depth
        if tag == "a" and self.title_depth:
            self.card["url"] = a.get("href", "")
        if tag == "a" and "/autore/" in a.get("href", ""):
            self.author_depth = self.depth
        if tag == "time":
            self.card["published"] = a.get("datetime", "")

    def handle_endtag(self, tag):
        if tag in self.void:
            return
        if self.card and self.depth == self.card["depth"]:
            self.cards.append(self.card)
            self.card = None
        if self.depth == self.title_depth:
            self.title_depth = None
        if self.depth == self.author_depth:
            self.author_depth = None
        if self.depth == self.heading:
            self.heading = None
        self.depth = max(0, self.depth - 1)

    def handle_data(self, value):
        if self.heading:
            self.page_author += value
        if self.card:
            self.card["context"] += " " + value
            if self.title_depth:
                self.card["title"] += value
            if self.author_depth:
                self.card["author"] += value


def parse_author_page(page, config, topic_for, valid_title, retention_days=7, now=None):
    author, source, listing_url = config
    parser = AuthorListing()
    parser.feed(page)
    if " ".join(parser.page_author.split()).casefold() != author.casefold() or not parser.cards:
        raise ValueError("Author listing unavailable or layout changed")
    now = now or datetime.now(timezone.utc)
    host = urlparse(listing_url).hostname
    output, seen = [], set()
    relevant = re.compile(r"\b(?:pap[ae]|pope|pontific\w*|vatican\w*|santa sede|holy see|chiesa|cattolic\w*|curia|cardinal\w*|vescov\w*|monsignor\w*|conclave|prevost|bergoglio|ratzinger|leone xiv|rupnik|safeguarding)\b", re.I)
    for card in parser.cards:
        title = " ".join(card["title"].split())
        url = urljoin(listing_url, card["url"])
        if not card["url"] or urlparse(url).hostname != host or not valid_title(title):
            continue
        # Where individual bylines are present they must confirm the listing.
        if card["author"].strip() and " ".join(card["author"].split()).casefold() != author.casefold():
            continue
        try:
            published = datetime.fromisoformat(card["published"].replace("Z", "+00:00"))
            if published.tzinfo is None or not now - timedelta(days=retention_days) <= published <= now:
                continue
        except ValueError:
            continue
        if url in seen or not relevant.search(card["context"]):
            continue
        seen.add(url)
        output.append({"id": sha1((title.lower()+source.lower()).encode()).hexdigest()[:16],
                       "title": title, "url": url, "source": source, "author": author,
                       "author_url": listing_url, "country": "Italia", "language": "Italiano",
                       "published": published.isoformat(), "topic": topic_for(title),
                       "kind": "news", "cluster_size": 1, "origin": "direct"})
    return output


def fetch_author_source(config, fetch, topic_for, valid_title, retention_days=7):
    try:
        if urlparse(config[2]).hostname == 'www.cnn.com':
            items = fetch_cnn_author(config, fetch, topic_for, valid_title, retention_days)
            print(f'Author {config[0]}: {len(items)} confirmed English articles', flush=True)
            return items
        page = fetch(config[2]).decode("utf-8")
        items = parse_author_page(page, config, topic_for, valid_title, retention_days)
        print(f"Author {config[0]}: {len(items)} recent relevant articles", flush=True)
        return items
    except Exception as error:
        print(f"Author {config[0]} unavailable: {error}", flush=True)
        return []
