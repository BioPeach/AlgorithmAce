"""算法能手 — GitHub metadata monitor and explicitly requested discovery.
No clone, command execution, graph writes or calls to a model from the scheduler.
The local cache is disposable and deliberately separate from research revisions.
"""
from __future__ import annotations

import json
import re
import socket
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

import store as S

GITHUB = 'https://api.github.com'
EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest'
DEFAULTS = dict(enabled=False, primary=True, interval=6, frequency='daily',
                day=0, hour='09:00', scope='topics', topics=[], repos=[],
                tz='local', resume=True, notify=False, quiet=True,
                quietFrom='22:00', quietTo='08:00', impactOnly=False,
                heads=True, tags=True, releases=True)
LOCK = threading.RLock()
RUN = threading.Lock()
LOCAL = threading.local()
STOP = threading.Event()
_THREAD = None
_TASK = {}
_FIELDS = re.compile(r'^[a-zA-Z0-9-]{1,100}/[a-zA-Z0-9._-]{1,128}$')
_SHA = re.compile('[0-9a-fA-F]{7,64}')
_SENSITIVE = re.compile(r'(?i)((?:^|/)(?:\.env|\.git|\.aws|secrets?|credentials?|private[_-]?key|id_rsa|\.npmrc)|\.(?:pem|crt|pfx|key|xlsx|csv|tsv|parquet|log|db|vcf|fa|gz|fastq|sam|bam|bed|h5|rds|xml|ipynb)$)')
_RISK = re.compile(r'(?i)(?:\.(?:py|[ch]pp|[ch]|java|jl|go|r|rs|sh|m|pl|ya?ml|ini|toml|json|scala|js|ts)$|bug|fix|core|default|parameter|algorithm|perf(?:ormance)?|refactor|threshold|修复|性能|阈值)')
_DOC = re.compile(r'(?i)(?:^|/)(?:\.github|docs?|tests?|examples?|readme|licen[sc]e|changelog)(?:[./_-]|$)|\.(?:rst|md|txt|png|svg|jpg)$')


def _json(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _clip(value, length=360):
    return str(value or '').strip()[:length]


def _redact(s):
    s = re.sub(r'(?i)\b(?:gh[pousr]_\w{12,}|github_pat_\w{12,}|sk-[a-z0-9_-]{10,})\b', '***', s)
    s = re.sub(r'(?i)\b(?:Bearer|Basic)\s+[^\s,;]+', '***', s)
    s = re.sub(r'(?i)\b(password|token|secret|api[-_]?key|authorization)\W{1,6}[^\s,;]+', r'\1 ***', s)
    s = re.sub(r'\b[A-Za-z]:[\\/][^\s]+|(?:/home/|/Users/)[^\s]+', '〈本机路径〉', s)
    return s


def slug(text):
    """Only accept a verified GitHub slug or a github.com URL, never credentials."""
    s = str(text or '').strip()
    if s.startswith('git@github.com:'):
        s = s.split(':', 1)[1]
    if s.lower().startswith('github.com/'):
        s = 'https://' + s
    if '://' in s:
        try:
            u = urlsplit(s)
        except ValueError:
            return ''
        if u.scheme not in ('https', 'http') or u.netloc.lower() != 'github.com':
            return ''
        s = '/'.join(u.path.strip('/').split('/')[:2])
    s = s.strip('/').removesuffix('.git')
    if _FIELDS.fullmatch(s) and '..' not in s and s.split('/')[1] != '.':
        return s.lower()
    return ''


def _stamp(ts=None, tz='local'):
    d = datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc)
    return d.astimezone() if tz == 'local' else d.astimezone(timezone(timedelta(minutes=int(tz))))


def _next(cfg, now):
    if cfg['frequency'] == 'interval':
        return now + 3600 * cfg['interval']
    d = _stamp(now, cfg['tz'])
    h, m = map(int, cfg['hour'].split(':'))
    nxt = d.replace(hour=h, minute=m, second=0, microsecond=0)
    if nxt <= d:
        nxt += timedelta(days=1)
    if cfg['frequency'] == 'weekly':
        nxt += timedelta(days=(cfg['day'] - nxt.weekday()) % 7)
    # Let the OS resolve the actual UTC offset on the chosen local calendar date.
    return int((nxt.replace(tzinfo=None) if cfg['tz'] == 'local' else nxt).timestamp())


def _quiet(cfg, ts):
    if not cfg.get('quiet'):
        return False
    h = _stamp(ts, cfg['tz']).strftime('%H:%M')
    a, b = cfg['quietFrom'], cfg['quietTo']
    return a <= h < b if a < b else h >= a or h < b


def _settings(raw):
    s = DEFAULTS | {k: v for k, v in raw.items() if k in DEFAULTS}
    for k, v in DEFAULTS.items():
        if isinstance(v, bool) and not isinstance(s[k], bool):
            raise ValueError('请使用有效的开关设置')
    for k in ('hour', 'quietFrom', 'quietTo'):
        if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', str(s[k])):
            raise ValueError('请填写完整的时分')
    if s['frequency'] not in ('interval', 'daily', 'weekly') or s['scope'] not in ('all', 'topics', 'repos'):
        raise ValueError('请选择检查频率和范围')
    s['day'], s['interval'] = int(s['day']), int(s['interval'])
    if s['day'] not in range(7) or not 1 <= s['interval'] <= 720:
        raise ValueError('间隔请输入 1 至 720 小时')
    if s['tz'] != 'local':
        s['tz'] = int(s['tz'])
        if not -720 <= s['tz'] <= 840:
            raise ValueError('时区无效')
    for key in ('topics', 'repos'):
        s[key] = list(dict.fromkeys(_clip(x, 250) for x in s[key] if x))
    if s['enabled'] and s['scope'] != 'all' and not s[s['scope']]:
        raise ValueError('请先选择要定时检查的目标或仓库')
    if not any(s[k] for k in ('heads', 'tags', 'releases')):
        raise ValueError('至少跟踪分支、标签或发布中的一种')
    return s


@contextmanager
def _db():
    p = Path(S.HOME) / 'Data' / 'watch.sqlite3'
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p, timeout=12)
    c.row_factory = sqlite3.Row
    try:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY,v TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS changes (
                id TEXT PRIMARY KEY, repo TEXT NOT NULL, stamp INTEGER NOT NULL,
                seen INTEGER DEFAULT 0, adopted INTEGER DEFAULT 0, impact INTEGER,
                data TEXT NOT NULL, signature TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS change_repo ON changes(repo, stamp DESC);
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY, repo TEXT, stamp INTEGER, source TEXT,
                status TEXT, detail TEXT);
        """)
        with c:
            yield c
    finally:
        c.close()


def _get(c, k, default=None):
    row = c.execute('SELECT v FROM cache WHERE k=?', (k,)).fetchone()
    return json.loads(row[0]) if row else default


def _put(c, k, v):
    c.execute('INSERT OR REPLACE INTO cache VALUES (?,?)', (k, _json(v)))


class MonitorError(Exception):
    def __init__(self, message, code='失败', retry=0):
        super().__init__(message)
        self.code, self.retry = code, retry


class _NoFollow(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(url, token='', etag='', limit=8_000_000):
    if not (url.startswith(GITHUB + '/') or url.startswith(EPMC + '/')):
        raise MonitorError('接口地址无效')
    headers = {'User-Agent': 'AlgorithmExpert-watch/1', 'Accept': 'application/json'}
    if url.startswith(GITHUB + '/'):
        headers['Accept'] = 'application/vnd.github+json'
        if token:
            headers['Authorization'] = 'Bearer ' + token
    if etag:
        headers['If-None-Match'] = etag
    try:
        with build_opener(_NoFollow()).open(Request(url, headers=headers), timeout=15) as resp:
            raw = resp.read(limit + 1)
            if len(raw) > limit:
                raise MonitorError('响应过大，请按更短区间复核', '不完整')
            return json.loads(raw), resp.headers
    except HTTPError as e:
        with e:
            if e.code == 304:
                return None, e.headers
            retry = e.headers.get('Retry-After', '')
            if e.code == 429 or (e.code == 403 and (e.headers.get('X-RateLimit-Remaining') == '0' or retry)):
                reset = e.headers.get('X-RateLimit-Reset', '')
                until = time.time() + (int(retry) if retry.isdigit() else 60)
                if reset.isdigit():
                    until = max(until, int(reset))
                raise MonitorError('请求限流，稍后重试', '限流', int(until)) from None
            if 300 <= e.code < 400:
                raise MonitorError('仓库或资源已迁移，请重新核对链接', '仓库迁移') from None
            if e.code in (401, 403, 404):
                raise MonitorError('未找到资源或无访问权限，请检查地址和只读授权', '权限或地址') from None
            raise MonitorError('远端返回 HTTP ' + str(e.code)) from None
    except (socket.timeout, URLError, OSError, ValueError):
        raise MonitorError('网络不可达、连接超时或响应无效', '网络失败') from None


def _api(path, **kwargs):
    return _fetch(GITHUB + path, token=getattr(LOCAL, 'token', ''), **kwargs)


def _sha(value):
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise MonitorError('未取得有效提交标识', '不完整')
    return value


def _branch(ref):
    if not ref or len(ref) > 220 or '..' in ref or ref.startswith('/') or re.search(r'[\x00-\x20\\?#]', ref):
        raise MonitorError('分支名无效')
    return quote(ref, safe='')


def _head(root, ref, old, since):
    url = root + '/branches/' + _branch(ref)
    raw, headers = _api(url, etag=old.get('etag', '') if old else '')
    if raw is None:
        if not old:
            raise MonitorError('无分支基线', '不完整')
        return old, []
    head = _sha(raw['commit']['sha'])
    state = {'head': head, 'etag': headers.get('ETag', '')}
    if old:
        base = old['head']
    elif since:
        q = urlencode(dict(sha=ref, until=since, per_page=1))
        commits, _ = _api(root + '/commits?' + q)
        if not commits:
            info = _clip(raw['commit'].get('commit', {}).get('message'))
            return state, [dict(kind='分支', ref=ref, base='', head=head, impact=True,
                                detail='回看起点没有更早的提交，仅记录当前分支头', commits=[info], files=[], partial=True)]
        base = _sha(commits[0]['sha'])
    else:
        return state, []
    if head == base:
        return state, []
    delta = _compare(root, base, head)
    delta.update(kind='分支', ref=ref, base=base, head=head)
    return state, [delta]


def _compare(root, base, head, patches=False):
    url = root + '/compare/' + _sha(base) + '...' + _sha(head)
    r, _ = _api(url + '?per_page=100&page=1')
    if not isinstance(r.get('files'), list) or not isinstance(r.get('commits'),list):
        raise MonitorError('接口未提供完整差异字段，请直接核对仓库', '不完整')
    files, commits = r['files'], r['commits']
    status = r.get('status')
    count = int(r.get('total_commits', len(commits)))
    if patches:
        return [{'file': _clip(f['filename'], 300), 'patch': _redact(_clip(f.get('patch'), 1800))}
                for f in files if f.get('patch') and not _SENSITIVE.search(f['filename'])][:6]
    names = [_clip(f['filename'], 360) for f in files]
    names += [_clip(f.get('previous_filename'), 360) for f in files if f.get('previous_filename')]
    notes = [_clip(t['commit'].get('message'), 360) for t in commits]
    divergent = status not in ('ahead', 'identical')
    partial = len(files) >= 300 or len(commits) < count
    impact = divergent or partial or any(_RISK.search(n) and not _DOC.search(n) for n in names)
    if not names or not all(_DOC.search(n) for n in names):
        impact = impact or any(_RISK.search(msg) for msg in notes)
    detail = f'{count} 次提交 · ' + ('至少 ' if len(files)>=300 else '') + f'{len(files)} 个文件'
    if divergent:
        detail = '历史改写或分叉 · ' + detail
    if partial:
        detail += ' · 差异未完整读取'
    return dict(commits=notes, files=names, count=count, detail=detail, impact=impact,
                partial=partial, diverged=divergent)


def _listing(root, kind, old, since):
    items, out, pages, first_etag = {}, [], 0, ''
    for page in range(1, 11):
        data, headers = _api(f'{root}/{kind}?per_page=100&page={page}', etag=old.get('etag','') if old and page==1 else '')
        if data is None:
            if not old:
                raise MonitorError('缺少列表基线','不完整')
            return old, []
        if not isinstance(data, list):
            raise MonitorError('列表格式无效', '不完整')
        pages = page
        if page == 1:
            first_etag = headers.get('ETag', '')
        for item in data:
            if kind == 'tags':
                name = _clip(item['name'], 250)
                items[name] = _sha(item['commit']['sha'])
            else:
                name = str(item['id'])
                items[name] = dict(tag=_clip(item['tag_name'], 250), date=_clip(item.get('published_at')),
                                   edited=_clip(item.get('updated_at')), preview=bool(item.get('prerelease')))
                prior = (old or {}).get('items', {})
                isnew = name not in prior
                if ((old and prior.get(name) != items[name]) or
                        (not old and since and items[name]['date'] >= since)):
                    v = items[name]
                    out.append(dict(kind='发布', ref=v['tag'], detail=('新发布' if isnew else '发布说明变更') +
                                    (' · 预发布' if v['preview'] else '') + ' · ' + v['date'][:10],
                                    release=name, impact=True, edited=v['edited'],
                                    commits=[_clip(item.get('body'), 2000)], files=[]))
        if 'rel="next"' not in headers.get('Link',''):
            break
    else:
        raise MonitorError('标签或发布超过 1000 项，列表不完整，保留基线', '不完整')
    prior = (old or {}).get('items', {})
    if old:
        if kind == 'tags':
            for name, sha in items.items():
                if sha != prior.get(name):
                    out.append(dict(kind='标签', ref=name, base=prior.get(name, ''), head=sha, impact=True,
                                    detail='标签移动' if name in prior else '新增标签', commits=[], files=[]))
        for key in prior.keys()-items.keys():
            out.append(dict(kind='标签' if kind=='tags' else '发布',
                            ref=key if kind=='tags' else prior[key]['tag'], impact=True,
                            detail='已移除，需复核', commits=[], files=[]))
    return dict(items=items,etag=first_etag if pages==1 else ''),out


def _links(doc):
    grouped = {}
    invalid = []
    for n in doc.get('nodes', []):
        if n.get('deleted') or n.get('gone'):
            continue
        for r in n.get('repos', []):
            if isinstance(r, str):
                r = {'url': r}
            name = slug(r.get('url'))
            if not name:
                if r.get('url'):
                    invalid.append({'node': n['id'], 'name': n['name']})
                continue
            item = grouped.setdefault(name, [])
            branch = _clip(r.get('branch'),220)
            path = _clip(r.get('path'),500).replace('\\','/').strip('/')
            link = {'node':n['id'], 'title':n['name'], 'topics':n.get('topics',[]),
                    'branch':branch, 'path':path,'team':n.get('team','')}
            if link not in item:
                item.append(link)
    return grouped, invalid


def _matches(links, data, default):
    result = []
    for link in links:
        if data['kind']=='分支':
            if (link['branch'] or default) != data['ref']:
                continue
            path = link['path']
            if path and not data.get('partial') and not data.get('diverged'):
                if not any(f==path or f.startswith(path+'/') for f in data.get('files', [])):
                    continue
        if link['node'] not in result:
            result.append(link['node'])
    return result


def _event_url(name, d):
    url = 'https://github.com/' + name
    if d['kind']=='默认分支':
        return url+'/branches'
    if d['kind']=='分支' and d.get('base'):
        return url+'/compare/'+d['base']+'...'+d['head']
    if d.get('head'):
        return url+'/commit/'+d['head']
    if d['kind']=='发布':
        return url+'/releases/tag/'+quote(d['ref'],safe='')
    return url+'/tags'


def _track(c, name, d, now):
    signature = _json([d.get(k) for k in ('kind','ref','base','head','release','edited','detail')])
    row = c.execute('SELECT signature FROM changes WHERE repo=? ORDER BY rowid DESC LIMIT 1000', (name,))
    # Consecutive re-reads of a truncated range or a retry must not duplicate it.
    if d.get('partial') and any(r[0]==signature for r in row):
        return False
    c.execute('INSERT INTO changes(id,repo,stamp,impact,data,signature) VALUES (?,?,?,?,?,?)',
              (uuid.uuid4().hex,name,now,int(d.get('impact',True)),_json(d),signature))
    return True


def _status(c, repo, at, status, detail, source, **other):
    state = _get(c,'last:'+repo,{})
    state.update(at=at, status=status, detail=detail, **other)
    _put(c,'last:'+repo,state)
    c.execute('INSERT INTO checks(repo,stamp,source,status,detail) VALUES(?,?,?,?,?)',
              (repo,at,source,status,detail))
    c.execute('DELETE FROM checks WHERE id <= (SELECT max(id)-3000 FROM checks)')
    return state


def _meta(root, original, cached):
    meta, headers = _api(root,etag=cached.get('etag',''))
    if meta is None:
        if not cached:
            raise MonitorError('缺少仓库基线','不完整')
        return cached
    if not meta.get('id') or not meta.get('default_branch') or 'private' not in meta:
        raise MonitorError('仓库信息不完整','不完整')
    if slug(meta['full_name']) != original:
        raise MonitorError('仓库已迁移至 '+ _clip(meta['full_name']), '仓库迁移')
    if cached and cached['id']!=meta['id']:
        raise MonitorError('同名仓库标识已改变，请核实后重设基线','身份变化')
    return dict(id=meta['id'], private=bool(meta['private']), default=meta['default_branch'],
                archived=bool(meta.get('archived')), etag=headers.get('ETag',''))


def _label(exc):
    if isinstance(exc, MonitorError):
        return exc
    return MonitorError('响应格式不完整或无法读取，请检查配置并重试','不完整')


def _one(name, links, cfg, source='手动', since=''):
    now, root = int(time.time()), '/repos/'+name
    errors, new, impact, initialized, offpath = [], 0, 0, 0, 0
    rewritten = False
    with _db() as c:
        cache = _get(c, 'meta:'+name,{})
        last = _get(c,'last:'+name,{})
        delay = last.get('delay',0)
        if delay > now:
            return _status(c,name,now,'限流','稍后重试',source,delay=delay,new=0,impact=0)
    try:
        LOCAL.token = S.secret('watch:'+name, '')
        if cache.get('private') and not LOCAL.token:
            raise MonitorError('私有仓库需重新授权','权限或地址')
        meta = _meta(root, name, cache)
        with _db() as c:
            following = list(dict.fromkeys(l['node'] for l in links if not l['branch']))
            if cfg['heads'] and following and cache and cache.get('default') != meta['default']:
                d = dict(kind='默认分支', ref=meta['default'], impact=True, commits=[], files=[],
                         detail='默认分支已切换 · '+cache['default']+' → '+meta['default'],
                         nodes=following, private=meta['private'] or cache['private'])
                d['url'] = _event_url(name,d)
                if _track(c,name,d,now):
                    new += 1
                    impact += 1
            _put(c,'meta:'+name,meta)
        default = meta['default']
        queues = []
        if cfg['heads']:
            refs = sorted(set(link['branch'] or default for link in links))
            queues.extend(('branch',ref) for ref in refs)
        queues.extend((k,'') for k in ('tags','releases') if cfg[k])
        for kind, ref in queues:
            key = 'cursor:'+name+':'+kind+':'+ref
            with _db() as c:
                old = _get(c,key)
            try:
                if kind=='branch':
                    state, events = _head(root,ref,old,since)
                else:
                    state, events = _listing(root,kind,old,since)
                incomplete = False
                with _db() as c:
                    for d in events:
                        ids = _matches(links,d,default)
                        if d.get('partial') and d.get('base'):
                            incomplete = True
                        if not ids:
                            offpath += 1
                            continue
                        if d.get('diverged'):
                            rewritten = True
                        d.update(url=_event_url(name,d),nodes=ids,private=meta['private'])
                        if _track(c,name,d,now):
                            new += 1
                            impact += int(d.get('impact',True))
                    if incomplete:
                        _put(c,'pending:'+key,state)
                        errors.append(MonitorError(ref+' 的差异未完整读取，已保留原基线', '不完整'))
                    else:
                        _put(c,key,state)
                        c.execute('DELETE FROM cache WHERE k=?',('pending:'+key,))
                        initialized += int(old is None)
            except Exception as exc:
                failure = _label(exc)
                errors.append(failure)
                if failure.retry or failure.code=='网络失败':
                    break
    except Exception as exc:
        errors.append(_label(exc))
    finally:
        LOCAL.token = ''
    status = '有更新' if new else '已建基线' if initialized else '无变化'
    summary = []
    if new:
        summary.append(f'新增 {new} 项')
    if initialized:
        summary.append(f'建立 {initialized} 组基线')
    if offpath:
        summary.append('目录外变化已忽略')
    if rewritten:
        status = '历史改写'
        summary.append('历史改写或分叉，请在收录前核实提交区间')
    if errors:
        status = errors[0].code
        summary.extend(dict.fromkeys(str(e) for e in errors))
    if not summary:
        summary.append('所选来源未变动')
    item = dict(new=new,impact=impact,delay=max([e.retry for e in errors] or [0]))
    if not errors:
        item['success'] = now
    with _db() as c:
        return _status(c,name,now,status,' · '.join(summary),source,**item)


def _plan_repos(groups, cfg):
    if cfg['scope']=='repos':
        return [k for k in groups if k in cfg['repos']]
    if cfg['scope']=='topics':
        allowed = set(cfg['topics'])
        return [k for k in groups if any(allowed.intersection(x['topics']) for x in groups[k])]
    return list(groups)


def _batch(names, groups, cfg, source, since):
    updated, errors = 0, 0
    for name in names:
        if STOP.is_set():
            break
        with LOCK:
            _TASK['current'] = name
        state = _one(name,groups[name],cfg,source,since)
        updated += state['impact' if cfg['impactOnly'] else 'new']
        errors += state['status'] not in ('已建基线','有更新','无变化','历史改写')
        with LOCK:
            _TASK['done'] += 1
        if len(names)>1:
            STOP.wait(.25)
    if source=='定时':
        with _db() as c:
            stamp = int(time.time())
            _put(c,'lastRun',stamp)
            if not errors and names:
                _put(c,'success',stamp)
            if errors and cfg['resume'] and source=='定时':
                # A single coalesced retry for network failures during a scheduled run.
                retry = [n for n in names if _get(c,'last:'+n,{}).get('status')=='网络失败']
                if retry:
                    _put(c,'retry',dict(at=stamp+300,names=retry))
    if (updated or errors) and not _quiet(cfg,time.time()):
        S.notify(f'仓库检查完成 · 新动向 {updated} 项，未完成 {errors} 个仓库')


def _launch(names, groups, cfg, source='手动', since=''):
    if not names:
        raise ValueError('当前范围内没有可检查的 GitHub 仓库')
    if not RUN.acquire(blocking=False):
        raise ValueError('已有仓库检查正在进行')
    with LOCK:
        _TASK.clear()
        _TASK.update(current='', done=0, total=len(names), source=source, error='')
    def run():
        try:
            _batch(names,groups,cfg,source,since)
        except Exception:
            with LOCK:
                _TASK['error']='未完成检查，请查看仓库和本机存储状态'
        finally:
            with LOCK:
                _TASK['current']=''
            RUN.release()
    t=threading.Thread(target=run,name='watch-check',daemon=True)
    try:
        t.start()
    except Exception:
        RUN.release()
        raise
    return {'total':len(names)}


def _poll(now):
    if RUN.locked():
        return
    with LOCK, _db() as c:
        cfg = _get(c,'settings',DEFAULTS)
        if not cfg['enabled'] or not cfg['primary']:
            return
        due = _get(c,'next',0)
        retry = _get(c,'retry',{})
        if due>now and (not retry or now<retry['at']):
            return
        groups,_ = _links(S.load()['doc'])
        names = _plan_repos(groups,cfg)
        if due<=now:
            if due and now-due>150 and not cfg['resume']:
                names=[]
            _put(c,'next',int(_next(cfg,now)))
            _put(c,'retry',{})
            if names:
                _launch(names,groups,cfg,'定时')
        else:
            _put(c,'retry',{})
            names=[n for n in names if n in retry['names']]
            if names and cfg['resume']:
                _launch(names,groups,cfg,'补查')


def start():
    global _THREAD
    with LOCK:
        if _THREAD and _THREAD.is_alive():
            return
        STOP.clear()
        def loop():
            while not STOP.wait(12):
                try:
                    _poll(int(time.time()))
                except Exception:
                    # Do not terminate a long-running desktop application for one bad schedule.
                    with LOCK:
                        _TASK['error']='计划检查遇到问题，请复核设置'
        _THREAD=threading.Thread(target=loop,daemon=True,name='watch-schedule')
        _THREAD.start()


def _row(r):
    d = json.loads(r['data'])
    d.update(id=r['id'],repo=r['repo'],at=_stamp(r['stamp']).isoformat(timespec='seconds'),
             seen=bool(r['seen']),adopted=bool(r['adopted']))
    return d


def _sources(groups):
    return {repo:{x['node']:set(x['topics']) for x in links} for repo,links in groups.items()}


def _badge(c,groups,cfg):
    links=_sources(groups)
    unread,topics,repos=0,{},{}
    for byid in links.values():
        for t in set().union(*byid.values()):
            repos[t]=repos.get(t,0)+1
    query = 'SELECT * FROM changes WHERE seen=0' + (' AND impact=1' if cfg['impactOnly'] else '')
    for r in c.execute(query):
        if r['repo'] not in links:
            continue
        evt = json.loads(r['data'])
        unread+=1
        for t in set().union(*(links[r['repo']].get(i,set()) for i in evt['nodes'])):
            topics[t]=topics.get(t,0)+1
    return dict(unread=unread,topics=topics,repos=repos,running=RUN.locked(),
                notify=cfg['notify'],quiet=_quiet(cfg,time.time()))


def _mobile(c,groups,topics):
    allowed=set(topics)
    if not allowed:
        return []
    links=_sources(groups)
    result=[]
    for r in c.execute('SELECT * FROM changes ORDER BY rowid DESC LIMIT 1500'):
        if r['repo'] not in links:
            continue
        d = _row(r)
        if d['private'] or _get(c,'meta:'+r['repo'],{}).get('private',True):
            continue
        if not any(allowed.intersection(links[r['repo']].get(i,set())) for i in d['nodes']):
            continue
        result.append({k:d[k] for k in ('id','repo','at','kind','ref','detail','url','seen','adopted')})
        if len(result)>=50:
            break
    return result


def _events(c,names,offset=0,limit=35,unread=False):
    if not names:
        return []
    q = 'SELECT * FROM changes WHERE repo IN ('+','.join('?' for _ in names)+') '
    if unread:
        q += ' AND seen=0 '
    return [_row(r) for r in c.execute(q+' ORDER BY rowid DESC LIMIT ? OFFSET ?',
                                       (*names,limit,offset))]


def _summary(c,groups,invalid,cfg):
    repos=[]
    for name, links in groups.items():
        meta = _get(c,'meta:'+name,{})
        last = _get(c,'last:'+name,{})
        n, cnt = c.execute('SELECT count(*),sum(1-seen) FROM changes WHERE repo=?',(name,)).fetchone()
        pending = any(_get(c,'pending:cursor:'+name+':branch:'+(l['branch'] or meta.get('default',''))) for l in links)
        repos.append(dict(repo=name,links=links,last=last,meta=meta,events=n,unread=cnt or 0,pending=pending,
                          auth=bool(_get(c,'auth:'+name))))
    presets = {r['k'][5:]:json.loads(r['v']) for r in c.execute("SELECT k,v FROM cache WHERE k LIKE 'find:%'")}
    return dict(repos=repos,invalid=invalid,settings=cfg,presets=presets,task=dict(_TASK),running=RUN.locked(),
                next=_get(c,'next'),lastRun=_get(c,'lastRun'),success=_get(c,'success'),retry=_get(c,'retry'),
                badge=_badge(c,groups,cfg))


def _preview(c,groups,ids,allow,patch):
    if not 1<=len(ids)<=20:
        raise ValueError('请每次选择 1 至 20 条更新')
    result = []
    for key in dict.fromkeys(ids):
        row = c.execute('SELECT * FROM changes WHERE id=?',(key,)).fetchone()
        if not row or row['repo'] not in groups:
            raise ValueError('关联已改变，请刷新')
        d = _row(row)
        if (d['private'] or _get(c,'meta:'+d['repo'],{}).get('private',True)) and not allow:
            raise ValueError('包含私有内容，默认不发送。可在本次预览时单独允许')
        v = {k:d[k] for k in ('repo','kind','ref','base','head','url','detail','partial','diverged') if k in d}
        v['commits'] = [_redact(t) for t in d['commits'][:10]]
        v['files'] = [t for t in d['files'] if not _SENSITIVE.search(t)][:40]
        if len(v['files'])!=len(d['files']) or len(v['commits'])!=len(d['commits']):
            v['摘要说明']='部分路径或提交已省略'
        if patch and v.get('kind')=='分支' and v.get('base'):
            try:
                LOCAL.token = S.secret('watch:'+d['repo'],'')
                v['diff摘要'] = _compare('/repos/'+d['repo'],d['base'],d['head'],patches=True)
                v['diff说明']='最多 6 个文件，每份 1800 字，未包含全部差异'
            except MonitorError as e:
                raise ValueError(str(e)) from None
            finally:
                LOCAL.token=''
        result.append(v)
    return result


def _find(kind, q, exclude):
    if not q or len(q)>220:
        raise ValueError('请将查询限制在 220 字以内')
    result=[]
    if kind=='local':
        for row in S.literature(q):
            result.append(dict(name=row.get('title') or row.get('zh_title'),doi=row.get('doi',''),
                               description=row.get('zh_title',''),paperId=str(row['id']),kind='文献大王'))
    elif kind in ('github','forks'):
        if kind=='forks':
            repo=slug(q)
            if not repo:
                raise ValueError('请填入要查看分叉的 GitHub 仓库地址')
            data,_=_api('/repos/'+repo+'/forks?per_page=25&sort=newest')
        else:
            response,_=_api('/search/repositories?'+urlencode(dict(q=q,sort='updated',per_page=25)))
            data=response['items']
        for item in data:
            if item.get('private'):
                continue
            repo=slug(item['full_name'])
            if repo:
                result.append(dict(name=item['full_name'],repo='https://github.com/'+repo,
                                   url='https://github.com/'+repo,kind='GitHub 分叉' if kind=='forks' else 'GitHub 仓库',
                                   description=_clip(item.get('description'),280)))
    elif kind in ('paper','preprint','cited'):
        if kind=='cited':
            if not q.isdigit() or len(q)>12:
                raise ValueError('引用发现需要原论文 PMID 数字编号')
            data,_=_fetch(EPMC+'/MED/'+q+'/citations?format=json&pageSize=25')
            hits=data.get('citationList',{}).get('citation',[])
        else:
            query='('+q+')'+(' AND SRC:PPR' if kind=='preprint' else '')
            data,_=_fetch(EPMC+'/search?'+urlencode(dict(query=query,format='json',pageSize=25,resultType='lite')))
            hits=data.get('resultList',{}).get('result',[])
        for hit in hits:
            doi=_clip(hit.get('doi'),220)
            url='https://europepmc.org/article/'+quote(str(hit.get('source','MED')),safe='')+'/'+quote(str(hit.get('id','')),safe='')
            result.append(dict(name=_clip(hit.get('title'),600),kind='预印本' if hit.get('source')=='PPR' else '待查方法',
                               description=_clip(str(hit.get('pubYear',''))+' '+str(hit.get('authorString','')),270),
                               url=url,doi=doi))
    else:
        raise ValueError('未知发现来源')
    excluded=[x.strip().casefold() for x in re.split(r'[,，\n]+',exclude) if x.strip()]
    return [r for r in result if r.get('name') and not any(t in (r['name']+' '+r['description']).casefold() for t in excluded)]


def dispatch(x):
    op=x['op'].removeprefix('watch.')
    if op=='discover':
        try:
            return _find(x.get('kind'),str(x.get('q') or '').strip(),str(x.get('exclude') or ''))
        except MonitorError as exc:
            raise ValueError(str(exc)) from None
        except (KeyError,TypeError,AttributeError):
            raise ValueError('发现服务暂时没有返回可识别的记录') from None
    if op=='progress':
        with LOCK:
            return dict(_TASK,running=RUN.locked())
    if op=='preset':
        topic = x.get('topic')
        if not any(t['id']==topic for t in S.load()['doc']['topics']):
            raise ValueError('请先选择有效的研究目标')
        if len(str(x.get('q','')))>220 or len(str(x.get('omit','')))>1000:
            raise ValueError('检索词限 220 字，排除词限 1000 字')
        preset = dict(q=_clip(x.get('q'),220),omit=_clip(x.get('omit'),1000),
                      external=x.get('external') is True,methods=x.get('methods') is True)
        with _db() as c:
            _put(c,'find:'+topic,preset)
        return preset
    groups,invalid=_links(S.load()['doc'])
    name=slug(x.get('repo'))
    at=int(time.time())
    if op=='settings':
        cfg=_settings(x['settings'])
        with LOCK,_db() as c:
            _put(c,'settings',cfg)
            _put(c,'retry',{})
            _put(c,'next', int(_next(cfg,at)) if cfg['enabled'] and cfg['primary'] else None)
        return True
    with _db() as c:
        cfg=_get(c,'settings',DEFAULTS)
        if op=='badge':
            return _badge(c,groups,cfg)
        if op=='mobile':
            return _mobile(c,groups,x.get('topics') or [])
        if op=='state':
            return _summary(c,groups,invalid,cfg)
        if op=='logs':
            limit=max(1,min(500,int(x.get('limit',120))))
            return [dict(r) for r in c.execute('SELECT * FROM checks ORDER BY id DESC LIMIT ?',(limit,))]
        if op=='auth':
            return [r['k'][5:] for r in c.execute("SELECT k FROM cache WHERE k LIKE 'auth:%' AND v='true'")]
        if op=='token':
            token=str(x.get('token','')).strip()
            if not name or (token and name not in groups) or not re.fullmatch(r'[A-Za-z0-9_-]{0,500}',token):
                raise ValueError('请检查仓库和令牌')
            if RUN.locked():
                raise ValueError('请等检查结束后再变更授权')
            S.setsecret('watch:'+name,token)
            _put(c,'auth:'+name,bool(token))
            return True
        if op=='start':
            names=list(dict.fromkeys(slug(n) for n in x.get('repos',[])))
            if any(n not in groups for n in names):
                raise ValueError('有仓库已不在图中，请刷新后重试')
            days=int(x.get('days',0))
            if not 0<=days<=3650:
                raise ValueError('回看范围应在 0 至 3650 天之间')
            since=(datetime.now(timezone.utc)-timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ') if days else ''
            return _launch(names,groups,cfg,'手动',since)
        if op=='events':
            names=[n for n in x.get('repos',[]) if n in groups]
            return _events(c,names,max(0,int(x.get('offset',0))),max(1,min(50,int(x.get('limit',30)))),bool(x.get('unread')))
        if op=='mark':
            query='UPDATE changes SET seen=1'+(', adopted=1' if x.get('adopt') else '')+' WHERE id=?'
            for key in x['ids']:
                c.execute(query,(key,))
            return True
        if op=='preview':
            return _preview(c,groups,x.get('ids') or [],bool(x.get('allow')),bool(x.get('patch')))
        if op=='reset':
            if RUN.locked() or name not in groups or x.get('confirm')!=name:
                raise ValueError('请在空闲时确认重建基线')
            for prefix in ('meta:'+name, 'last:'+name):
                c.execute('DELETE FROM cache WHERE k=?',(prefix,))
            for prefix in ('cursor:'+name+':','pending:cursor:'+name+':'):
                c.execute('DELETE FROM cache WHERE substr(k,1,?)=?',(len(prefix),prefix))
            return True
        if op=='skip':
            if RUN.locked() or name not in groups or x.get('confirm')!=name:
                raise ValueError('请在空闲时确认跳过缺口')
            prefix='pending:cursor:'+name+':branch:'
            rows=c.execute('SELECT k,v FROM cache WHERE substr(k,1,?)=?',(len(prefix),prefix)).fetchall()
            for r in rows:
                key=r['k']
                _put(c,key.removeprefix('pending:'),json.loads(r['v']))
                c.execute('DELETE FROM cache WHERE k=?',(key,))
            return _status(c,name,at,'保留缺口','手动跳过未读全的差异，原始记录仍可核对','手动')
    raise ValueError('未知仓库操作')

