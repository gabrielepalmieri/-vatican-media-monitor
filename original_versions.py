"""Recover publisher-linked language editions without guessing authorship."""
import hashlib
import ipaddress
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse
from vaticanist_authors import article_bylines, fetch_article, match_bylines, set_matches

ROOT = Path(__file__).resolve().parent
CACHE = ROOT/'original_versions.json'
LANGUAGES = {'en':'English','it':'Italiano','es':'Español','fr':'Français','de':'Deutsch','pt':'Português','pl':'Polski','ja':'日本語','ar':'العربية','nl':'Nederlands'}


def language_name(value):
    return LANGUAGES.get(str(value or '').lower().replace('_','-').split('-')[0], '')


def article_url(value, base):
    try:
        p = urlparse(urljoin(base, value))
        host = (p.hostname or '').lower()
        if p.scheme not in {'https','http'} or not host or p.username or p.password or p.port not in {None,80,443} or p.path in {'','/'}:
            return None
        if host == 'localhost' or host.endswith(('.local','.internal')):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        return urlunparse((p.scheme,p.netloc,p.path,'',p.query,''))
    except (ValueError,TypeError):
        return None


def key(url):
    p=urlparse(url)
    host=(p.hostname or '').removeprefix('www.').removeprefix('edition.')
    return host,p.path.rstrip('/')


class Versions(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta={};self.canonical='';self.original='';self.alternates=[];self.blocks=[];self.script=None

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='html': self.meta['language']=a.get('lang','')
        if tag=='meta': self.meta[(a.get('property') or a.get('name') or '').lower()]=a.get('content','')
        if tag=='link':
            rel=a.get('rel','').lower().split()
            if 'canonical' in rel:self.canonical=a.get('href','')
            if 'original' in rel:self.original=a.get('href','')
            if 'alternate' in rel and a.get('hreflang'):
                self.alternates.append((a.get('href',''),a['hreflang']))
        if tag=='script' and a.get('type','').lower()=='application/ld+json':self.script=''

    def handle_data(self,value):
        if self.script is not None:self.script+=value

    def handle_endtag(self,tag):
        if tag=='script' and self.script is not None:
            try:self.blocks.append(json.loads(self.script))
            except (ValueError,TypeError):pass
            self.script=None


def page_versions(page,url):
    p=Versions();p.feed(page)
    articles=[]
    def walk(node):
        if isinstance(node,list):
            for x in node:walk(x)
        elif isinstance(node,dict):
            types=node.get('@type',[])
            if isinstance(types,str):types=[types]
            if any(str(t).split('/')[-1] in {'Article','NewsArticle','ReportageNewsArticle','AnalysisNewsArticle','BlogPosting'} for t in types):articles.append(node)
            for name,value in node.items():
                if name not in {'author','publisher'}:walk(value)
    for block in p.blocks:walk(block)
    accepted={key(url)}
    if p.canonical:accepted.add(key(urljoin(url,p.canonical)))
    primary={}
    for item in articles:
        location=item.get('url') or item.get('mainEntityOfPage')
        if isinstance(location,dict):location=location.get('@id') or location.get('url')
        if isinstance(location,str) and key(urljoin(url,location)) in accepted or not location and len(articles)==1:
            primary=item;break
    original=p.original or p.meta.get('original-source') or primary.get('translationOfWork')
    if isinstance(original,dict):original=original.get('url') or original.get('@id')
    canonical=article_url(p.canonical,url) if p.canonical else None
    original=article_url(original,url) if original else None
    # A different canonical identifies the publisher's preferred source, not a guessed language.
    if not original and canonical and key(canonical)!=key(url):original=canonical
    if original and key(original)==key(url):original=None
    candidates=[]
    for link in ([original] if original else [])+[u for u,_ in p.alternates]:
        value=article_url(link,url)
        if value and key(value)!=key(url) and value not in candidates:candidates.append(value)
    lang=language_name(p.meta.get('language') or p.meta.get('og:locale') or primary.get('inLanguage'))
    title=p.meta.get('og:title') or primary.get('headline') or ''
    stamp=p.meta.get('article:published_time') or primary.get('datePublished')
    publisher=primary.get('publisher',{})
    if isinstance(publisher,list):publisher=publisher[0] if publisher else {}
    source=p.meta.get('og:site_name') or (publisher.get('name') if isinstance(publisher,dict) else '')
    return {'original':original,'candidates':candidates[:4],'language':lang,'title':re.sub(r'\s*\|\s*'+re.escape(source)+r'\s*$','', ' '.join(str(title).split()), flags=re.I) if source else ' '.join(str(title).split()),'published':stamp,'source':source,'canonical':canonical or url}


def recover_original_versions(items,topic_for,valid_title,retention_days=7,limit=12,now=None):
    now=now or datetime.now(timezone.utc)
    cutoff=now-timedelta(days=retention_days)
    try:cache=json.loads(CACHE.read_text(encoding='utf-8'))
    except (OSError,ValueError):cache={'checked':{},'items':[]}
    checked=cache.get('checked',{})
    retained=[]
    for item in cache.get('items',[]):
        try:
            if datetime.fromisoformat(item['published'])>=cutoff:
                set_matches(item,[item.get('author','')]);retained.append(item)
        except (ValueError,KeyError):pass
    known={key(x.get('article_url') or x['url']) for x in items+retained if x.get('vaticanist_ids')}
    parents=[];seen=set()
    for item in sorted(items,key=lambda x:x.get('published',''),reverse=True):
        if item.get('kind')!='news' or not item.get('vaticanist_ids'):continue
        url=item.get('article_url') or item['url']
        if urlparse(url).hostname=='news.google.com' or key(url) in seen:continue
        seen.add(key(url))
        try:
            if now-datetime.fromisoformat(checked.get(url,''))<timedelta(hours=12):continue
        except ValueError:pass
        parents.append((item,url))
        if len(parents)>=limit:break

    def inspect(pair):
        parent,url=pair
        found=[]
        try:
            page,resolved=fetch_article(url)
            context=page_versions(page,resolved)
            checked[url]=now.isoformat()
            if context['language']:parent['language']=context['language']
            if context['original']:parent['source_original_url']=context['original']
            for candidate in context['candidates'][:3]:
                if key(candidate) in known:continue
                try:
                    page,target=fetch_article(candidate)
                    names=article_bylines(page,target)
                    people=match_bylines(names)
                    if not ({p['id'] for p in people}&set(parent['vaticanist_ids'])):continue
                    metadata=page_versions(page,target)
                    date=datetime.fromisoformat((metadata['published'] or '').replace('Z','+00:00'))
                    link=article_url(metadata['canonical'],target)
                    if not link or not date.tzinfo or not cutoff<=date<=now or not valid_title(metadata['title']):continue
                    item={'id':hashlib.sha1((metadata['title'].lower()+(metadata['source'] or urlparse(link).hostname).lower()).encode()).hexdigest()[:16],
                          'title':metadata['title'],'url':link,'article_url':link,'source':metadata['source'] or urlparse(link).hostname.removeprefix('www.'),
                          'author':', '.join(names),'author_verified':True,'published':date.astimezone(timezone.utc).isoformat(),'language':metadata['language'] or 'Non specificata',
                          'publisher_published':date.astimezone(timezone.utc).isoformat(),'country':'Mondo','topic':topic_for(metadata['title']),'kind':'news','origin':'direct','cluster_size':1,'version_found_from':url}
                    set_matches(item,names);found.append(item)
                    if context['original'] and key(context['original'])==key(link):parent['original_captured']=True
                except Exception:continue
        except Exception:checked[url]=now.isoformat()
        return found

    with ThreadPoolExecutor(max_workers=4) as pool:
        for found in pool.map(inspect,parents):
            for item in found:
                if key(item['url']) not in known:
                    known.add(key(item['url']));retained.append(item)
    items.extend(retained)
    cache={'checked':{url:stamp for url,stamp in checked.items() if datetime.fromisoformat(stamp)>=cutoff},'items':retained}
    CACHE.write_text(json.dumps(cache,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Language versions: checked {len(parents)} author articles, retained {len(retained)} linked editions',flush=True)
