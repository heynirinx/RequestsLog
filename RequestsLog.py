import json
import os
import re
import html as html_module
import xml.dom.minidom
import uuid
import shlex
import time
from datetime import datetime
from http import HTTPStatus

import requests
from robot.api import logger
from robot.api.deco import keyword

METHOD_COLORS = {
    'GET':     '#0d9488',   # teal
    'POST':    '#2563eb',   # blue
    'PUT':     '#d97706',   # amber
    'PATCH':   '#7c3aed',   # purple
    'DELETE':  '#dc2626',   # red
    'HEAD':    '#6b7280',
    'OPTIONS': '#6b7280',
}
C_2XX = '#16a34a'
C_3XX = '#2563eb'
C_4XX = '#ea580c'
C_5XX = '#dc2626'
ACCENT = '#4f5fd6'

BINARY_CONTENT_TYPES = ('image/', 'audio/', 'video/', 'application/octet-stream', 'application/pdf')
MAX_BODY_DISPLAY = 50_000
PREVIEW_PX = 172     # body preview: ~8 lines
EXPANDED_PX = 340    # expanded body: internal scroll beyond this
HEADERS_PX = 132     # headers list scrolls internally beyond this
PREVIEW_LINES = 8

# Soft-neumorphism theme tokens
FONT_UI = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif"
FONT_MONO = "'Cascadia Code','Fira Code',Consolas,monospace"
C_BG = '#fcfdff'        # card surface: near-white with a hint of blue
C_SURFACE = '#ffffff'   # header bar, buttons
C_INSET = '#f5f8fe'     # code editor background
C_TEXT = '#2b3650'
C_MUTED = '#7a869f'
C_FAINT = '#b0b9cc'
C_LINE = 'rgba(90,110,160,0.09)'
C_SHADOW_SM = '0 1px 2px rgba(40,60,110,.07),0 0 0 1px rgba(90,110,160,.07)'
HL_KEY = '#3b78d4'
HL_STR = '#d9627f'
HL_NUM = '#1fa37a'
HL_BOOL = '#e08a1e'
HL_NULL = '#9b7bf0'
HL_PUNCT = '#a0aac2'
HL_FAINT = '#b0b9cc'
BODY_KIND_LABEL = {'json': 'JSON', 'xml': 'XML', 'text': 'Text', 'binary': 'Binary'}


class RequestsLog:
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_DOC_FORMAT = 'ROBOT'
    ROBOT_AUTO_KEYWORDS = True

    def __init__(self):
        self._session = requests.Session()

    # ── Public keywords ────────────────────────────────────────────────────

    @keyword(name='Send Request GET')
    def GET(self, url, params=None, headers=None, timeout=30, verify=True,
            expected_status=None, msg=None, **kwargs):
        return self._make_request('GET', url, params=params, headers=headers,
                                  timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request POST')
    def POST(self, url, data=None, json=None, params=None, headers=None,
             timeout=30, verify=True, expected_status=None, msg=None, **kwargs):
        return self._make_request('POST', url, data=data, json=json, params=params,
                                  headers=headers, timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request PUT')
    def PUT(self, url, data=None, json=None, params=None, headers=None,
            timeout=30, verify=True, expected_status=None, msg=None, **kwargs):
        return self._make_request('PUT', url, data=data, json=json, params=params,
                                  headers=headers, timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request PATCH')
    def PATCH(self, url, data=None, json=None, params=None, headers=None,
              timeout=30, verify=True, expected_status=None, msg=None, **kwargs):
        return self._make_request('PATCH', url, data=data, json=json, params=params,
                                  headers=headers, timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request DELETE')
    def DELETE(self, url, params=None, headers=None, timeout=30, verify=True,
               expected_status=None, msg=None, **kwargs):
        return self._make_request('DELETE', url, params=params, headers=headers,
                                  timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request HEAD')
    def HEAD(self, url, params=None, headers=None, timeout=30, verify=True,
             expected_status=None, msg=None, **kwargs):
        return self._make_request('HEAD', url, params=params, headers=headers,
                                  timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    @keyword(name='Send Request OPTIONS')
    def OPTIONS(self, url, params=None, headers=None, timeout=30, verify=True,
                expected_status=None, msg=None, **kwargs):
        return self._make_request('OPTIONS', url, params=params, headers=headers,
                                  timeout=timeout, verify=verify,
                                  expected_status=expected_status, msg=msg, **kwargs)

    # ── Core request dispatcher ────────────────────────────────────────────

    def _make_request(self, method, url, expected_status=None, msg=None, **kwargs):
        started = time.perf_counter()
        try:
            response = self._session.request(method, url, **kwargs)
        except requests.exceptions.RequestException as exc:
            self._log_error_card(exc, method, url, kwargs, (time.perf_counter() - started) * 1000)
            raise
        card_id = uuid.uuid4().hex[:12]
        self._log_card(response, card_id, data=kwargs.get('data'), files=kwargs.get('files'))
        self._check_status(response, expected_status, msg)
        return response

    def _check_status(self, response, expected_status, msg=None):
        if expected_status is None:
            response.raise_for_status()
        elif str(expected_status).lower() in ('any', 'anything'):
            pass
        else:
            actual = response.status_code
            expected = int(expected_status)
            if actual != expected:
                raise AssertionError(
                    msg or f'Expected status {expected} but got {actual}.'
                )

    # ── Card logging ───────────────────────────────────────────────────────

    def _log_card(self, response, card_id, data=None, files=None):
        req_data = self._extract_request_data(response.request, data, files)
        resp_data = self._extract_response_data(response)
        curl_str = self._build_curl_command(response.request, data, files)
        html_str = self._build_card_html(req_data, resp_data, curl_str, card_id)
        logger.info(html_str, html=True)

    def _log_error_card(self, exc, method, url, kwargs, elapsed_ms):
        """Log a card for requests that never got a response (timeout, connection refused, SSL...)."""
        req = getattr(exc, 'request', None)
        if req is None:
            try:
                req = requests.Request(method, url, headers=kwargs.get('headers'), params=kwargs.get('params'),
                                       data=kwargs.get('data'), json=kwargs.get('json'),
                                       files=kwargs.get('files')).prepare()
            except Exception:
                req = None
        if req is not None:
            req_data = self._extract_request_data(req, kwargs.get('data'), kwargs.get('files'))
            curl_str = self._build_curl_command(req, kwargs.get('data'), kwargs.get('files'))
        else:
            req_data = {'method': method, 'url': url, 'headers': {}, 'body_display': '',
                        'body_raw': '', 'body_kind': 'empty'}
            curl_str = ''
        if isinstance(exc, requests.exceptions.ConnectTimeout):
            label = 'Connection Timeout'
        elif isinstance(exc, requests.exceptions.Timeout):
            label = 'Read Timeout'
        elif isinstance(exc, requests.exceptions.SSLError):
            label = 'SSL Error'
        elif isinstance(exc, requests.exceptions.ConnectionError):
            label = 'Connection Error'
        else:
            label = type(exc).__name__
        resp_data = {
            'status_code': None, 'reason': label, 'elapsed_ms': round(elapsed_ms, 1), 'headers': {},
            'body_display': '', 'body_raw': '', 'body_kind': 'empty', 'content_type': '', 'size': None,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'error': str(exc) or label,
        }
        logger.info(self._build_card_html(req_data, resp_data, curl_str, uuid.uuid4().hex[:12]), html=True)

    # ── Data extraction ────────────────────────────────────────────────────

    def _raw_display(self, raw):
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', errors='replace')
        raw = raw or ''
        if len(raw) > MAX_BODY_DISPLAY:
            raw = raw[:MAX_BODY_DISPLAY] + f'\n... [truncated, {len(raw)} chars total]'
        return raw

    def _extract_request_data(self, req, data=None, files=None):
        if files:
            body_display, kind = self._describe_multipart(data, files), 'text'
            body_raw = body_display
        else:
            body_display, kind = self._parse_body(req.body, req.headers.get('Content-Type', ''))
            body_raw = self._raw_display(req.body) if kind in ('json', 'xml') else body_display
        return {
            'method': req.method,
            'url': req.url,
            'headers': dict(req.headers),
            'body_display': body_display,
            'body_raw': body_raw,
            'body_kind': kind,
        }

    def _extract_response_data(self, response):
        ct = response.headers.get('Content-Type', '')
        if any(ct.startswith(b) for b in BINARY_CONTENT_TYPES):
            body_display = f'[binary content, {len(response.content)} bytes]'
            kind = 'binary'
            body_raw = body_display
        else:
            try:
                raw = response.text
            except Exception:
                raw = '[could not decode response body]'
            body_display, kind = self._parse_body(raw, ct)
            body_raw = self._raw_display(raw) if kind in ('json', 'xml') else body_display

        return {
            'status_code': response.status_code,
            'reason': response.reason or '',
            'elapsed_ms': round(response.elapsed.total_seconds() * 1000, 1),
            'headers': dict(response.headers),
            'body_display': body_display,
            'body_raw': body_raw,
            'body_kind': kind,
            'content_type': ct,
            'size': len(response.content),
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'error': None,
        }

    def _parse_body(self, raw, content_type=''):
        """Return (display_text, kind); kind is one of json / xml / text / binary / empty."""
        if raw is None:
            return '', 'empty'
        if isinstance(raw, bytes):
            try:
                raw = raw.decode('utf-8')
            except Exception:
                return f'[binary, {len(raw)} bytes]', 'binary'
        if not raw.strip():
            return '', 'empty'
        ct = (content_type or '').lower()
        head = raw.lstrip()[:1]
        display, kind = raw, 'text'
        if 'json' in ct or head in ('{', '['):
            try:
                display = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
                kind = 'json'
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        if kind == 'text' and ('xml' in ct or (head == '<' and raw.rstrip().endswith('>'))) \
                and not any(h in ct for h in ('html', 'form')) and not raw.lstrip().lower().startswith('<!doctype html'):
            kind = 'xml'
            if '\n' not in raw.strip() and len(raw) <= MAX_BODY_DISPLAY and '<!ENTITY' not in raw:
                try:
                    pretty = xml.dom.minidom.parseString(raw.encode('utf-8')).toprettyxml(indent='  ')
                    lines = [ln for ln in pretty.split('\n') if ln.strip()]
                    if lines and lines[0].startswith('<?xml') and not raw.lstrip().startswith('<?xml'):
                        lines = lines[1:]
                    display = '\n'.join(lines)
                except Exception:
                    pass
        if len(display) > MAX_BODY_DISPLAY:
            display = display[:MAX_BODY_DISPLAY] + f'\n... [truncated, {len(display)} chars total]'
        return display, kind

    # ── Multipart helpers ──────────────────────────────────────────────────

    @staticmethod
    def _items(obj, expand_lists=False):
        """Normalize dict / list-of-tuples (as accepted by requests) to (key, value) pairs.
        With expand_lists, {'k': ['a', 'b']} becomes [('k', 'a'), ('k', 'b')] like requests does for form data."""
        if not obj or isinstance(obj, (str, bytes)):
            return []
        pairs = obj.items() if hasattr(obj, 'items') else obj
        out = []
        for k, v in pairs:
            if expand_lists and isinstance(v, (list, tuple)):
                out.extend((k, item) for item in v)
            else:
                out.append((k, v))
        return out

    @staticmethod
    def _to_text(v):
        if isinstance(v, bytes):
            return v.decode('utf-8', errors='replace')
        return str(v)

    @staticmethod
    def _file_size(fileobj):
        if isinstance(fileobj, (bytes, bytearray)):
            return len(fileobj)
        if isinstance(fileobj, str):
            return len(fileobj.encode('utf-8'))
        try:
            return os.fstat(fileobj.fileno()).st_size
        except Exception:
            pass
        try:
            return fileobj.tell()  # requests has already read the stream to the end
        except Exception:
            return None

    def _file_info(self, field, value):
        """Return (filename, content_type, size) for a `files` entry, mirroring requests' rules."""
        ctype = None
        if isinstance(value, (tuple, list)):
            filename = value[0] if len(value) > 0 else None
            fileobj = value[1] if len(value) > 1 else None
            ctype = value[2] if len(value) > 2 else None
        else:
            fileobj = value
            name = getattr(value, 'name', None)
            filename = os.path.basename(name) if isinstance(name, str) and not name.startswith('<') else None
        return filename or field, ctype, self._file_size(fileobj)

    def _describe_multipart(self, data, files):
        lines = ['[multipart/form-data]']
        fields = self._items(data, expand_lists=True)
        if fields:
            lines.append('')
            lines.append('── fields ──')
            for k, v in fields:
                lines.append(f'{k}: {self._to_text(v)}')
        lines.append('')
        lines.append('── files ──')
        for field, value in self._items(files):
            filename, ctype, size = self._file_info(field, value)
            meta = ', '.join(x for x in (ctype, f'{size} bytes' if size is not None else None) if x)
            lines.append(f'{field}: {filename}' + (f' ({meta})' if meta else ''))
        display = '\n'.join(lines)
        if len(display) > MAX_BODY_DISPLAY:
            display = display[:MAX_BODY_DISPLAY] + f'\n... [truncated, {len(display)} chars total]'
        return display

    @staticmethod
    def _sq(s):
        return "'" + s.replace("'", "'\\''") + "'"

    # Headers that curl adds automatically — no need to include in generated command
    _SKIP_HEADERS = frozenset({
        'user-agent', 'accept-encoding', 'accept', 'connection', 'content-length',
    })

    def _build_curl_command(self, req, data=None, files=None):
        if files:
            parts = ['curl', '-X', req.method]
            for k, v in req.headers.items():
                # curl -F generates its own Content-Type with a new boundary
                if k.lower() in self._SKIP_HEADERS or k.lower() == 'content-type':
                    continue
                parts += ['-H', self._sq(f'{k}: {v}')]
            for k, v in self._items(data, expand_lists=True):
                # --form-string: values starting with @ or < are sent literally
                parts += ['--form-string', self._sq(f'{k}={self._to_text(v)}')]
            for field, value in self._items(files):
                filename, ctype, _ = self._file_info(field, value)
                spec = f'{field}=@{filename}' + (f';type={ctype}' if ctype else '')
                parts += ['-F', self._sq(spec)]
            parts.append(self._sq(req.url))
            return ' '.join(parts)

        body = None
        if req.body:
            body = req.body
            if isinstance(body, bytes):
                body = body.decode('utf-8', errors='replace')

        parts = ['curl', '-X', req.method]
        for k, v in req.headers.items():
            if k.lower() in self._SKIP_HEADERS:
                continue
            safe_v = f'{k}: {v}'.replace("'", "'\\''")
            parts += ['-H', f"'{safe_v}'"]
        if body:
            safe_body = body.replace("'", "'\\''")
            parts += ['--data-raw', f"'{safe_body}'"]
        parts.append(f"'{req.url}'")
        return ' '.join(parts)

    # ── HTML card builder ──────────────────────────────────────────────────
    # Unified API Execution Log: one soft-neumorphic card, header row,
    # Request | Response columns, cURL footer. Inline styles only (plus one tiny
    # <style> for the chevron / hover polish) so it degrades gracefully inside
    # Robot Framework's log.html. Expand/collapse = <details>, copy = inline onclick.

    _CARD_CSS = (
        '<style>'
        '.rl-card summary{list-style:none;outline:none}'
        '.rl-card summary::-webkit-details-marker{display:none}'
        '.rl-chev{display:inline-block;transition:transform .15s ease}'
        '.rl-card details[open]>summary>.rl-chev{transform:rotate(90deg)}'
        '.rl-card summary:hover .rl-label{color:#4f5fd6}'
        '.rl-btn:hover{color:#4f5fd6}.rl-btn:active{background:#eef2fb}'
        '</style>'
    )

    _JSON_TOKEN = re.compile(
        r'("(?:\\.|[^"\\\n])*")(\s*:)?|\b(?:true|false)\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?')
    _XML_TOKEN = re.compile(
        r'<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|'
        r'<(/?)([\w:.-]+)((?:\s+[^\s=<>/]+\s*=\s*(?:"[^"]*"|\'[^\']*\'))*)\s*(/?)>', re.S)
    _XML_ATTR = re.compile(r'(\s+)([^\s=<>/]+)(\s*=\s*)("[^"]*"|\'[^\']*\')')
    _CURL_TOKEN = re.compile(r"('(?:[^']|'\\'')*')|(\s-{1,2}[A-Za-z][\w-]*)|^(curl)")

    @staticmethod
    def _rgba(hex_color, alpha):
        h = hex_color.lstrip('#')
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return f'rgba({r},{g},{b},{alpha})'

    @staticmethod
    def _darken(hex_color, factor=0.68):
        h = hex_color.lstrip('#')
        r, g, b = (int(int(h[i:i + 2], 16) * factor) for i in (0, 2, 4))
        return f'#{r:02x}{g:02x}{b:02x}'

    @staticmethod
    def _fmt_size(n):
        if n < 1024:
            return f'{n} B'
        if n < 1024 * 1024:
            return f'{n / 1024:.1f} KB'
        return f'{n / (1024 * 1024):.1f} MB'

    @staticmethod
    def _span(color, text, extra=''):
        return f'<span style="color:{color}{extra}">{html_module.escape(text)}</span>'

    # ── syntax highlighting (done in Python: no <script> needed) ──

    def _highlight(self, text, kind):
        if kind == 'json':
            return self._highlight_json(text)
        if kind == 'xml':
            return self._highlight_xml(text)
        return html_module.escape(text)

    def _highlight_json(self, text):
        esc, out, pos = html_module.escape, [], 0
        for m in self._JSON_TOKEN.finditer(text):
            out.append(esc(text[pos:m.start()]))
            tok = m.group(0)
            if m.group(1) is not None:
                if m.group(2):
                    out.append(self._span(HL_KEY, m.group(1)) + esc(m.group(2)))
                else:
                    out.append(self._span(HL_STR, tok))
            elif tok in ('true', 'false'):
                out.append(self._span(HL_BOOL, tok))
            elif tok == 'null':
                out.append(self._span(HL_NULL, tok, ';font-style:italic'))
            else:
                out.append(self._span(HL_NUM, tok))
            pos = m.end()
        out.append(esc(text[pos:]))
        return ''.join(out)

    def _highlight_xml(self, text):
        esc, out, pos = html_module.escape, [], 0
        for m in self._XML_TOKEN.finditer(text):
            out.append(esc(text[pos:m.start()]))
            pos = m.end()
            if m.group(2) is None:  # comment / declaration / CDATA
                tok = m.group(0)
                if tok.startswith('<!--'):
                    out.append(self._span(HL_FAINT, tok, ';font-style:italic'))
                else:
                    out.append(self._span(HL_NULL, tok))
                continue
            out.append(self._span(HL_PUNCT, '<' + m.group(1)))
            out.append(self._span(HL_KEY, m.group(2)))
            for a in self._XML_ATTR.finditer(m.group(3) or ''):
                out.append(esc(a.group(1)) + self._span(HL_NUM, a.group(2))
                           + self._span(HL_PUNCT, a.group(3)) + self._span(HL_STR, a.group(4)))
            out.append(self._span(HL_PUNCT, m.group(4) + '>'))
        out.append(esc(text[pos:]))
        return ''.join(out)

    def _highlight_curl(self, text):
        esc, out, pos = html_module.escape, [], 0
        for m in self._CURL_TOKEN.finditer(text):
            out.append(esc(text[pos:m.start()]))
            if m.group(1):
                out.append(self._span(HL_STR, m.group(1)))
            elif m.group(2):
                out.append(self._span(HL_KEY, m.group(2)))
            else:
                out.append(self._span(HL_NUM, m.group(3), ';font-weight:700'))
            pos = m.end()
        out.append(esc(text[pos:]))
        return ''.join(out)

    # ── building blocks ──

    def _copy_button(self, target_id=None):
        """Subtle raised Copy button. With target_id it copies that element; otherwise the visible viewer."""
        if target_id:
            src = f"document.getElementById('{target_id}').textContent"
        else:
            src = ("Array.prototype.filter.call(this.closest('details').querySelectorAll('[data-v]'),"
                   "function(x){return x.style.display!=='none'})[0].querySelector('[data-c]').textContent")
        js = (
            "event.preventDefault();event.stopPropagation();"
            f"var t={src},b=this,"
            "d=function(){b.textContent='Copied';setTimeout(function(){b.textContent='Copy'},1400)};"
            "if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(d)}"
            "else{var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);"
            "a.select();try{document.execCommand('copy')}catch(x){}document.body.removeChild(a);d()}"
        )
        return (
            f'<button type="button" class="rl-btn" onclick="{html_module.escape(js, quote=True)}" '
            f'style="background:{C_SURFACE};color:{C_MUTED};border:0;border-radius:999px;padding:3px 12px;'
            f'font:600 11px {FONT_UI};cursor:pointer;'
            f'box-shadow:{C_SHADOW_SM};">Copy</button>'
        )

    def _view_toggle(self, has_raw):
        """Pretty / Raw segmented control + Word-wrap toggle (inline handlers, no <script>)."""
        def seg_js(mode):
            return html_module.escape(
                "event.preventDefault();event.stopPropagation();"
                f"var s=this.closest('details'),m='{mode}';"
                "s.querySelectorAll('[data-v]').forEach(function(x){x.style.display=x.getAttribute('data-v')===m?x.getAttribute('data-d'):'none'});"
                f"s.querySelectorAll('[data-seg]').forEach(function(b){{var on=b.getAttribute('data-seg')===m;"
                f"b.style.background=on?'{C_SURFACE}':'transparent';b.style.color=on?'{ACCENT}':'{C_MUTED}';"
                "b.style.boxShadow=on?'0 1px 2px rgba(40,60,110,.15)':'none'})",
                quote=True)
        wrap_js = html_module.escape(
            "event.preventDefault();event.stopPropagation();"
            "var s=this.closest('details'),cs=s.querySelectorAll('[data-c]'),on=cs[0].style.whiteSpace!=='pre-wrap';"
            "cs.forEach(function(c){c.style.whiteSpace=on?'pre-wrap':'pre';c.style.wordBreak=on?'break-word':'normal'});"
            "s.querySelectorAll('[data-g]').forEach(function(g){g.style.display=on?'none':''});"
            f"this.style.color=on?'{ACCENT}':'{C_MUTED}'", quote=True)
        base = f'border:0;border-radius:999px;padding:3px 10px;font:600 11px {FONT_UI};cursor:pointer;'
        out = ''
        if has_raw:
            out += (
                f'<span style="display:inline-flex;gap:2px;padding:2px;border-radius:999px;background:{C_INSET};">'
                f'<button type="button" data-seg="pretty" onclick="{seg_js("pretty")}" style="{base}background:{C_SURFACE};'
                f'color:{ACCENT};box-shadow:0 1px 2px rgba(40,60,110,.15);">Pretty</button>'
                f'<button type="button" data-seg="raw" onclick="{seg_js("raw")}" style="{base}background:transparent;'
                f'color:{C_MUTED};">Raw</button></span>'
            )
        out += (f'<button type="button" onclick="{wrap_js}" title="Toggle word wrap" '
                f'style="{base}background:transparent;color:{C_MUTED};">Wrap</button>')
        return out

    def _size_buttons(self):
        """Expand (preview <-> max-height scroll) and Full (overlay detail viewer)."""
        base = (f'border:0;border-radius:999px;padding:3px 10px;font:600 11px {FONT_UI};cursor:pointer;'
                f'background:transparent;color:{C_MUTED};')
        expand_js = html_module.escape(
            "event.preventDefault();event.stopPropagation();"
            "var s=this.closest('details'),on=this.textContent==='Expand';"
            f"s.querySelectorAll('[data-v]').forEach(function(v){{v.style.maxHeight=on?'{EXPANDED_PX}px':'{PREVIEW_PX}px'}});"
            "this.textContent=on?'Collapse':'Expand'", quote=True)
        full_js = html_module.escape(
            "event.preventDefault();event.stopPropagation();"
            "var s=this.closest('details'),v=Array.prototype.filter.call(s.querySelectorAll('[data-v]'),"
            "function(x){return x.style.display!=='none'})[0].cloneNode(true);"
            "v.style.maxHeight='none';v.style.overflow='visible';"
            "var o=document.createElement('div');"
            "o.style.cssText='position:fixed;top:0;left:0;right:0;bottom:0;z-index:99999;background:rgba(28,39,64,.40);"
            "display:flex;align-items:center;justify-content:center;padding:4vh 4vw;box-sizing:border-box';"
            "o.onclick=function(e){if(e.target===o)o.remove()};"
            "var p=document.createElement('div');"
            f"p.style.cssText='background:{C_SURFACE};border-radius:16px;width:100%;max-width:1100px;max-height:92vh;"
            "display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(28,39,64,.30);overflow:hidden';"
            "var h=document.createElement('div');"
            f"h.style.cssText='display:flex;justify-content:space-between;align-items:center;padding:12px 18px;"
            f"font:700 13px {FONT_UI};color:{C_TEXT};border-bottom:1px solid {C_LINE}';"
            "h.innerHTML='<span>Full content</span>';"
            "var c=document.createElement('button');c.textContent='Close';"
            f"c.style.cssText='border:0;border-radius:999px;padding:4px 14px;background:{C_INSET};color:{C_MUTED};"
            f"font:600 12px {FONT_UI};cursor:pointer';c.onclick=function(){{o.remove()}};h.appendChild(c);"
            f"var w=document.createElement('div');w.style.cssText='overflow:auto;padding:14px;background:{C_BG}';"
            "var b=document.createElement('div');b.style.cssText='"
            f"background:{C_INSET};border-radius:12px;border:1px solid {C_LINE};overflow:hidden';b.appendChild(v);"
            "w.appendChild(b);p.appendChild(h);p.appendChild(w);o.appendChild(p);document.body.appendChild(o)",
            quote=True)
        return (f'<button type="button" onclick="{expand_js}" style="{base}">Expand</button>'
                f'<button type="button" onclick="{full_js}" style="{base}">Full</button>')

    @staticmethod
    def _pill(text, color=C_MUTED):
        return (
            f'<span style="font:600 10.5px {FONT_UI};color:{color};background:rgba(120,134,175,.13);'
            f'padding:1px 9px;border-radius:999px;white-space:nowrap;">{html_module.escape(text)}</span>'
        )

    def _section(self, label, content_html, pills='', action_html='', open=True, first=False):
        """Flat collapsible sub-section separated by a hairline."""
        summary = (
            f'<summary style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;padding:7px 0;cursor:pointer;'
            f'user-select:none;font-family:{FONT_UI};">'
            f'<span class="rl-chev" style="font-size:9px;color:{C_FAINT};width:10px;">&#9656;</span>'
            f'<span class="rl-label" style="font-size:12.5px;font-weight:700;color:{C_TEXT};">'
            f'{html_module.escape(label)}</span>{pills}'
            f'<span style="margin-left:auto;display:inline-flex;gap:6px;align-items:center;flex-wrap:wrap;">'
            f'{action_html}</span></summary>'
        )
        border = '' if first else f'border-top:1px solid {C_LINE};'
        return (
            f'<details{" open" if open else ""} style="{border}">{summary}'
            f'<div style="padding:0 0 10px;">{content_html}</div></details>'
        )

    _INSET_BOX = (
        f'background:{C_INSET};border-radius:12px;border:1px solid {C_LINE};'
        'box-shadow:inset 2px 2px 5px rgba(90,110,160,.07),inset -2px -2px 5px rgba(255,255,255,.9);'
        'overflow:hidden;max-width:100%;'
    )

    def _viewer(self, text, kind, vid, raw=None, gutter=True, wrap=False, max_height=PREVIEW_PX, color=C_TEXT):
        """Inset code viewer: line numbers, syntax colours, Pretty/Raw views, scrolls inside the card."""
        mono = f'font:12px/1.6 {FONT_MONO};'
        ws = 'pre-wrap' if wrap else 'pre'
        wb = 'word-break:break-word;' if wrap else ''
        body_html = self._highlight_curl(text) if kind == 'curl' else self._highlight(text, kind)
        gutter_html = ''
        if gutter:
            nums = '\n'.join(str(i) for i in range(1, text.count('\n') + 2))
            gutter_html = (
                f'<pre data-g aria-hidden="true" style="margin:0;padding:9px 8px 9px 10px;{mono}color:{C_FAINT};'
                f'text-align:right;user-select:none;background:transparent;border-right:1px solid {C_LINE};">'
                f'{nums}</pre>'
            )
        pretty = (
            f'<div data-v="pretty" data-d="flex" style="display:flex;max-height:{max_height}px;overflow:auto;">'
            f'{gutter_html}<pre data-c id="{vid}" style="margin:0;padding:9px 12px;{mono}color:{color};'
            f'white-space:{ws};{wb}flex:1;min-width:0;background:transparent;">{body_html}</pre></div>'
        )
        raw_html = ''
        if raw is not None:
            raw_html = (
                f'<div data-v="raw" data-d="block" style="display:none;max-height:{max_height}px;overflow:auto;">'
                f'<pre data-c style="margin:0;padding:9px 12px;{mono}color:{color};white-space:pre-wrap;'
                f'word-break:break-word;background:transparent;">{html_module.escape(raw)}</pre></div>'
            )
        return f'<div style="{self._INSET_BOX}">{pretty}{raw_html}</div>'

    def _section_headers(self, headers, sid, first=False):
        if not headers:
            content = (f'<div style="padding:3px 2px;color:{C_FAINT};font:italic 12px {FONT_UI};">'
                       f'No headers</div>')
            return self._section('Headers', content, first=first)
        rows = []
        for k, v in headers.items():
            rows.append(
                f'<div style="display:grid;grid-template-columns:minmax(80px,32%) 1fr;gap:10px;'
                f'padding:1px 2px;font:12px/1.5 {FONT_MONO};">'
                f'<span style="color:{C_MUTED};word-break:break-word;">{html_module.escape(str(k))}</span>'
                f'<span style="color:{C_TEXT};word-break:break-all;">{html_module.escape(str(v))}</span></div>'
            )
        plain = html_module.escape('\n'.join(f'{k}: {v}' for k, v in headers.items()))
        hidden = f'<pre id="{sid}" style="display:none;">{plain}</pre>'
        box = (f'<div style="max-height:{HEADERS_PX}px;overflow:auto;padding-right:4px;">'
               + ''.join(rows) + '</div>')
        return self._section('Headers', hidden + box,
                             pills=self._pill(str(len(headers))),
                             action_html=self._copy_button(sid), first=first)

    def _section_body(self, data, sid, empty_msg):
        text, kind = data['body_display'], data['body_kind']
        if kind == 'empty' or not text:
            content = (f'<div style="padding:12px;text-align:center;color:{C_FAINT};font:italic 12px {FONT_UI};'
                       f'{self._INSET_BOX}">{html_module.escape(empty_msg)}</div>')
            return self._section('Body', content, pills=self._pill('Empty'))
        raw = data.get('body_raw')
        has_raw = kind in ('json', 'xml') and raw is not None and raw != text
        label = BODY_KIND_LABEL.get(kind, 'Text')
        pills = self._pill(f'{label} · {self._fmt_size(len(text.encode("utf-8", "replace")))}')
        actions = self._view_toggle(has_raw)
        if text.count('\n') + 1 > PREVIEW_LINES or len(text) > 900:
            actions += self._size_buttons()
        actions += self._copy_button()
        return self._section('Body', self._viewer(text, kind, sid, raw=raw if has_raw else None),
                             pills=pills, action_html=actions)

    def _column(self, title, accent, sections_html):
        return (
            f'<div style="background:{C_BG};padding:14px 20px 4px;min-width:0;">'
            f'<div style="display:flex;align-items:center;gap:8px;padding-bottom:2px;font-family:{FONT_UI};">'
            f'<span style="width:8px;height:8px;border-radius:50%;background:{accent};"></span>'
            f'<span style="font-size:11px;font-weight:800;color:{C_MUTED};letter-spacing:1.2px;">'
            f'{html_module.escape(title.upper())}</span></div>{sections_html}</div>'
        )

    # ── result classification (colour + wording) ──

    def _status_color(self, code):
        if code is None:
            return C_5XX
        if 200 <= code < 300:
            return C_2XX
        if 300 <= code < 400:
            return C_3XX
        if 400 <= code < 500:
            return C_4XX
        if code >= 500:
            return C_5XX
        return '#6b7280'

    @staticmethod
    def _status_text(resp_data):
        code = resp_data['status_code']
        if code is None:
            return resp_data['reason'] or 'Error'
        reason = resp_data['reason']
        if not reason:
            try:
                reason = HTTPStatus(code).phrase
            except ValueError:
                reason = ''
        return f'{code} {reason}'.strip()

    @staticmethod
    def _error_message(resp_data):
        """Best-effort human message: exception text, or a message-like field from the body."""
        if resp_data.get('error'):
            return resp_data['error']
        text = resp_data.get('body_raw') or ''
        if not text.strip():
            return 'The server returned no response body.'
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                for key in ('message', 'error_description', 'detail', 'error', 'title', 'errors'):
                    if obj.get(key):
                        val = obj[key]
                        return val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
        except (ValueError, TypeError):
            pass
        snippet = re.sub(r'<[^>]+>', ' ', text) if text.lstrip().startswith('<') else text
        snippet = ' '.join(snippet.split())
        return snippet[:240] + ('…' if len(snippet) > 240 else '')

    def _error_banner(self, resp_data):
        code = resp_data['status_code']
        if code is not None and code < 400:
            return ''
        color = self._status_color(code)
        if code is None:
            title = resp_data['reason'] or 'Request failed'
        elif code < 500:
            title = 'Client Error'
        else:
            title = 'Server Error'
        return (
            f'<div style="margin:0 14px 12px;padding:10px 14px;border-radius:12px;'
            f'background:{self._rgba(color, .07)};font-family:{FONT_UI};">'
            f'<div style="font-size:12px;font-weight:800;color:{self._darken(color, .8)};">'
            f'{html_module.escape(title)}'
            f'<span style="font-weight:600;color:{C_MUTED};"> · {html_module.escape(self._status_text(resp_data))}</span></div>'
            f'<div style="font:12px/1.5 {FONT_MONO};color:{C_TEXT};margin-top:3px;word-break:break-word;">'
            f'{html_module.escape(self._error_message(resp_data))}</div></div>'
        )

    # ── header (raised) with QA metadata row ──

    def _build_card_header(self, req_data, resp_data):
        method = req_data['method']
        mcolor = METHOD_COLORS.get(method, '#6b7280')
        scolor = self._status_color(resp_data['status_code'])
        clock = (
            f'<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="{C_FAINT}" stroke-width="2" '
            f'stroke-linecap="round" style="vertical-align:-2px;margin-right:4px;"><circle cx="12" cy="12" r="9"/>'
            f'<path d="M12 7v5l3 2"/></svg>'
        )
        meta = []
        if resp_data.get('content_type'):
            meta.append(f'Content-Type: {resp_data["content_type"]}')
        if resp_data.get('size') is not None and resp_data['status_code'] is not None:
            meta.append(f'Size: {self._fmt_size(resp_data["size"])}')
        if resp_data.get('timestamp'):
            meta.append(resp_data['timestamp'])
        meta_row = (
            f'<span style="flex-basis:100%;font:11px {FONT_UI};color:{C_FAINT};padding-left:2px;">'
            f'{html_module.escape("  ·  ".join(meta))}</span>'
        ) if meta else ''
        return (
            f'<summary style="display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap;margin:0;'
            f'padding:12px 20px;background:{C_SURFACE};cursor:pointer;user-select:none;'
            f'font-family:{FONT_UI};">'
            f'<span style="background:{self._rgba(mcolor, .13)};color:{self._darken(mcolor, .8)};font:800 12px {FONT_UI};letter-spacing:.5px;'
            f'padding:4px 12px;border-radius:999px;">{html_module.escape(method)}</span>'
            f'<span style="flex:1;min-width:180px;font:600 13px {FONT_MONO};color:{C_TEXT};word-break:break-all;">'
            f'{html_module.escape(req_data["url"])}</span>'
            f'<span style="background:{self._rgba(scolor, .11)};color:{self._darken(scolor, .8)};font:700 12px {FONT_UI};'
            f'padding:4px 12px;border-radius:999px;white-space:nowrap;">{html_module.escape(self._status_text(resp_data))}</span>'
            f'<span style="font:12px {FONT_UI};color:{C_MUTED};white-space:nowrap;">{clock}{resp_data["elapsed_ms"]} ms</span>'
            f'<span class="rl-chev" style="font-size:10px;color:{C_MUTED};padding:0 4px;">&#9656;</span>'
            f'{meta_row}</summary>'
        )

    def _build_card_html(self, req_data, resp_data, curl_str, card_id):
        outer = (
            f'font-family:{FONT_UI};background:{C_BG};color:{C_TEXT};border-radius:16px;overflow:hidden;'
            f'margin:14px 6px;max-width:100%;box-sizing:border-box;'
            f'box-shadow:0 8px 24px rgba(40,60,110,.07),-4px -4px 12px rgba(255,255,255,.9);border:1px solid rgba(90,110,160,.07);'
        )
        req_col = self._column(
            'Request', '#4f5fd6',
            self._section_headers(req_data['headers'], f'{card_id}-rqh', first=True)
            + self._section_body(req_data, f'{card_id}-rqb', 'No request body'))
        if resp_data.get('error'):
            err = self._viewer(resp_data['error'], 'text', f'{card_id}-err', gutter=False, wrap=True,
                               max_height=200, color=self._darken(C_5XX))
            resp_inner = self._section('Error', err, action_html=self._copy_button(f'{card_id}-err'), first=True)
        else:
            resp_inner = (self._section_headers(resp_data['headers'], f'{card_id}-rph', first=True)
                          + self._section_body(resp_data, f'{card_id}-rpb', 'The response has no body'))
        resp_col = self._column('Response', self._status_color(resp_data['status_code']), resp_inner)
        grid = (
            f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:1px;'
            f'background:{C_LINE};border-top:1px solid {C_LINE};">{req_col}{resp_col}</div>'
        )
        curl = ''
        if curl_str:
            curl_id = f'{card_id}-curl'
            curl = (
                f'<div style="padding:2px 16px 0;border-top:1px solid {C_LINE};">'
                + self._section('cURL', self._viewer(curl_str, 'curl', curl_id, gutter=False, wrap=True,
                                                     max_height=120),
                                action_html=self._copy_button(curl_id), first=True, open=False)
                + '</div>'
            )
        return (
            f'{self._CARD_CSS}<div class="rl-card" id="card-{card_id}" style="{outer}">'
            f'<details open>{self._build_card_header(req_data, resp_data)}'
            f'{self._error_banner(resp_data)}{grid}{curl}</details></div>'
        )
