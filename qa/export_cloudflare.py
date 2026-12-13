#!/usr/bin/env python3
"""Static export of the Acworth PHP site for Cloudflare Pages (root domain, no subpath).

Mirrors the Pleasant Grove export: PHP built-in server renders all 37 routes,
saved as flat .html (+ dir index.html for the homepage), assets copied,
root-relative refs rewritten to the /acworth-water-damage subpath, .nojekyll
added. Verifies the export locally with an extensionless-fallback server
(GitHub Pages serves /slug from /slug.html) before anything is pushed.

Usage: python3 export_pages.py [--skip-server]   (server auto-starts on 8893)
"""
import json, os, re, shutil, subprocess, sys, time, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path('/home/hatch/workspace/acworth-water-damage')
OUT = Path('/home/hatch/workspace/acworth-export-cloudflare')
BASE = 'https://www.acworthwaterdamagerestoration.us'
PREFIX = ''  # Cloudflare: root domain, no subpath prefix
PHP_PORT = 8898
VERIFY_PORT = 8900
LOG = SRC / 'qa' / 'EXPORT-CLOUDFLARE-2026-11-13.md'
PHP_BIN = str(SRC / 'qa' / 'phpcli' / 'usr' / 'bin' / 'php8.3')
MBSTRING = str(SRC / 'qa' / 'phpcli' / 'usr' / 'lib' / 'php' / '20230831' / 'mbstring.so')

def routes():
    # Single source of truth: the dynamic sitemap (index.php builds it from
    # $PAGES, so it always lists every route the router serves — 37 after
    # the 2026-12-13 content-update merges). The PHP server must already be up when this
    # runs; main() starts it before calling routes().
    status, body = fetch(f'http://127.0.0.1:{PHP_PORT}/sitemap.xml')
    if status != 200:
        raise SystemExit('sitemap fetch failed during route discovery')
    locs = re.findall(r'<loc>([^<]+)</loc>', body.decode())
    rts = []
    for u in locs:
        if not u.startswith(BASE):
            raise SystemExit(f'sitemap loc off base: {u}')
        slug = u[len(BASE):] or '/'
        rts.append(slug)
    return rts

def out_path(slug):
    if slug == '/':
        return OUT / 'index.html'
    parts = slug.strip('/').split('/')
    return OUT.joinpath(*parts).with_suffix('.html')

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'acworth-export/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()

def fetch_status(url, timeout=30):
    # Like fetch(), but a 4xx/5xx status is returned instead of raised —
    # needed to capture the PHP router's real 404 body for 404.html.
    try:
        return fetch(url, timeout)
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def wait_port(port, proc, tries=40):
    import socket
    for _ in range(tries):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                return True
        except OSError:
            if proc.poll() is not None:
                return False
            time.sleep(0.5)
    return False

PREFIX_RE = re.compile(r"""((?:["']|,\s*|url\())/(?!>|/)""")
def prefix_text(text):
    return PREFIX_RE.sub(lambda m: m.group(1) + PREFIX + '/', text)

def main():
    # --- start PHP dev server first: routes() reads the live sitemap ---
    proc = None
    try:
        fetch(f'http://127.0.0.1:{PHP_PORT}/')
        print(f'php server already running on {PHP_PORT}')
    except Exception:
        # Router script = index.php itself: without one, the built-in server
        # 404s any extensioned path that is not a real file (/sitemap.xml).
        proc = subprocess.Popen([PHP_BIN, '-d', f'extension={MBSTRING}', '-S', f'127.0.0.1:{PHP_PORT}', '-t', str(SRC),
                                 str(SRC / 'index.php')],
                                stdout=open(SRC / 'qa' / 'export-server.log', 'w'),
                                stderr=subprocess.STDOUT)
        if not wait_port(PHP_PORT, proc):
            print('FATAL: php server did not start'); sys.exit(1)
        print('php server started on 8893')

    problems = []
    rts = routes()
    print(f'routes: {len(rts)}')
    if len(rts) != 37:
        problems.append(f'route count {len(rts)} != 37')

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    try:
        # --- render routes ---
        for slug in rts:
            status, body = fetch(f'http://127.0.0.1:{PHP_PORT}{slug}')
            if status != 200:
                problems.append(f'{slug} -> HTTP {status}'); continue
            p = out_path(slug)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
        # sitemap (dynamic, already carries Pages URL via SITE['url'])
        status, body = fetch(f'http://127.0.0.1:{PHP_PORT}/sitemap.xml')
        if status != 200:
            problems.append(f'sitemap.xml -> HTTP {status}')
        else:
            (OUT / 'sitemap.xml').write_bytes(body)

        # --- 404 page (DEEP FIX 2026-11-14, P1-1/P2-1/P2-2) ---
        # The PHP router 404s correctly; render its template to 404.html
        # so Cloudflare Pages serves a real 404 instead of falling back
        # to index.html with HTTP 200 (the live soft-404). The template
        # carries noindex + no homepage canonical/og:url (see index.php).
        status404, body404 = fetch_status(f'http://127.0.0.1:{PHP_PORT}/definitely-not-a-page-xyz')
        if status404 != 404:
            problems.append(f'404 template -> HTTP {status404} (expected 404)')
        else:
            (OUT / '404.html').write_bytes(body404)

        # --- copy static files ---
        shutil.copytree(SRC / 'assets', OUT / 'assets')
        for name in ['favicon.ico', 'favicon.svg', 'favicon-16x16.png', 'favicon-32x32.png',
                     'favicon-48x48.png', 'favicon-192x192.png', 'favicon-512x512.png',
                     'apple-touch-icon.png', 'site.webmanifest', 'robots.txt', 'llms.txt',
                     '6aa940faa13a339621b16a5bd98b6d0f.txt']:
            shutil.copy2(SRC / name, OUT / name)
        (OUT / '.nojekyll').write_text('')
        # 2026-12-13 merges: 4 retired URLs 301 to their targets,
        # slash + no-slash forms, single hop (Cloudflare Pages _redirects).
        (OUT / '_redirects').write_text(
            '/water-mitigation-acworth-ga /emergency-water-extraction-acworth-ga 301\n'
            '/water-mitigation-acworth-ga/ /emergency-water-extraction-acworth-ga 301\n'
            '/water-damage-repair-acworth-ga / 301\n'
            '/water-damage-repair-acworth-ga/ / 301\n'
            '/appliance-leak-water-damage-acworth-ga /water-heater-leak-cleanup-acworth-ga 301\n'
            '/appliance-leak-water-damage-acworth-ga/ /water-heater-leak-cleanup-acworth-ga 301\n'
            '/lake-allatoona-water-damage /resources/lake-allatoona-high-water-basement 301\n'
            '/lake-allatoona-water-damage/ /resources/lake-allatoona-high-water-basement 301\n')
    finally:
        if proc is not None:
            proc.terminate()
            try: proc.wait(timeout=10)
            except Exception: proc.kill()

    # --- subpath prefix rewrite (html + css only) — SKIPPED on Cloudflare (root domain) ---
    rewritten = 0
    for f in [] if not PREFIX else list(OUT.rglob('*.html')) + list(OUT.rglob('*.css')):
        txt = f.read_text(encoding='utf-8', errors='strict')
        new = prefix_text(txt)
        if new != txt:
            f.write_text(new, encoding='utf-8'); rewritten += 1
    print(f'prefix-rewritten files: {rewritten}')

    # --- local verification with extensionless fallback ---
    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw): super().__init__(*a, directory=str(OUT), **kw)
        def translate_path(self, path):
            p = super().translate_path(path)
            # Pages tries path.html BEFORE the directory: /locations must serve
            # locations.html, not a listing of the locations/ dir.
            if not p.endswith('.html'):
                cand = p + '.html'
                if os.path.exists(cand): return cand
            return p
        def send_error(self, code, message=None, explain=None):
            # DEEP FIX 2026-11-14 (P1-1): mirror Cloudflare Pages — when
            # 404.html exists, an unknown path is answered with the 404
            # template AT 404, not the default error page and not index.html.
            if code == 404 and (OUT / '404.html').is_file():
                body = (OUT / '404.html').read_bytes()
                self.send_response(404)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().send_error(code, message, explain)
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer(('127.0.0.1', VERIFY_PORT), H)
    import threading
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    try:
        ok = 0
        home_txt = ''
        contact_txt = ''
        for slug in rts:
            url = f'http://127.0.0.1:{VERIFY_PORT}{slug}'
            try:
                status, body = fetch(url)
            except Exception as e:
                problems.append(f'verify {slug}: {e}'); continue
            txt = body.decode('utf-8', errors='replace')
            if 'waterdamgenaples' in txt:
                problems.append(f'verify {slug}: Naples mailbox leaks into html')
            if 'gmail.com' in txt:
                problems.append(f'verify {slug}: gmail address in html')
            if slug == '/': home_txt = txt
            if slug == '/contact': contact_txt = txt
            if status != 200:
                problems.append(f'verify {slug}: HTTP {status}'); continue
            h1 = len(re.findall(r'<h1[ >]', txt))
            if h1 != 1: problems.append(f'verify {slug}: H1 count {h1}')
            if 'localhost' in txt or 'localhost:8000' in txt:
                problems.append(f'verify {slug}: localhost trace in html')
            if '//acworthwaterdamagerestoration' in txt:
                problems.append(f'verify {slug}: double-slash www')
            if '/acworth-water-damage/' in txt:
                problems.append(f'verify {slug}: stale Pages subpath prefix')
            if 'growthaura.github.io' in txt:
                problems.append(f'verify {slug}: Pages ref in html')
            if re.search(r'''(?:href|src)=["']/acworth-water-damage/''', txt):
                problems.append(f'verify {slug}: stale Pages subpath in href/src')
            if BASE not in txt:
                problems.append(f'verify {slug}: www canonical missing')
            ok += 1
        # Forms (Google Sheets webhook, San Bruno pattern): every form
        # posts straight to the Apps Script webhook from the browser.
        # Phase 1: the action is the placeholder the parent swaps for the
        # real /exec URL in phase 2. The old "does not send email yet"
        # notice must be gone from every form page.
        for _label, _txt in (('home', home_txt), ('contact', contact_txt)):
            # Phase 1 the action is the placeholder; phase 2 it is the real
            # Apps Script /exec URL. Either shape passes; anything else fails.
            if '__ACWORTH_LEADS_WEBHOOK_URL__' not in _txt and 'https://script.google.com/macros/s/' not in _txt:
                problems.append(f'form {_label}: webhook action missing (neither placeholder nor /exec URL)')
            if 'https://script.google.com/macros/s/' in _txt and '/exec' not in _txt:
                problems.append(f'form {_label}: webhook URL without /exec')
            if 'does not send email yet' in _txt:
                problems.append(f'form {_label}: stale "does not send email yet" notice')
            if 'id="form-status"' not in _txt:
                problems.append(f'form {_label}: #form-status div missing')
            if 'main.js?v=6' not in _txt:
                problems.append(f'form {_label}: main.js?v=6 missing')
        # sitemap + robots + css checks
        status, body = fetch(f'http://127.0.0.1:{VERIFY_PORT}/sitemap.xml')
        sm = body.decode()
        locs = re.findall(r'<loc>([^<]+)</loc>', sm)
        if len(locs) != 37: problems.append(f'sitemap locs {len(locs)} != 37')
        if any(not u.startswith(BASE) for u in locs): problems.append('sitemap loc not on Pages base')
        if 'localhost' in sm: problems.append('sitemap has localhost')
        status, body = fetch(f'http://127.0.0.1:{VERIFY_PORT}/robots.txt')
        if 'localhost' in body.decode(): problems.append('robots has localhost')
        if BASE + '/sitemap.xml' not in body.decode(): problems.append('robots sitemap not www URL')
        status, body = fetch(f'http://127.0.0.1:{VERIFY_PORT}/assets/css/styles.css')
        css = body.decode()
        if status != 200: problems.append('css 200 fail')
        if '/acworth-water-damage/' in css: problems.append('css stale Pages subpath')
        if '//acworthwaterdamagerestoration' in css: problems.append('css double-slash www')
        if 'growthaura.github.io' in css: problems.append('css Pages ref')
        # 404.html in the export + Pages-style behaviour on bogus paths
        p404 = OUT / '404.html'
        if not p404.is_file():
            problems.append('export missing 404.html')
        else:
            t404 = p404.read_text(encoding='utf-8', errors='replace')
            if 'noindex' not in t404: problems.append('404.html lacks noindex')
            if 'rel="canonical"' in t404: problems.append('404.html carries a canonical')
            if 'og:url' in t404: problems.append('404.html carries og:url')
            if 'Page Not Found' not in t404: problems.append('404.html lacks the 404 template')
            if 'ld+json' in t404: problems.append('404.html carries JSON-LD')
        for bogus in ['/definitely-not-a-page-xyz', '/assets/img/nope.jpg']:
            st, bd = fetch_status(f'http://127.0.0.1:{VERIFY_PORT}{bogus}')
            btxt = bd.decode('utf-8', errors='replace')
            if st != 404:
                problems.append(f'verify {bogus}: HTTP {st} (expected 404)')
            elif 'Page Not Found' not in btxt:
                problems.append(f'verify {bogus}: 404 body is not the 404 template')
            elif 'noindex' not in btxt:
                problems.append(f'verify {bogus}: 404 body lacks noindex')
        red = OUT / '_redirects'
        if not red.is_file() or len(red.read_text().strip().splitlines()) != 8:
            problems.append('_redirects missing or not 8 lines')
        print(f'verified routes ok: {ok}/37, sitemap locs: {len(locs)}')
    finally:
        srv.shutdown()

    files = sorted(str(p.relative_to(OUT)) for p in OUT.rglob('*') if p.is_file())
    log = [
        '# Acworth Cloudflare Pages static export — 2026-11-14',
        '',
        f'- Routes rendered: {len(rts)}/37 (PHP dev server 127.0.0.1:{PHP_PORT})',
        f'- Export dir: {OUT} — {len(files)} files',
        f'- Prefix-rewritten files: {rewritten} (no subpath — root domain)',
        f'- Local verify (extensionless fallback server :{VERIFY_PORT}): routes ok {ok}/37',
        f'- Sitemap locs: {len(locs)} (all on {BASE})',
        f'- 404.html: present (DEEP FIX 2026-11-14 — noindex, no homepage canonical/og:url)',
        f'- .nojekyll: present',
        f'- PROBLEMS: {len(problems)}',
    ]
    for p in problems: log.append(f'  - {p}')
    LOG.write_text('\n'.join(log) + '\n')
    print('\n'.join(log))
    print('files:', len(files))
    sys.exit(1 if problems else 0)

if __name__ == '__main__':
    main()
