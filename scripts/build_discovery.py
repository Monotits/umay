#!/usr/bin/env python3
"""Build crawlable product discovery pages using only Python's standard library."""
from pathlib import Path
from html import escape, unescape
import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://umay.dev'
PRODUCTS = json.loads((ROOT / 'content/seo/products.json').read_text())
GUIDES = json.loads((ROOT / 'content/seo/guides.json').read_text())
TOOLS = json.loads((ROOT / 'content/seo/tools.json').read_text())
SITE = json.loads((ROOT / 'content/seo/site.json').read_text())
# Retired pages: old path -> page that now covers the topic. Each gets a noindex stub that forwards.
REDIRECTS = json.loads((ROOT / 'content/seo/redirects.json').read_text())
HUB = '/brolled/video-formats/'


def tool_url(t):
    # Low-traffic format pages were merged into one hub section each (Dec 2026 cleanup).
    return HUB + '#' + t['slug'] if t.get('merged') else f'/brolled/{t["slug"]}/'
BLOG = json.loads((ROOT / 'blog/posts.json').read_text())
# Superseded pages stay reachable but are kept out of the index.
NOINDEX = ['blog/hello-world.html', 'mindtype_privacy_policy.html', 'mindtype_terms_of_use.html']
E = escape
DEV_STORE = 'https://apps.apple.com/us/developer/bugra-gunay/id1540057343'
PERSON = {'@type': 'Person', '@id': BASE + '/about/#person', 'name': 'Buğra Günay', 'url': BASE + '/about/',
          'jobTitle': 'Independent iOS and macOS developer', 'homeLocation': {'@type': 'Place', 'name': 'Türkiye'},
          'sameAs': [DEV_STORE, 'https://x.com/yumaydev', 'https://www.instagram.com/umay.dev']}
ORG = {'@type': 'Organization', '@id': BASE + '/#organization', 'name': 'umay.dev', 'url': BASE + '/',
       'logo': BASE + '/assets/favicon.png', 'founder': {'@id': BASE + '/about/#person'},
       'sameAs': [DEV_STORE, 'https://x.com/yumaydev', 'https://www.instagram.com/umay.dev']}
AUTHOR = {'@type': 'Person', 'name': 'Buğra Günay', 'url': BASE + '/about/'}
BYLINE = '<p class="byline">By <a href="/about/">Buğra Günay</a>, maker of {}</p>'


def write(path, text):
    path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = '\n'.join(line.rstrip() for line in text.splitlines()) + '\n'
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


def schema(obj):
    return '<script type="application/ld+json">\n' + json.dumps(obj, ensure_ascii=False, indent=2).replace('</', '<\\/') + '\n</script>'


def meta(text, key, value, attr='name'):
    tag = f'<meta {attr}="{key}" content="{E(value, quote=True)}" />'
    pattern = rf'<meta\s+{attr}="{re.escape(key)}"[^>]*>'
    if re.search(pattern, text):
        return re.sub(pattern, lambda _: tag, text)
    return text.replace('</head>', '  ' + tag + '\n</head>')


def page(title, description, url, body, extra='', og_image='/assets/og-image.png'):
    return f'''<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{E(title)} | umay.dev</title>
  <meta name="description" content="{E(description, quote=True)}" />
  <meta name="robots" content="index, follow, max-image-preview:large" />
  <link rel="canonical" href="{BASE}{url}" />
  <link rel="icon" href="/assets/favicon.png" />
  <link rel="stylesheet" href="/css/umay.css" />
  <link rel="stylesheet" href="/css/discovery.css" />
  <meta property="og:type" content="{'article' if url.startswith('/guides/') and url != '/guides/' else 'website'}" />
  <meta property="og:site_name" content="umay.dev" />
  <meta property="og:title" content="{E(title, quote=True)}" />
  <meta property="og:description" content="{E(description, quote=True)}" />
  <meta property="og:url" content="{BASE}{url}" />
  <meta property="og:image" content="{BASE}{og_image}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:site" content="@yumaydev" />
  {extra}
</head>
<body>
  <nav class="discovery-nav" aria-label="Main navigation"><a href="/">umay.dev</a><a href="/#products">Apps</a><a href="/guides/">Guides</a><a href="/blog/">Product stories</a><a href="/about/">About</a></nav>
  <main class="editorial">{body}</main>
  <footer class="discovery-nav"><a href="/">All apps by umay.dev</a><a href="/about/">About the developer</a><a href="mailto:experlercom@gmail.com">Contact &amp; support</a></footer>
</body>
</html>
'''


def store_link(text):
    match = re.search(r'href="(https://apps\.apple\.com/[^" ]+)"', text)
    if not match:
        raise ValueError('Missing App Store link')
    return clean_store(re.sub(r'apps\.apple\.com/[a-z]{2}/app/', 'apps.apple.com/app/', unescape(match[1])))


def clean_store(url):
    """Drop campaign parameters so the catalogue keeps canonical store URLs."""
    base, _, query = url.partition('?')
    keep = [q for q in query.split('&') if q and q.split('=')[0] not in ('pt', 'ct')]
    return base + ('?' + '&'.join(keep) if keep else '')


def app_id(url):
    return re.search(r'/id(\d+)', url)[1]


def og_image(slug):
    return f'/assets/og/{slug}.png' if (ROOT / f'assets/og/{slug}.png').exists() else '/assets/og-image.png'


def smart_banner(p):
    # Safari's Smart App Banner only installs iOS apps; Mac pages would promote the wrong binary.
    return f'<meta name="apple-itunes-app" content="app-id={app_id(p["store"])}" />' if p['platform'] == 'iOS' else ''


def update_product(p):
    path = p['slug'] + '/index.html'
    text = (ROOT / path).read_text()
    p['store'] = store_link(text)
    text = re.sub(r'https://apps\.apple\.com/[a-z]{2}/app/', 'https://apps.apple.com/app/', text)
    text = text.replace('/#projects', '/#products')
    text = text.replace('/fenno/privacy', '/fenno-privacy-policy.html').replace('/fenno/terms', '/fenno-terms-of-use.html')
    if p['slug'] == 'mindtype':
        text = text.replace('/mindtype_privacy_policy.html', p['privacy']).replace('/mindtype_terms_of_use.html', p['terms'])
    text = re.sub(r'<title>.*?</title>', lambda _: '<title>' + E(p['title']) + '</title>', text, flags=re.S)
    for key, value, attr in [('description', p['summary'], 'name'), ('og:title', p['title'], 'property'), ('og:description', p['summary'], 'property'), ('twitter:title', p['title'], 'name'), ('twitter:description', p['summary'], 'name'), ('og:image', BASE + og_image(p['slug']), 'property'), ('twitter:image', BASE + og_image(p['slug']), 'name')]:
        text = meta(text, key, value, attr)
    if p['platform'] == 'iOS':
        text = meta(text, 'apple-itunes-app', 'app-id=' + app_id(p['store']))
    # This span belongs to the single existing h1, preserving each app's wordmark.
    text = re.sub(r'<span class="product-purpose">.*?</span>', '', text, flags=re.S)
    text = text.replace('</h1>', '<span class="product-purpose">' + E(p['heading']) + '</span></h1>', 1)
    if '/css/discovery.css' not in text:
        text = text.replace('</head>', '  <link rel="stylesheet" href="/css/discovery.css" />\n</head>')

    def update_schema(match):
        obj = json.loads(match[1])
        if obj.get('@type') in ['MobileApplication', 'SoftwareApplication']:
            obj.update({'description': p['summary'], 'applicationCategory': p['category'], 'url': BASE + '/' + p['slug'] + '/', 'downloadUrl': p['store'], 'image': BASE + '/' + p['icon']})
            # Unverified ratings and stale dates must not masquerade as current data.
            obj.pop('aggregateRating', None)
            obj.pop('dateModified', None)
        return schema(obj)

    text = re.sub(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', update_schema, text, flags=re.S)
    own = [g for g in GUIDES if g['product'] == p['slug']]
    guide_link = ('<h3>Guides</h3><ul>' + ''.join(f'<li><a href="/guides/{g["slug"]}/">{E(g["title"])}</a></li>' for g in own) + '</ul>') if own else '<p><a href="/guides/">Explore our iPhone and Mac app guides</a>.</p>'
    tools = [t for t in TOOLS if p['slug'] == 'brolled']
    if tools:
        guide_link += '<h3>Guides for each Brolled tool</h3><ul>' + ''.join(f'<li><a href="{tool_url(t)}">{E(t["title"])}</a></li>' for t in tools) + '</ul>'
    legal = ' · '.join(f'<a href="{p[key]}">{label}</a>' for key, label in [('privacy', 'Privacy policy'), ('terms', 'Terms of use')] if key in p)
    panel = f'''<!-- discovery:start -->
<section class="discovery-panel" aria-label="Download and useful links">
  <h2>Get started with {E(p['name'])}</h2>
  <p>{E(p['summary'])}</p>
  <p>Check the App Store for supported devices, minimum OS version, availability in your region and current local pricing. Some features may require an in-app purchase.</p>
  <a class="store-link" href="{E(p['store'], quote=True)}">View on {'Mac ' if p['platform'] == 'macOS' else ''}App Store</a>
  {guide_link}
  <p>{legal + ' · ' if legal else ''}<a href="mailto:experlercom@gmail.com">Contact support</a> · <a href="/#products">Explore all apps</a></p>
</section>
<!-- discovery:end -->'''
    if '<!-- discovery:start -->' in text:
        text = re.sub(r'<!-- discovery:start -->.*?<!-- discovery:end -->', lambda _: panel, text, flags=re.S)
    else:
        text = re.sub(r'(<footer\b)', lambda m: panel + '\n' + m[1], text, count=1)
    write(path, text)


def build_guides():
    for g in GUIDES:
        p = next(p for p in PRODUCTS if p['slug'] == g['product'])
        image = f'<figure><img src="/{g["image"]}" alt="{E(g["caption"], quote=True)}" loading="lazy" /><figcaption>{E(g["caption"])}</figcaption></figure>' if 'image' in g else ''
        # Visible answers to the related questions people search for; mirrored in FAQPage schema.
        faq = g.get('faq', [])
        faq_html = ('<h2>Frequently asked questions</h2>' + ''.join(f'<details open><summary>{E(q)}</summary><p>{E(a)}</p></details>' for q, a in faq)) if faq else ''
        body = f'''<a href="/guides/">All guides</a>
<h1>{E(g['title'])}</h1>{BYLINE.format(E(p['name']))}
<p class="lead">{E(g['description'])}</p>{g['body']}{image}{faq_html}
<aside class="discovery-panel"><h2>Try {E(p['name'])}</h2><p>{E(p['summary'])}</p><p><a href="/{p['slug']}/">Explore {E(p['name'])}, features and pricing</a></p><a class="store-link" href="{E(p['store'], quote=True)}">View on App Store</a></aside>'''
        url = f'/guides/{g["slug"]}/'
        data = {'@context': 'https://schema.org', '@type': 'Article', 'headline': g['title'], 'description': g['description'], 'inLanguage': 'en', 'mainEntityOfPage': BASE + url, 'author': AUTHOR, 'publisher': {'@type': 'Organization', 'name': 'umay.dev', 'url': BASE + '/'}}
        if 'image' in g:
            data['image'] = BASE + '/' + g['image']
        crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'Apps', 'item': BASE + '/'}, {'@type': 'ListItem', 'position': 2, 'name': 'Guides', 'item': BASE + '/guides/'}, {'@type': 'ListItem', 'position': 3, 'name': g['title'], 'item': BASE + url}]}
        faq_ld = schema({'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}) if faq else ''
        write('guides/' + g['slug'] + '/index.html', page(g['title'], g['description'], url, body, schema(data) + schema(crumbs) + faq_ld + smart_banner(p), og_image(p['slug'])))
    cards = ''.join(f'<article><h2><a href="/guides/{g["slug"]}/">{E(g["title"])}</a></h2><p>{E(g["description"])}</p></article>' for g in GUIDES)
    cards += '<h2>Short video formats with Brolled</h2><ul>' + ''.join(f'<li><a href="{tool_url(t)}">{E(t["title"])}</a> — {E(t["description"])}</li>' for t in TOOLS) + '</ul>'
    write('guides/index.html', page('Practical Guides for iPhone & Mac Apps', 'Practical how-tos for iPhone and Mac: color grading, captions, short video formats, filler words, supplement experiments, HomeKit automation, mood journaling and more.', '/guides/', '<h1>Make more of your apps</h1><p class="lead">Practical workflows for creating videos, keeping a journal and setting up your Mac.</p>' + cards))


def build_tools():
    p = next(p for p in PRODUCTS if p['slug'] == 'brolled')
    by_slug = {t['slug']: t for t in TOOLS}
    for t in [t for t in TOOLS if not t.get('merged')]:
        url = f'/brolled/{t["slug"]}/'
        steps = ''.join(f'<li><strong>{E(a)}.</strong> {E(b)}</li>' for a, b in t['steps'])
        tips = ''.join(f'<li>{E(x)}</li>' for x in t['tips'])
        faq = ''.join(f'<details open><summary>{E(q)}</summary><p>{E(a)}</p></details>' for q, a in t['faq'])
        image = f'<figure><img src="/{t["image"]}" alt="{E(t["imageAlt"], quote=True)}" loading="lazy" width="320" /><figcaption>{E(t["imageAlt"])}</figcaption></figure>' if t.get('image') else ''
        related = ''.join(f'<li><a href="{tool_url(by_slug[r])}">{E(by_slug[r]["title"])}</a></li>' for r in t['related'])
        body = f'''<a href="/brolled/">Brolled</a> › <a href="/guides/">Guides</a>
<h1>{E(t['h1'])}</h1>{BYLINE.format('Brolled')}
<p class="lead">{E(t['intro'])}</p>
<a class="store-link cta" href="{E(p['store'], quote=True)}">Try {E(t['tool'])} in Brolled — free on the App Store</a>
<h2>How to make it with Brolled</h2><ol>{steps}</ol>{image}
<h2>Tips for the format</h2><ul>{tips}</ul>
<h2>Frequently asked questions</h2>{faq}
<aside class="discovery-panel"><h2>Brolled: 19 short video tools in one app</h2><p>{E(p['summary'])} Free download with 3 free credits and every tool unlocked; free exports are SD with a watermark, and Pro removes the watermark and adds HD.</p><a class="store-link" href="{E(p['store'], quote=True)}">View on App Store</a><p><a href="/brolled/">See all Brolled features and pricing</a></p></aside>
<h2>More Brolled video formats</h2><ul>{related}</ul>'''
        howto = {'@context': 'https://schema.org', '@type': 'HowTo', 'name': t['h1'], 'description': t['description'], 'inLanguage': 'en', 'author': AUTHOR,
                 'tool': [{'@type': 'HowToTool', 'name': 'Brolled for iPhone'}],
                 'step': [{'@type': 'HowToStep', 'position': i + 1, 'name': a, 'text': b} for i, (a, b) in enumerate(t['steps'])]}
        if t.get('image'):
            howto['image'] = BASE + '/' + t['image']
        faq_ld = {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in t['faq']]}
        crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'Apps', 'item': BASE + '/'}, {'@type': 'ListItem', 'position': 2, 'name': 'Brolled', 'item': BASE + '/brolled/'}, {'@type': 'ListItem', 'position': 3, 'name': t['title'], 'item': BASE + url}]}
        write('brolled/' + t['slug'] + '/index.html', page(t['title'], t['description'], url, body, schema(howto) + schema(faq_ld) + schema(crumbs) + smart_banner(p), og_image('brolled')))


def redirect_stub(path, target):
    url = (target if target.startswith('http') else BASE + target).split('#')[0]
    write(path, f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="robots" content="noindex, follow" />
  <link rel="canonical" href="{E(url, quote=True)}" />
  <meta http-equiv="refresh" content="0; url={E(target, quote=True)}" />
  <title>Moved | umay.dev</title>
</head>
<body><p>This page has moved: <a href="{E(target, quote=True)}">{E(url)}</a>.</p></body>
</html>
''')


def build_hub():
    p = next(p for p in PRODUCTS if p['slug'] == 'brolled')
    merged = [t for t in TOOLS if t.get('merged')]
    toc = ''.join(f'<li><a href="#{t["slug"]}">{E(t["tool"])}</a></li>' for t in merged)
    sections = ''
    for t in merged:
        steps = ''.join(f'<li><strong>{E(a)}.</strong> {E(b)}</li>' for a, b in t['steps'])
        tips = ''.join(f'<li>{E(x)}</li>' for x in t['tips'])
        faq = ''.join(f'<details><summary>{E(q)}</summary><p>{E(a)}</p></details>' for q, a in t['faq'])
        sections += f'''<section id="{t["slug"]}"><h2>{E(t["h1"])}</h2><p>{E(t["intro"])}</p><h3>How to make it</h3><ol>{steps}</ol><h3>Tips</h3><ul>{tips}</ul>{faq}</section>'''
    own = [t for t in TOOLS if not t.get('merged')]
    more = ''.join(f'<li><a href="/brolled/{t["slug"]}/">{E(t["title"])}</a></li>' for t in own)
    body = f'''<a href="/brolled/">Brolled</a> › <a href="/guides/">Guides</a>
<h1>Short video formats you can make on iPhone</h1>{BYLINE.format('Brolled')}
<p class="lead">Reddit stories, text message stories, Would You Rather, quizzes, tier lists, beat-synced edits and classic meme endings: what each short video format is, how to make it on iPhone with Brolled, and tips that make it work on TikTok, Reels and Shorts.</p>
<a class="store-link cta" href="{E(p['store'], quote=True)}">Try them in Brolled — free on the App Store</a>
<h2>Formats on this page</h2><ul>{toc}</ul>{sections}
<h2>More Brolled guides</h2><ul>{more}</ul>
<aside class="discovery-panel"><h2>Brolled: 19 short video tools in one app</h2><p>{E(p['summary'])} Free download with 3 free credits and every tool unlocked; free exports are SD with a watermark, and Pro removes the watermark and adds HD.</p><a class="store-link" href="{E(p['store'], quote=True)}">View on App Store</a></aside>'''
    items = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': 'Short video formats', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': t['h1'], 'url': BASE + HUB + '#' + t['slug']} for i, t in enumerate(merged)]}
    faq_ld = {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for t in merged for q, a in t['faq'][:2]]}
    crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'Apps', 'item': BASE + '/'}, {'@type': 'ListItem', 'position': 2, 'name': 'Brolled', 'item': BASE + '/brolled/'}, {'@type': 'ListItem', 'position': 3, 'name': 'Short video formats', 'item': BASE + HUB}]}
    write('brolled/video-formats/index.html', page('Short Video Formats for TikTok & Reels: How to Make Each on iPhone', 'Reddit stories, fake text stories, Would You Rather, quiz videos, tier lists, beat sync, meme endings and more: what each format is and how to make it on iPhone.', HUB, body, schema(items) + schema(faq_ld) + schema(crumbs) + smart_banner(p), og_image('brolled')))
    for t in merged:
        redirect_stub(f'brolled/{t["slug"]}/index.html', HUB + '#' + t['slug'])
    for path, target in REDIRECTS.items():
        redirect_stub(path + 'index.html' if path.endswith('/') else path, target)


def build_about():
    apps = ''.join(f'<li><a href="/{p["slug"]}/"><strong>{E(p["name"])}</strong></a> — {E(p["heading"])}. <a href="{E(p["store"], quote=True)}">App Store</a></li>' for p in PRODUCTS)
    guides = ''.join(f'<li><a href="/guides/{g["slug"]}/">{E(g["title"])}</a></li>' for g in GUIDES)
    body = f'''<h1>About umay.dev</h1>
<p class="lead">umay.dev is the independent app studio of Buğra Günay, a solo iOS and macOS developer based in Türkiye. He designs, builds, publishes and supports every app on this site himself.</p>
<h2>Who makes these apps</h2>
<p>Buğra has been publishing apps on the App Store since 2020. There is no team behind umay.dev: when you email support, the person who answers is the person who wrote the app.</p>
<p>The apps are written natively in Swift and SwiftUI. When a feature can run on the device it does: Fenno analyzes speech on the iPhone, SuppLab and Cornerman have no accounts or servers, and Pulse Guard reads WiFi signals locally on the Mac. Each app links to its own privacy policy because data handling differs from app to app.</p>
<h2>Current apps</h2><ul>{apps}</ul>
<h2>Guides</h2><p>Practical, app-agnostic how-tos written alongside the apps:</p><ul>{guides}</ul>
<h2>Contact</h2>
<p>Support, bug reports, press or partnerships: <a href="mailto:experlercom@gmail.com">experlercom@gmail.com</a>. You can also find all apps on the <a href="{DEV_STORE}">App Store developer page</a>, and follow updates on <a href="https://x.com/yumaydev">X</a> and <a href="https://www.instagram.com/umay.dev">Instagram</a>.</p>'''
    profile = {'@context': 'https://schema.org', '@type': 'ProfilePage', 'url': BASE + '/about/', 'mainEntity': PERSON}
    org = dict({'@context': 'https://schema.org'}, **ORG)
    write('about/index.html', page('About umay.dev and its developer', 'umay.dev is the independent iPhone, iPad and Mac app studio of Buğra Günay, a solo developer in Türkiye. Who makes the apps, how they are built and how to get in touch.', '/about/', body, schema(profile) + schema(org)))


def build_blog():
    posts = json.loads((ROOT / 'blog/posts.json').read_text())
    posts.sort(key=lambda p: p['date'], reverse=True)
    cards = ''.join(f'<article><h2><a href="/blog/{p["slug"]}.html">{E(p["title"])}</a></h2><p>{E(p["excerpt"])}</p></article>' for p in posts)
    write('blog/index.html', page('Product Stories & App Development Notes', 'Stories behind the iPhone and Mac apps made by umay.dev, with links to practical guides and product details.', '/blog/', '<h1>Stories behind the apps</h1><p class="lead">Meet the ideas behind our products. For hands-on instructions, visit the <a href="/guides/">app guides</a>.</p>' + cards))
    # Existing stories already contain complete HTML. Use that single source at runtime.
    for post in posts:
        path = ROOT / ('blog/' + post['slug'] + '.html')
        text = path.read_text()
        if 'id="prerendered-content"' in text:
            text = text.replace('id="prerendered-content"', 'class="blog-post-content"')
            text = re.sub(r'<div class="blog-post-content" id="postContent"></div>', '', text)
            text = re.sub(r'<script>\s*fetch\(.*?</script>', '', text, flags=re.S)
            text = re.sub(r'<script>\s*// Hide prerendered content.*?</script>', '', text, flags=re.S)
        text = text.replace('href="/#blog"', 'href="/blog/"')
        # Stories are written by the developer; name him rather than the studio.
        text = re.sub(r'"author":\s*\{\s*"@type":\s*"(?:Person|Organization)",\s*"name":\s*"umay\.dev",\s*"url":\s*"[^"]*"\s*\}',
                      '"author": { "@type": "Person", "name": "Buğra Günay", "url": "https://umay.dev/about/" }', text)
        write(path, text)


def build_home():
    text = (ROOT / 'index.html').read_text()
    text = re.sub(r'<title>.*?</title>', '<title>umay.dev — Independent Apps for iPhone, iPad &amp; Mac</title>', text)
    text = meta(text, 'description', 'Discover independent iPhone, iPad and Mac apps for video editing, mood journaling, personal productivity and home automation. Explore features and download.')
    text = meta(text, 'og:title', 'umay.dev — Independent Apps for iPhone, iPad & Mac', 'property')
    text = meta(text, 'og:description', 'Explore apps for video editing, journaling, productivity and home automation, with practical guides to get started.', 'property')
    text = meta(text, 'twitter:title', 'umay.dev — Independent Apps for iPhone, iPad & Mac')
    text = meta(text, 'twitter:description', 'Explore apps for video editing, journaling, productivity and home automation, with practical guides to get started.')
    text = text.replace('We build apps<br/>people love.', 'Find your next<br/>favorite app.')
    text = re.sub(r'\s*<meta name="keywords"[^>]*>', '', text)
    site = {'@context': 'https://schema.org', '@type': 'WebSite', '@id': BASE + '/#website', 'name': 'umay.dev', 'url': BASE + '/', 'publisher': {'@id': BASE + '/#organization'}, 'inLanguage': 'en'}
    apps = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': 'Apps by umay.dev', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'url': BASE + '/' + p['slug'] + '/', 'name': p['name']} for i, p in enumerate(PRODUCTS)]}
    block = '<!-- schema:start -->\n' + schema(dict({'@context': 'https://schema.org'}, **ORG)) + '\n' + schema(site) + '\n' + schema(apps) + '\n<!-- schema:end -->'
    if '<!-- schema:start -->' in text:
        text = re.sub(r'<!-- schema:start -->.*?<!-- schema:end -->', lambda _: block, text, flags=re.S)
    else:
        text = re.sub(r'\s*<!-- Structured Data: Organization -->.*?<!-- Structured Data: WebSite -->\s*<script type="application/ld\+json">.*?</script>', lambda _: '\n  ' + block, text, count=1, flags=re.S)
    text = re.sub(r'(<p class="hero-tagline">).*?</p>', lambda m: m[1] + '\n          Edit videos, keep a personal journal, explore your decision-making habits or automate your home. Discover independent apps for <strong>iPhone, iPad and Mac</strong>, made by <strong>umay.dev</strong>.\n        </p>', text, count=1, flags=re.S)
    text = text.replace('6+</div>', '9</div>')
    text = text.replace('<a href="#blog">blog</a>', '<a href="/guides/">guides</a><a href="/blog/">blog</a>')
    if '/css/discovery.css' not in text:
        text = text.replace('</head>', '<link rel="stylesheet" href="/css/discovery.css" />\n</head>')
    # Render every card from the catalogue; gallery contents survive every rebuild.
    for asset in ['css/discovery.css', 'js/umay.js']:
        version = hashlib.sha256((ROOT / asset).read_bytes()).hexdigest()[:12]
        text = re.sub(r'(["\'])/?' + re.escape(asset) + r'(?:\?[^"\']*)?(["\'])',
                      lambda m: m[1] + '/' + asset + '?v=' + version + m[2], text)
    def card(p):
        slug, name = p['slug'], E(p['name'])
        # Screenshots may live on an app's own site (absolute URL) instead of in this repo.
        screenshots = ''.join(f'<img src="{shot["src"] if shot["src"].startswith("http") else "/" + shot["src"]}" alt="{E(shot["alt"], quote=True)}" loading="lazy" />' for shot in p['screenshots'])
        wide = ' gallery-wide' if p['platform'] == 'macOS' else ''
        return f'''<article class="project-card project-featured" data-color="{p['color']}" aria-labelledby="app-{slug}">
  <div class="project-icon"><img src="/{p['icon']}" alt="{name} app icon" loading="lazy" /></div>
  <div class="project-info">
    <h3 id="app-{slug}"><a href="/{slug}/">{name}</a></h3>
    <div class="project-tags"><span>{p['platform']}</span></div>
    <p>{E(p['summary'])}</p>
  </div>
  <div class="project-actions">
    <a class="store-link" href="{E(p['store'], quote=True)}" aria-label="Download {name} on the App Store">Download for {'Mac' if p['platform'] == 'macOS' else 'iOS'} <span aria-hidden="true">↗</span></a>
    <a class="details-link" href="/{slug}/">Explore {name} <span aria-hidden="true">→</span></a>
  </div>
  <div class="project-gallery{wide}">
    <div class="gallery-toolbar"><span>{len(p['screenshots'])} screenshots <span class="gallery-hint">· Scroll to explore</span></span>
      <div class="gallery-controls" hidden><button type="button" data-direction="-1" aria-controls="gallery-{slug}" aria-label="Previous {name} screenshots">←</button><button type="button" data-direction="1" aria-controls="gallery-{slug}" aria-label="Next {name} screenshots">→</button></div>
    </div>
    <div class="project-preview" id="gallery-{slug}" tabindex="0" role="region" aria-label="{name} screenshots">{screenshots}</div>
  </div>
</article>'''
    cards_html = '\n'.join(card(p) for p in PRODUCTS)
    text = re.sub(r'(<div class="projects-grid">).*?(</section>)', lambda m: m[1] + '\n' + cards_html + '\n</div>\n</div>\n' + m[2], text, count=1, flags=re.S)
    cards = ''.join(f'<a href="/guides/{g["slug"]}/" class="blog-card"><div class="blog-card-title">{E(g["title"])}</div><div class="blog-card-excerpt">{E(g["description"])}</div></a>' for g in GUIDES)
    block = '<!-- guides:start -->\n<div class="blog-grid">' + cards + '</div>\n<!-- guides:end -->'
    if '<!-- guides:start -->' in text:
        text = re.sub(r'<!-- guides:start -->.*?<!-- guides:end -->', lambda _: block, text, flags=re.S)
    else:
        text = re.sub(r'<div id="blogPosts" class="blog-grid">.*?</div>', lambda _: block, text, flags=re.S)
    text = text.replace('Thoughts &amp; updates', 'Practical guides for your apps').replace('From the Blog', 'Get Started')
    text = re.sub(r'<p class="blog-empty"[^>]*>.*?</p>', '', text)
    text = re.sub(r'<p style="margin-top:32px;.*?</p>', '<p style="margin-top:32px;text-align:center;"><a href="/guides/">All app guides</a> · <a href="/blog/">Stories behind the apps</a></p>', text, flags=re.S)
    write('index.html', text)


def mark_noindex():
    for name in NOINDEX:
        path = ROOT / name
        if path.exists():
            write(name, meta(path.read_text(), 'robots', 'noindex, follow'))


def public_pages():
    # go/ holds hand-written bio-link redirects with their own counting and campaign tokens.
    skip = {'fonts', 'scss', 'node_modules', 'font-awesome', '.git', '.claude', 'content', 'go'}
    return [p for p in ROOT.rglob('*.html') if not skip & set(p.relative_to(ROOT).parts)]


def campaign(path):
    rel = path.relative_to(ROOT).as_posix().removesuffix('index.html').removesuffix('.html').strip('/')
    rel = rel.replace('guides/', 'guide-').replace('/', '-') or 'home'
    return ('web-' + rel)[:40]


def finalize():
    """Campaign tokens on store links and optional analytics, applied to every public page."""
    pt = SITE.get('appStoreProviderToken', '').strip()
    token = SITE.get('cloudflareAnalyticsToken', '').strip()
    goat = SITE.get('goatcounterCode', '').strip()
    beacon = (f'<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon=\'{{"token": "{E(token)}"}}\'></script>' if token else '') + \
             (f'<script data-goatcounter="https://{goat}.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>' if goat else '')
    beacon = f'<!-- analytics:start -->{beacon}<!-- analytics:end -->' if beacon else ''
    # App Store id -> app name, so store-button clicks are counted per app and per page in GoatCounter.
    app_names = {app_id(p['store']): p['slug'] for p in PRODUCTS}
    app_names.setdefault('6760417795', 'pulse-companion')
    for path in public_pages():
        text = path.read_text()
        ct = campaign(path)

        def tag(m):
            url = clean_store(unescape(m[2]))
            if pt:
                url += ('&' if '?' in url else '?') + f'pt={pt}&ct={ct}'
            return m[1] + E(url, quote=True) + m[3]
        new = re.sub(r'(href=["\'])(https://apps\.apple\.com/[^"\']+)(["\'])', tag, text)
        page_path = '/' + path.relative_to(ROOT).as_posix().removesuffix('index.html')

        def click(m):
            tag_html = re.sub(r'\s+data-goatcounter-(?:click|title)="[^"]*"', '', m[0])
            if not goat:
                return tag_html
            ident = re.search(r'/id(\d+)', unescape(m[0]))
            name = 'appstore-' + app_names.get(ident[1] if ident else '', 'other')
            return tag_html[:-1] + f' data-goatcounter-click="{name}" data-goatcounter-title="{E(page_path, quote=True)}">'
        new = re.sub(r'<a\b[^>]*href="https://apps\.apple\.com/[^"]*"[^>]*>', click, new)
        new = re.sub(r'\s*<!-- analytics:start -->.*?<!-- analytics:end -->', '', new, flags=re.S)
        new = re.sub(r'\s*<!-- theme:start -->.*?<!-- theme:end -->', '', new, flags=re.S)
        if 'id="themeToggle"' in new:
            # Applies a stored theme before first paint so light-mode visitors see no dark flash.
            boot = ('<!-- theme:start --><meta name="color-scheme" content="dark" /><meta name="theme-color" content="#09090b" />'
                    '<script>try{var t=localStorage.getItem("theme");if(t==="light"||t==="dark"){document.documentElement.setAttribute("data-theme",t);document.querySelector(\'meta[name="color-scheme"]\').content=t}}catch(e){}</script>'
                    '<!-- theme:end -->')
            new = re.sub(r'(<meta name="viewport"[^>]*>)', lambda m: m[1] + '\n  ' + boot, new, count=1)
        if beacon and '</body>' in new:
            new = new.replace('</body>', beacon + '\n</body>', 1)
        if new != text:
            try:
                write(path.relative_to(ROOT), new)
            except PermissionError:
                print('Skipped (not writable):', path.relative_to(ROOT))


def build_llms():
    lines = ['# umay.dev', '', '> umay.dev is an independent app studio run by a solo developer. It makes native iPhone, iPad and Mac apps (Swift/SwiftUI) for short video creation, color grading, private journaling, voice reflection, decision games, supplement tracking and home automation. This file lists every active app with its official page and App Store link.', '']
    lines += ['## Active apps', '']
    for p in PRODUCTS:
        guide = next((g for g in GUIDES if g['product'] == p['slug']), None)
        lines += [f'### {p["name"]}', p['summary'], f'- Platform: {p["platform"]}', f'- Official page: {BASE}/{p["slug"]}/', f'- App Store: {p["store"]}']
        if p.get('privacy'):
            lines.append(f'- Privacy policy: {BASE}{p["privacy"]}')
        if guide:
            lines.append(f'- Guide: [{guide["title"]}]({BASE}/guides/{guide["slug"]}/)')
        lines.append('')
    lines += ['## Brolled video formats', '']
    lines += [f'- [{t["title"]}]({BASE}{tool_url(t)}): {t["description"]}' for t in TOOLS]
    lines += ['', '## Guides', '']
    lines += [f'- [{g["title"]}]({BASE}/guides/{g["slug"]}/): {g["description"]}' for g in GUIDES]
    lines += ['', '## Product stories', '']
    lines += [f'- [{b["title"]}]({BASE}/blog/{b["slug"]}.html): {b["excerpt"]}' for b in sorted(BLOG, key=lambda b: b['date'], reverse=True)]
    lines += ['', '## About', '', f'- Website: {BASE}/', '- X: https://x.com/yumaydev', '- Instagram: https://www.instagram.com/umay.dev', '- Contact: experlercom@gmail.com', '- Pricing, device requirements and availability: check each app\'s App Store page; they can change.', '']
    lines.insert(lines.index('## About') + 2, f'- Developer: Buğra Günay ({BASE}/about/)')
    lines.insert(lines.index('## About') + 3, f'- Full text for language models: {BASE}/llms-full.txt')
    write('llms.txt', '\n'.join(lines))
    write('llms-full.txt', build_llms_full())


def plain(html):
    text = re.sub(r'<h2>(.*?)</h2>', lambda m: '\n### ' + m[1] + '\n', html)
    text = re.sub(r'<li>', '- ', text)
    text = re.sub(r'</(p|li|ul|ol)>', '\n', text)
    return unescape(re.sub(r'<[^>]+>', '', text)).strip()


def page_faq(slug):
    text = (ROOT / slug / 'index.html').read_text()
    out = []
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        data = json.loads(raw)
        if data.get('@type') == 'FAQPage':
            out += [(q['name'], q['acceptedAnswer']['text']) for q in data['mainEntity']]
    return out


def build_llms_full():
    """Complete plain-text copy of the catalogue, guides and FAQs so answer engines can quote accurately."""
    out = ['# umay.dev — full text', '', f'Independent iPhone, iPad and Mac apps by Buğra Günay. Canonical site: {BASE}/. Prices and availability change; the App Store listing is authoritative.', '']
    for p in PRODUCTS:
        out += [f'## {p["name"]}', '', p['summary'], '', f'- Platform: {p["platform"]}', f'- Page: {BASE}/{p["slug"]}/', f'- App Store: {p["store"]}']
        if p.get('privacy'):
            out.append(f'- Privacy policy: {BASE}{p["privacy"]}')
        faq = page_faq(p['slug'])
        if faq:
            out += ['', '### Frequently asked questions', ''] + [f'Q: {q}\nA: {a}\n' for q, a in faq]
        out.append('')
    out += ['# Guides', '']
    for g in GUIDES:
        out += [f'## {g["title"]}', f'URL: {BASE}/guides/{g["slug"]}/', '', g['description'], '', plain(g['body']), '']
        if g.get('faq'):
            out += ['### FAQ'] + [f'Q: {q}\nA: {a}\n' for q, a in g['faq']]
    out += ['# Brolled video formats', '']
    for t in TOOLS:
        out += [f'## {t["title"]}', f'URL: {BASE}{tool_url(t)}', '', t['intro'], '', '### Steps']
        out += [f'{i + 1}. {a}: {b}' for i, (a, b) in enumerate(t['steps'])]
        out += ['', '### Tips'] + [f'- {x}' for x in t['tips']]
        out += ['', '### FAQ'] + [f'Q: {q}\nA: {a}\n' for q, a in t['faq']]
    return '\n'.join(out)


def sitemap(today):
    paths = ['index.html', 'about/index.html', 'blog/index.html', *[p['slug'] + '/index.html' for p in PRODUCTS]]
    paths += [str(p.relative_to(ROOT)) for p in sorted((ROOT / 'guides').rglob('*.html'))]
    paths += ['blog/' + p['slug'] + '.html' for p in BLOG]
    paths += ['brolled/' + t['slug'] + '/index.html' for t in TOOLS if not t.get('merged')]
    paths += ['brolled/video-formats/index.html']
    # Redirect stubs and other noindex pages never belong in the sitemap.
    paths = [p for p in paths if p not in NOINDEX and 'name="robots" content="noindex' not in (ROOT / p).read_text()]
    state_path = ROOT / 'content/seo/page-state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    ns = 'http://www.sitemaps.org/schemas/sitemap/0.9'
    ET.register_namespace('', ns)
    tree = ET.Element('{' + ns + '}urlset')
    next_state = {}
    for path in sorted(set(paths)):
        content = (ROOT / path).read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        old = state.get(path, {})
        lastmod = old.get('lastmod') if old.get('sha256') == digest else today
        next_state[path] = {'sha256': digest, 'lastmod': lastmod}
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', content.decode())
        if not canonical:
            raise ValueError('Missing canonical: ' + path)
        node = ET.SubElement(tree, '{' + ns + '}url')
        ET.SubElement(node, '{' + ns + '}loc').text = canonical[1]
        ET.SubElement(node, '{' + ns + '}lastmod').text = lastmod
    ET.indent(tree, space='  ')
    write('sitemap.xml', '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(tree, encoding='unicode') + '\n')
    write(state_path, json.dumps(next_state, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', default=datetime.date.today().isoformat(), help='Actual publication/update date (YYYY-MM-DD)')
    parser.add_argument('--sitemap-only', action='store_true')
    args = parser.parse_args()
    datetime.date.fromisoformat(args.date)
    if not args.sitemap_only:
        for product in PRODUCTS:
            update_product(product)
        build_guides()
        build_tools()
        build_hub()
        build_about()
        build_blog()
        build_home()
        mark_noindex()
        finalize()
        build_llms()
        subprocess.run([sys.executable, str(ROOT / 'scripts/optimize_images.py')], check=True)
    sitemap(args.date)
    print('Discovery pages and sitemap are up to date.')
