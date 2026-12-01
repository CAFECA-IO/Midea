/* 製作後台 · 管理智能體（設計稿第七列）：總覽、智能體、工作流、需要你、作品、資源、新增智能體。
   只有管理者使用；創作者自動轉到 /studio/board（原本的製作看板）。 */
(function () {
  var React = window.React, ReactDOM = window.ReactDOM, h = React.createElement, M = window.Midea;
  var HDR = { 'X-Midea': '1', 'Content-Type': 'application/json' };

  function api(path, opt) {
    opt = opt || {};
    return fetch('/studio' + path, { method: opt.method || 'GET', headers: HDR, body: opt.body ? JSON.stringify(opt.body) : undefined, credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 401) { location.href = '/?signin=studio'; throw new Error('請先登入'); }
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.detail || j.error || ('錯誤 ' + r.status));
          return j;
        });
      });
  }
  function toast(t) {
    var el = document.createElement('div'); el.className = 'toast'; el.setAttribute('role', 'status'); el.textContent = t;
    document.body.appendChild(el); setTimeout(function () { el.remove(); }, 3200);
  }
  function useHash() {
    var _h = React.useState(location.hash.slice(1) || '/'), hs = _h[0], set = _h[1];
    React.useEffect(function () { function f() { set(location.hash.slice(1) || '/'); window.scrollTo(0, 0); } window.addEventListener('hashchange', f); return function () { window.removeEventListener('hashchange', f); }; }, []);
    return hs;
  }
  function useMobile() {
    var q = window.matchMedia('(max-width: 899px)');
    var _m = React.useState(q.matches), m = _m[0], set = _m[1];
    React.useEffect(function () { function f() { set(q.matches); } q.addEventListener('change', f); return function () { q.removeEventListener('change', f); }; }, []);
    return m;
  }
  function usePoll(path, ms, deps) {
    var _d = React.useState(null), d = _d[0], set = _d[1];
    var _e = React.useState(null), err = _e[0], setErr = _e[1];
    var load = React.useCallback(function () { return api(path).then(function (j) { set(j); setErr(null); }).catch(function (e) { setErr(e.message); }); }, [path]);
    React.useEffect(function () {
      load(); if (!ms) return;
      var t = setInterval(function () { if (!document.hidden) load(); }, ms);
      return function () { clearInterval(t); };
    }, [path].concat(deps || []));
    return [d, load, err];
  }
  function ask(title, body, value) {
    var v = window.prompt(title + (body ? '\n' + body : ''), value || '');
    return v === null ? null : v.trim();
  }

  function TimeSelect(p) {
    var opts = []; for (var i = 0; i < 48; i++) opts.push(('0' + Math.floor(i / 2)).slice(-2) + ':' + (i % 2 ? '30' : '00'));
    if (p.value && opts.indexOf(p.value) < 0) { opts.push(p.value); opts.sort(); }
    return h('select', { className: 'md-input', value: p.value, onChange: function (e) { p.onChange(e.target.value); } }, opts.map(function (t) { return h('option', { key: t, value: t }, t); }));
  }

  var NAV = [['/', '總覽', 'home'], ['/agents', '智能體', 'grid'], ['/flow', '工作流', 'flow'], ['/inbox', '需要你', 'inbox'],
    ['/works', '作品', 'film'], ['/resources', '資源', 'chip']];
  var MNAV = [['/', '總覽', 'home'], ['/inbox', '需要你', 'inbox'], ['/agents', '團隊', 'grid'], ['/works', '作品', 'film']];
  var ICON = {};

  /* ------------------------------------------------------------ shell */
  function Shell(p) {
    var mobile = useMobile(), route = p.route, ov = p.ov;
    var badge = ov ? ov.inbox.length : 0;
    var active = function (r) { return r === '/' ? route === '/' : route.indexOf(r) === 0; };
    var team = ov ? ov.agents : [];
    return h('div', { className: 'cs' },
      mobile ? null : h('aside', { className: 'cs-side' },
        h('div', { className: 'cs-logo' }, h(M.Logo, { mark: true, size: 24, href: '#/' }), h('b', null, 'Studio')),
        h('nav', { className: 'cs-nav', 'aria-label': '後台' }, NAV.map(function (n) {
          return h('a', { key: n[0], href: '#' + n[0], className: active(n[0]) ? 'is-on' : '', 'aria-current': active(n[0]) ? 'page' : undefined },
            h(M.Icon, { name: n[2], size: 18 }), n[1], n[0] === '/inbox' && badge ? h('span', { className: 'cs-badge' }, badge) : null);
        })),
        h('div', { className: 'cs-team' }, h('span', { className: 'cs-team-h' }, '團隊 · ' + team.length + ' 位智能體'),
          team.map(function (a) {
            return h('a', { key: a.key, href: '#/agents/' + a.key, className: 'cs-team-a' }, h(M.AgentGlyph, { icon: a.icon, size: 22, tone: a.state }), h('span', null, a.name),
              h('i', { className: 'cs-dot is-' + a.state, title: a.state_label }));
          })),
        h('div', { className: 'cs-me' }, h('a', { href: '/studio/board', className: 'cs-link' }, '原本的製作看板'), h('a', { href: '/', className: 'cs-link' }, '公開網站'),
          p.me ? h('span', { className: 'md-meta' }, (p.me.name || '') + ' · 管理者') : null)),
      h('main', { id: 'main', className: 'cs-main' }, p.children),
      mobile ? h('nav', { className: 'cs-tabs', 'aria-label': '後台' }, MNAV.map(function (n) {
        return h('a', { key: n[0], href: '#' + n[0], className: active(n[0]) ? 'is-on' : '' }, h(M.Icon, { name: n[2], size: 22 }), n[1],
          n[0] === '/inbox' && badge ? h('b', { className: 'cs-badge' }, badge) : null);
      })) : null);
  }
  function Top(p) {
    return h('div', { className: 'cs-top' }, p.back ? h('a', { href: p.back, className: 'cs-back', 'aria-label': '返回' }, h(M.Icon, { name: 'back', size: 20 })) : null,
      h('h1', null, p.title), h('span', { className: 'cs-top-r' }, p.right));
  }
  function Card(p) { return h('section', { className: 'cs-card' + (p.className ? ' ' + p.className : ''), 'aria-label': p.label }, p.title ? h('div', { className: 'cs-card-h' }, h('h2', null, p.title), p.right || null) : null, p.children); }

  /* ------------------------------------------------------------ overview */
  function Overview(p) {
    var d = p.ov;
    if (!d) return h(M.Skeleton, { rows: 2 });
    var s = d.summary;
    var stats = [['今天完成', s.done + ' 項', '', '今天跑完的工作'], ['進行中', s.working + ' 位', s.working ? 'amb' : '', d.agents.filter(function (a) { return a.state === 'work'; }).map(function (a) { return a.name; }).join('、') || '—'],
      ['需要你', s.inbox + ' 件', 'wait', s.oldest ? '最久的已等 ' + s.oldest : '目前沒有'], ['受阻', s.blocked.length + ' 位', s.blocked.length ? 'block' : '', s.blocked.join('、') || '—']];
    return h(React.Fragment, null,
      h('div', { className: 'cs-hello' }, h('span', null, h('h1', null, '總覽'), h('span', { className: 'md-meta' }, d.date + ' ' + d.now + ' · ' + d.agents.length + ' 位智能體，' + s.working + ' 位工作中' + (s.blocked.length ? '，' + s.blocked.length + ' 位受阻' : ''))),
        h('span', { className: 'cs-top-r' }, h(M.Button, { variant: 'primary', icon: 'plus', href: '#/new' }, '新增智能體'))),
      h('div', { className: 'cs-stats' }, stats.map(function (x) {
        return h('div', { key: x[0], className: 'cs-stat is-' + x[2] }, h('span', null, x[0]), h('b', null, x[1]), h('span', null, x[3]));
      })),
      h('div', { className: 'cs-row2' },
        h(Card, { title: '需要你決定 · ' + d.inbox.length, right: d.inbox.length ? h('a', { href: '#/inbox', className: 'md-meta' }, '全部') : null },
          d.inbox.length ? h('div', { className: 'cs-list' }, d.inbox.slice(0, 5).map(function (it) {
            return h(M.InboxItem, { key: it.id, item: it, icon: ICON[it.agent], href: '#/inbox/' + encodeURIComponent(it.id) });
          })) : h('p', { className: 'md-meta' }, '目前沒有需要你決定的事。')),
        h(Gpu, { gpu: d.gpu })),
      h('div', { className: 'cs-grid' }, d.agents.map(function (a) { return h(M.AgentCard, { key: a.key, agent: a, href: '#/agents/' + a.key }); })),
      h(Card, { title: '今天的工作時間軸', right: h('span', { className: 'md-meta' }, '色塊：執行 · 淺琥珀：等你 · 紅：受阻 · 底色紅：外部行程佔用 GPU') },
        h('div', { className: 'cs-scroll' }, h('div', { style: { minWidth: 720 } }, h(M.AgentTimeline, { lanes: d.timeline.lanes, now: d.timeline.now, foreign: d.timeline.foreign })))));
  }

  function Gpu(p) {
    var g = p.gpu;
    if (!g || !g.available) return h(Card, { title: 'GPU 現在' }, h('p', { className: 'md-meta' }, '這台主機沒有回報 GPU 狀態（nvidia-smi 不可用）。'));
    var segs = (g.services || []).map(function (s) { return { label: s.name, gb: s.gb || 0, tone: 'midea' }; })
      .concat((g.foreign || []).map(function (f) { return { label: '外部 ' + (f.user || '') + ' ' + f.name.split('/').pop(), gb: f.gb, tone: f.gb > 4 ? 'foreign' : 'other' }; }));
    return h(Card, { title: 'GPU 現在', right: h('span', { className: 'md-meta' }, g.used_gb + ' / ' + g.total_gb + ' GB') },
      h(M.GpuBar, { total: g.total_gb, segments: segs }),
      h('ul', { className: 'cs-gpu-list' },
        (g.services || []).map(function (s) { return h('li', { key: s.name }, h('i', { className: 'is-midea' }), 'Midea：' + s.name + (s.model ? '（' + s.model + '）' : ''), h('span', null, (s.gb || 0) + ' GB')); }),
        (g.foreign || []).map(function (f) { return h('li', { key: f.pid }, h('i', { className: f.gb > 4 ? 'is-foreign' : 'is-other' }), '外部行程：' + f.name.split('/').pop() + (f.user ? '（' + f.user + '）' : ''), h('span', null, f.gb + ' GB')); }),
        (g.waiting || []).map(function (w) { return h('li', { key: w.agent }, h('i', { className: 'is-wait' }), '排隊：' + w.name, h('span', null, '等 ' + w.wait)); }),
        !(g.services || []).length && !(g.foreign || []).length ? h('li', null, h('i', null), 'GPU 目前空著', h('span', null, '')) : null),
      (g.foreign || []).some(function (f) { return f.gb > 4; }) ? h('p', { className: 'cs-note is-block' }, 'Midea 不會停掉不是自己啟動的行程。外部行程佔滿 GPU 時，需要 GPU 的智能體會排隊並每 30 分鐘再試。') : null);
  }

  /* ------------------------------------------------------------ agents */
  function Agents(p) {
    var d = p.ov;
    if (!d) return h(M.Skeleton, { rows: 2 });
    return h(React.Fragment, null, h(Top, { title: '智能體 · ' + d.agents.length, right: h(M.Button, { variant: 'primary', icon: 'plus', href: '#/new' }, '新增智能體') }),
      h('div', { className: 'cs-grid' }, d.agents.map(function (a) { return h(M.AgentCard, { key: a.key, agent: a, href: '#/agents/' + a.key }); })));
  }

  function AgentPage(p) {
    var key = p.agentKey;
    var _t = React.useState('work'), tab = _t[0], setTab = _t[1];
    var _x = usePoll('/api/agents/' + key, 6000), d = _x[0], reload = _x[1], err = _x[2];
    if (err && !d) return h(M.EmptyState, { title: '找不到這位智能體', body: err });
    if (!d) return h(M.Skeleton, { rows: 2 });
    var st = d.status, m = d.meta;
    function act(path, body, msg) { return api(path, { method: 'POST', body: body || {} }).then(function () { toast(msg); setTimeout(function () { reload(); p.refresh(); }, 800); }).catch(function (e) { toast(e.message); }); }
    function pause(on) { api('/api/agents/' + key + '/config', { method: 'PUT', body: { paused: on } }).then(function () { toast(on ? '已暫停' : '已恢復'); reload(); p.refresh(); }).catch(function (e) { toast(e.message); }); }
    function assign() {
      var hint = m.type === 'news' ? '一個題目或網址（GitHub、arXiv 也可以）' : m.type === 'research' ? '研究主題或問題' : '一句話描述要做的影片';
      var t = ask('交代一件事給' + st.name, hint); if (!t) return;
      act('/api/agents/' + key + '/assign', { text: t }, '已交代，' + st.name + '開始處理');
    }
    var actions = h(React.Fragment, null,
      m.type !== 'producer' ? h(M.Button, { variant: 'secondary', icon: 'bolt', onClick: function () { act('/api/agents/' + key + '/run', {}, '已要求立即執行'); } }, '立即執行') : null,
      m.pausable ? h(M.Button, { variant: 'secondary', icon: d.config.paused ? 'resume' : 'pause', onClick: function () { pause(!d.config.paused); } }, d.config.paused ? '恢復' : '暫停') : null,
      m.assign ? h(M.Button, { variant: 'primary', icon: 'hand', onClick: assign }, '交代一件事') : null);
    var last = d.runs[0];
    return h(React.Fragment, null,
      h('div', { className: 'cs-ahead' }, h('a', { href: '#/agents', className: 'cs-back', 'aria-label': '返回智能體' }, h(M.Icon, { name: 'back', size: 20 })),
        h(M.AgentGlyph, { icon: m.icon, size: 56, tone: st.state }),
        h('span', { className: 'cs-ahead-id' }, h('span', { className: 'cs-ahead-name' }, h('h1', null, st.name), h(M.AgentStatus, { state: st.state, label: st.state_label })),
          h('span', { className: 'md-meta' }, m.role + ' · ' + d.schedule + ' · 下一次：' + st.next)),
        h('span', { className: 'cs-top-r' }, actions)),
      st.state === 'wait' || st.state === 'block' ? h('p', { className: 'cs-note is-' + st.state }, st.doing, st.state === 'wait' ? h('a', { href: '#/inbox' }, ' 到「需要你」處理') : null) : null,
      h(M.SegmentedTabs, { label: '分頁', value: tab, onChange: setTab, options: [{ value: 'work', label: '工作' }, { value: 'out', label: '產出' }, { value: 'set', label: '設定' }, { value: 'log', label: '紀錄' }] }),
      tab === 'work' ? h('div', { className: 'cs-two' },
        h('div', { className: 'cs-col' },
          h(Card, { title: last ? '這一次執行 · ' + last.when : '還沒有執行紀錄', right: last ? h(M.AgentStatus, { state: last.status === 'running' ? 'work' : last.status === 'done' ? 'done' : 'block', label: last.status === 'running' ? '執行中' : last.status === 'done' ? '完成 · ' + last.minutes + ' 分鐘' : '失敗' }) : null },
            last ? h(M.RunTrace, { steps: last.steps.map(function (s) { return Object.assign({}, s, { time: clock(s.at) }); }) }) : h('p', { className: 'md-meta' }, '排程時間到了或按「立即執行」就會在這裡看到每一步。'),
            last && last.summary ? h('p', { className: 'md-meta' }, last.summary) : null),
          h(Outputs, { d: d })),
        h('div', { className: 'cs-col' }, h(Settings, { d: d, agentKey: key, reload: reload, compact: true }), h(Metrics, { d: d }), h(Events, { d: d }))) : null,
      tab === 'out' ? h(Outputs, { d: d, all: true }) : null,
      tab === 'set' ? h(Settings, { d: d, agentKey: key, reload: reload }) : null,
      tab === 'log' ? h(React.Fragment, null, h(Runs, { d: d }), h(Events, { d: d })) : null);
  }
  function clock(ts) { if (!ts) return ''; var t = new Date(ts * 1000); return ('0' + t.getHours()).slice(-2) + ':' + ('0' + t.getMinutes()).slice(-2); }

  function Outputs(p) {
    var d = p.d, t = d.meta.type, o = d.outputs || [];
    if (!o.length) return h(Card, { title: '產出' }, h('p', { className: 'md-meta' }, '還沒有產出。'));
    if (t === 'news' || t === 'research' || t === 'art') {
      return h(Card, { title: t === 'art' ? '最近的封面' : (t === 'research' ? '研究報告' : '最近的報導') },
        h('div', { className: 'cs-scroll' }, h('table', { className: 'cs-table' }, h('thead', null, h('tr', null, h('th', null, '標題'), h('th', null, '日期'), h('th', null, '模板'), h('th', { className: 'r' }, '字數'), h('th', { className: 'r' }, '來源'), h('th', null, '封面'), h('th', null, '狀態'))),
          h('tbody', null, o.slice(0, p.all ? 30 : 6).map(function (a) {
            return h('tr', { key: a.slug }, h('td', null, a.status === 'live' ? h('a', { href: a.url, target: '_blank', rel: 'noopener' }, a.title) : a.title),
              h('td', null, a.day.slice(5).replace('-', '/')), h('td', null, a.template), h('td', { className: 'r' }, a.chars.toLocaleString()), h('td', { className: 'r' }, a.sources),
              h('td', null, a.cover ? '✓' : '—'), h('td', null, a.status === 'live' ? '已上架' : '等你看過'));
          })))));
    }
    if (t === 'producer') {
      return h(Card, { title: '影片專案' }, h('div', { className: 'cs-scroll' }, h('table', { className: 'cs-table' }, h('thead', null, h('tr', null, h('th', null, '專案'), h('th', null, '管線'), h('th', null, '狀態'), h('th', null, '建立'))),
        h('tbody', null, o.map(function (x) { return h('tr', { key: x.id }, h('td', null, h('a', { href: x.url }, x.title || x.id)), h('td', null, x.pipeline), h('td', null, PSTAT[x.status] || x.status), h('td', null, x.created)); })))));
    }
    if (t === 'picker') {
      return h(Card, { title: '每週選片' }, o.map(function (x) {
        return h('div', { key: x.key, className: 'cs-pick' }, h('b', null, x.week || x.key), (x.picks || []).map(function (pk) { return h('span', { key: pk.pick }, (pk.pick === 'editor' ? '編輯選' : '觀眾選') + '：《' + pk.title + '》' + (pk.note ? ' · ' + pk.note : '')); }),
          x.note ? h('span', { className: 'md-meta' }, x.note) : null);
      }));
    }
    if (t === 'prog') return h(Card, { title: '目前的主題' }, h('ul', { className: 'cs-ul' }, o.map(function (x, i) { return h('li', { key: i }, x.title, h('span', { className: 'md-meta' }, ' · ' + x.meta)); })));
    return h(Card, { title: '最近 7 天' }, h('ul', { className: 'cs-ul' }, o.map(function (x) { return h('li', { key: x.day }, x.day.slice(5).replace('-', '/') + '：' + (t === 'mod' ? '複查 ' + (x.checked || 0) + ' 則' : '回覆 ' + (x.replied || 0) + ' 則')); })));
  }
  var PSTAT = { running: '製作中', awaiting_approval: '等你核准', done: '完成', failed: '失敗', created: '已建立', superseded: '已取代', cancelled: '已取消', qa_failed: '品質檢查未過' };

  function Settings(p) {
    var d = p.d, c = d.config, m = d.meta;
    var _f = React.useState({ autonomy: c.autonomy, instructions: c.instructions || '', time: c.time || { news: '06:00', research: '10:00', picker: '06:30' }[m.type] || '', weekday: c.weekday != null ? c.weekday : 2 }), f = _f[0], setF = _f[1];
    var _b = React.useState(false), busy = _b[0], setBusy = _b[1];
    function save() {
      setBusy(true);
      var body = { autonomy: f.autonomy, instructions: f.instructions };
      if (m.type === 'news' || m.type === 'research' || m.type === 'picker') { if (f.time) body.time = f.time; }
      if (m.type === 'research') body.weekday = Number(f.weekday);
      api('/api/agents/' + p.agentKey + '/config', { method: 'PUT', body: body }).then(function () { toast('已儲存'); p.reload(); }).catch(function (e) { toast(e.message); }).then(function () { setBusy(false); });
    }
    var kv = h('dl', { className: 'cs-kv' },
      h('dt', null, '排程'), h('dd', null, d.schedule),
      h('dt', null, '自主程度'), h('dd', null, h('span', { className: 'cs-pill' }, d.autonomy_options[c.autonomy])),
      h('dt', null, '模型與 GPU'), h('dd', null, m.gpu),
      h('dt', null, '工具'), h('dd', null, (m.tools || []).join(' · ')),
      h('dt', null, '規則'), h('dd', null, h('ul', { className: 'cs-ul' }, (m.rules || []).map(function (r, i) { return h('li', { key: i }, r); }))),
      h('dt', null, '交接'), h('dd', null, (m.handoff || []).join('、')),
      c.instructions ? h('dt', null, '補充指示') : null, c.instructions ? h('dd', null, c.instructions) : null);
    if (p.compact) return h(Card, { title: '工作設定' }, kv);
    var editable = m.type !== 'prog' && m.type !== 'producer';
    return h('div', { className: 'cs-two' },
      h(Card, { title: '目前設定' }, kv),
      h(Card, { title: '調整' },
        h('div', { className: 'cs-field' }, h('b', null, '自主程度'), h('div', { className: 'cs-choice' }, Object.keys(d.autonomy_options).map(function (k) {
          return h('button', { key: k, type: 'button', className: f.autonomy === k ? 'is-on' : '', 'aria-pressed': f.autonomy === k ? 'true' : 'false', disabled: !editable,
            onClick: function () { setF(Object.assign({}, f, { autonomy: k })); } }, h('b', null, d.autonomy_options[k]),
            h('span', null, { propose: '提出計畫，你同意後才動手', approve: '做完放進「需要你」；沒有人反對就照「需要你」的等待時間發布', publish: '直接發布，你可以事後撤回' }[k]));
        }))),
        m.type === 'news' || m.type === 'research' || m.type === 'picker' ? h('div', { className: 'cs-field cs-inline' },
          m.type === 'research' ? h('label', null, h('b', null, '星期'), h('select', { className: 'md-input', value: f.weekday, onChange: function (e) { setF(Object.assign({}, f, { weekday: e.target.value })); } },
            ['一', '二', '三', '四', '五', '六', '日'].map(function (w, i) { return h('option', { key: i, value: i }, '週' + w); }))) : null,
          h('label', null, h('b', null, '時間（台北）'), h(TimeSelect, { value: f.time, onChange: function (v) { setF(Object.assign({}, f, { time: v })); } }))) : null,
        h('div', { className: 'cs-field' }, h('label', { htmlFor: 'ins' }, h('b', null, '補充指示'), h('span', { className: 'md-meta' }, '用平常說話的方式寫，會附在每次工作的指示後面。')),
          h('textarea', { id: 'ins', className: 'md-input', rows: 4, maxLength: 2000, value: f.instructions, disabled: !editable, onChange: function (e) { setF(Object.assign({}, f, { instructions: e.target.value })); } })),
        editable ? h(M.Button, { variant: 'primary', onClick: save, disabled: busy }, busy ? '儲存中' : '儲存') : h('p', { className: 'md-meta' }, m.type === 'producer' ? '製片的每個關卡固定等你核准。' : '節目編排固定自動發布，不能暫停。'),
        m.custom ? h(M.Button, { variant: 'ghost', onClick: function () { if (window.confirm('刪除這位智能體？已寫好的報告會保留。')) api('/api/agents/' + p.agentKey, { method: 'DELETE' }).then(function () { location.hash = '#/agents'; }); } }, '刪除這位智能體') : null));
  }

  function Metrics(p) {
    var x = p.d.metrics || {};
    var cells = [['最近 7 天執行', (x.runs || 0) + ' 次', x.failed ? x.failed + ' 次失敗' : '沒有失敗']];
    if (x.avg_min != null) cells.push(['平均每次', x.avg_min + ' 分鐘', '']);
    if (x.days != null) cells = cells.concat([['準時上架', x.days + ' / 7 天', ''], ['平均字數', (x.avg_chars || 0).toLocaleString(), '每篇 ' + x.avg_sources + ' 個來源'], ['封面', x.covers + ' / ' + x.articles + ' 篇', '']]);
    return h(Card, { title: '表現' }, h('div', { className: 'cs-metrics' }, cells.map(function (c) { return h('div', { key: c[0] }, h('span', null, c[0]), h('b', null, c[1]), c[2] ? h('span', null, c[2]) : null); })));
  }
  function Events(p) {
    var ev = p.d.events || [];
    return h(Card, { title: '紀錄', right: h('span', { className: 'md-meta' }, '只列警告以上') }, ev.length ? h('ul', { className: 'cs-log' }, ev.map(function (e) {
      return h('li', { key: e.id }, h('span', { className: 'md-meta' }, e.time), h('span', { className: 'cs-lv is-' + e.level }, e.level === 'warn' ? '警告' : e.level === 'error' ? '錯誤' : '資訊'), h('span', null, e.message));
    })) : h('p', { className: 'md-meta' }, '沒有警告。'));
  }
  function Runs(p) {
    var _o = React.useState(null), open = _o[0], setOpen = _o[1];
    return h(Card, { title: '執行紀錄' }, p.d.runs.length ? h('ul', { className: 'cs-runs' }, p.d.runs.map(function (r) {
      return h('li', { key: r.id }, h('button', { type: 'button', onClick: function () { setOpen(open === r.id ? null : r.id); }, 'aria-expanded': open === r.id ? 'true' : 'false' },
        h(M.AgentStatus, { state: r.status === 'done' ? 'done' : r.status === 'running' ? 'work' : 'block', label: r.status === 'done' ? '完成' : r.status === 'running' ? '執行中' : '失敗' }),
        h('b', null, r.title), h('span', { className: 'md-meta' }, r.when + ' · ' + r.minutes + ' 分鐘' + (r.summary ? ' · ' + r.summary : ''))),
        open === r.id ? h(M.RunTrace, { steps: r.steps.map(function (s) { return Object.assign({}, s, { time: clock(s.at) }); }) }) : null);
    })) : h('p', { className: 'md-meta' }, '還沒有執行紀錄。'));
  }

  /* ------------------------------------------------------------ inbox */
  function Inbox(p) {
    var _x = usePoll('/api/inbox', 15000), d = _x[0], reload = _x[1];
    var mobile = useMobile();
    var _f = React.useState('all'), flt = _f[0], setFlt = _f[1];
    var _g = React.useState({}), gone = _g[0], setGone = _g[1];
    if (!d) return h(M.Skeleton, { rows: 2 });
    var pol = d.policy;
    var all = d.items.filter(function (i) { return !gone[i.id]; });
    d = { items: all };
    var items = all.filter(function (i) { return flt === 'all' || i.type === flt; });
    var cur = p.itemId ? all.filter(function (i) { return i.id === p.itemId; })[0] : (mobile ? null : items[0]);
    var counts = {}; d.items.forEach(function (i) { counts[i.type] = (counts[i.type] || 0) + 1; });
    var tabs = [['all', '全部'], ['gate', '關卡'], ['draft', '發布'], ['review', '審核'], ['blocked', '受阻']].filter(function (t) { return t[0] === 'all' || counts[t[0]]; })
      .map(function (t) { return { value: t[0], label: t[1] + ' ' + (t[0] === 'all' ? d.items.length : counts[t[0]]) }; });
    // 處理完立刻從列表移除（不等下一次輪詢）；重新載入後以伺服器為準
    function done(id, keep) {
      if (keep) { reload(); return; }
      var g = Object.assign({}, gone); g[id] = true; setGone(g);
      location.hash = '#/inbox';
      reload().then(function () { setGone({}); }); p.refresh();
    }
    var list = h('div', { className: 'cs-inbox-list' }, h(M.SegmentedTabs, { label: '篩選', value: flt, onChange: setFlt, options: tabs }),
      items.length ? items.map(function (it) {
        return h(M.InboxItem, { key: it.id, item: it, icon: ICON[it.agent], active: cur && cur.id === it.id, href: '#/inbox/' + encodeURIComponent(it.id) });
      }) : h(M.EmptyState, { title: '目前沒有需要你決定的事', body: '智能體送來的關卡、草稿、檢舉與受阻都會出現在這裡。' }),
      h('p', { className: 'md-meta' }, '依等待時間排序；超過 24 小時的以紅字標出。'));
    var bar = pol ? h(Policy, { pol: pol, reload: reload }) : null;
    if (mobile) return h(React.Fragment, null, cur ? h(Detail, { it: cur, done: done, mobile: true }) : h(React.Fragment, null, h(Top, { title: '需要你 · ' + d.items.length }), bar, list));
    return h(React.Fragment, null, h(Top, { title: '需要你決定 · ' + d.items.length }), bar, h('div', { className: 'cs-inbox' }, list, cur ? h(Detail, { key: cur.id, it: cur, done: done }) : null));
  }

  /* 沒有人反對就繼續：管理者不在線時工作照常往前；要攔下來就退回、取消或暫緩 */
  function Policy(p) {
    var pol = p.pol;
    function save(patch) { api('/api/policy', { method: 'PUT', body: patch }).then(function () { toast('已更新'); p.reload(); }).catch(function (e) { toast(e.message); }); }
    return h('div', { className: 'cs-policy' + (pol.auto ? ' is-on' : '') },
      h(M.Icon, { name: pol.auto ? 'bolt' : 'hand', size: 18 }),
      h('span', null, h('b', null, pol.auto ? '沒有人反對就繼續' : '全部等你決定'),
        h('span', { className: 'md-meta' }, pol.auto ? '關卡與草稿等 ' + pol.minutes + ' 分鐘，沒有退回、取消或暫緩就自動核准。創作者自己的影片、檢舉與上架審核不受影響；品質檢查未過的成片不會自動上架。' : '智能體送來的關卡與草稿會一直等到你處理。')),
      h('span', { className: 'cs-policy-r' },
        pol.auto ? h('label', null, h('span', { className: 'md-sr' }, '等待時間'), h('select', { className: 'md-input', value: pol.minutes, onChange: function (e) { save({ minutes: Number(e.target.value) }); } },
          [15, 30, 60, 120, 240, 480].map(function (m) { return h('option', { key: m, value: m }, m < 60 ? m + ' 分鐘' : (m / 60) + ' 小時'); }))) : null,
        h(M.Button, { variant: 'secondary', onClick: function () { save({ auto: !pol.auto }); } }, pol.auto ? '改成全部等我' : '開啟')));
  }

  function Detail(p) {
    var it = p.it;
    var _b = React.useState(false), busy = _b[0], setBusy = _b[1];
    var _pv = React.useState(null), pv = _pv[0], setPv = _pv[1];
    React.useEffect(function () { if (it.type === 'draft') api('/api/draft/' + it.slug).then(setPv).catch(function () {}); }, [it.id]);
    function act(action, needNote, confirmText, keep) {
      var note = '';
      if (needNote) { note = ask(needNote); if (note === null) return; }
      if (confirmText && !window.confirm(confirmText)) return;
      setBusy(true);
      api('/api/inbox/act', { method: 'POST', body: { id: it.id, action: action, note: note } }).then(function (r) { toast(r && r.already ? '已經處理過了' : keep ? (action === 'hold' ? '已暫緩，不會自動繼續' : '已恢復自動繼續') : '已處理'); p.done(it.id, keep); })
        .catch(function (e) { toast(e.message); }).then(function () { setBusy(false); });
    }
    var buttons = [];
    var holdBtn = (it.type === 'gate' || it.type === 'draft') && (it.auto_at || it.held) ? h(M.Button, { key: 'hold', variant: 'ghost', icon: it.held ? 'resume' : 'pause', disabled: busy,
      onClick: function () { if (it.held) act('resume', null, null, true); else act('hold', '暫緩的原因（可留白）', null, true); } }, it.held ? '恢復自動繼續' : '暫緩，等我看') : null;
    if (it.type === 'gate') {
      if (it.suggest) buttons.push(h(M.Button, { key: 's', variant: 'primary', icon: 'check', disabled: busy, onClick: function () { act('switch'); } }, it.suggest.label));
      buttons.push(h(M.Button, { key: 'a', variant: it.suggest ? 'secondary' : 'primary', disabled: busy, onClick: function () { act('approve'); } }, it.suggest ? '照原企劃核准' : '核准'));
      buttons.push(h(M.Button, { key: 'r', variant: 'secondary', icon: 'undo', disabled: busy, onClick: function () { act('reject', '退回原因（製片會依這段話修改）'); } }, '退回並說明'));
      buttons.push(h(M.Button, { key: 'c', variant: 'ghost', disabled: busy, onClick: function () { act('cancel', null, '不做這一部？專案會標成已取消。'); } }, '不做這一部'));
    } else if (it.type === 'draft') {
      buttons.push(h(M.Button, { key: 'p', variant: 'primary', icon: 'check', disabled: busy, onClick: function () { act('publish'); } }, '發布'));
      buttons.push(h(M.Button, { key: 'x', variant: 'secondary', disabled: busy, onClick: function () { act('reject', '不發布的原因（只有管理者看得到）'); } }, '不發布'));
    } else if (it.type === 'review') {
      var rk = it.review_kind;
      if (rk === 'report') { buttons.push(h(M.Button, { key: 'v', variant: 'primary', disabled: busy, onClick: function () { act('violation'); } }, '確認違規（依次數處置）')); buttons.push(h(M.Button, { key: 'o', variant: 'secondary', disabled: busy, onClick: function () { act('restore'); } }, '恢復顯示')); }
      else { buttons.push(h(M.Button, { key: 'y', variant: 'primary', disabled: busy, onClick: function () { act('approve'); } }, rk === 'listing' ? '核准上架' : '核准製作')); buttons.push(h(M.Button, { key: 'n', variant: 'secondary', disabled: busy, onClick: function () { act('reject', '原因（會給創作者看）'); } }, rk === 'listing' ? '退回' : '暫不製作')); }
    } else if (it.type === 'blocked') {
      buttons.push(h(M.Button, { key: 't', variant: 'primary', icon: 'bolt', disabled: busy, onClick: function () { act('retry'); } }, '現在再試一次'));
      buttons.push(h(M.Button, { key: 'g', variant: 'secondary', icon: 'chip', href: '#/resources' }, '查看 GPU'));
    }
    return h('section', { className: 'cs-detail', 'aria-label': it.title },
      p.mobile ? h('a', { href: '#/inbox', className: 'cs-back-row' }, h(M.Icon, { name: 'back', size: 18 }), '需要你') : null,
      h('div', { className: 'cs-detail-h' }, h('span', { className: 'md-meta' }, it.agent_name + ' · ' + it.kind + ' · 已等 ' + it.wait), h('h2', null, it.title),
        it.reason ? h('span', { className: 'md-meta' }, '理由：' + it.reason) : null, it.project ? h('a', { className: 'md-meta', href: '/studio/board#' + it.project }, '在製作看板打開專案 ' + it.project) : null),
      it.auto ? h('p', { className: 'cs-note' + (it.held || it.blocker ? ' is-block' : '') }, h(M.Icon, { name: it.held ? 'pause' : it.blocker ? 'alert' : 'bolt', size: 16 }), ' ' + it.auto) : null,
      it.suggest ? h('p', { className: 'cs-note is-block' }, h(M.Icon, { name: 'alert', size: 16 }), h('b', null, ' 製片自己的檢查：'), it.suggest.text) : null,
      it.type === 'blocked' ? h('p', { className: 'cs-note is-block' }, it.summary) : null,
      it.type === 'draft' && pv ? h(Card, { title: '草稿預覽' }, h('b', null, pv.title), h('p', { className: 'md-meta' }, pv.dek),
        (pv.body.points || []).length ? h('ul', { className: 'cs-ul' }, pv.body.points.map(function (x, i) { return h('li', { key: i }, x); })) : null,
        (pv.body.sections || []).map(function (s, i) { return h('details', { key: i, className: 'cs-sec' }, h('summary', null, s.heading), (s.paragraphs || []).map(function (x, j) { return h('p', { key: j }, x); })); }),
        h('span', { className: 'md-meta' }, pv.sources.length + ' 個來源：' + pv.sources.slice(0, 6).map(function (s) { return s.source; }).join('、'))) : null,
      it.type === 'gate' ? h(Card, { title: '送審內容' }, h(Summary, { s: it.summary })) : null,
      it.type === 'review' ? h(Card, { title: it.kind }, h('p', null, (it.detail && (it.detail.text || it.detail.summary)) || it.summary || ''),
        it.detail && it.detail.reasons ? h('span', { className: 'md-meta' }, '理由：' + it.detail.reasons.filter(Boolean).join('、')) : null) : null,
      it.checks && it.checks.length ? h(Card, { title: '智能體的自我檢查' }, h('ul', { className: 'cs-checks' }, it.checks.map(function (c, i) {
        return h('li', { key: i, className: c.ok ? 'is-ok' : 'is-bad' }, h(M.Icon, { name: c.ok ? 'check' : 'alert', size: 16 }), c.text);
      }))) : null,
      it.next ? h(Card, { title: it.type === 'blocked' ? '可以怎麼做' : '如果你核准' }, h('p', { className: 'md-meta' }, it.next)) : null,
      h('div', { className: 'cs-actions' }, buttons, holdBtn));
  }
  function Summary(p) {
    var s = p.s;
    if (!s) return h('p', { className: 'md-meta' }, '這個關卡沒有附上摘要，請在製作看板打開專案查看。');
    if (typeof s === 'string') return h('p', null, s);
    return h('dl', { className: 'cs-kv' }, Object.keys(s).slice(0, 10).map(function (k) {
      var v = s[k];
      return h(React.Fragment, { key: k }, h('dt', null, k), h('dd', null, typeof v === 'string' ? v : JSON.stringify(v).slice(0, 400)));
    }));
  }

  /* ------------------------------------------------------------ flow */
  var NODES = [['news', 60, 110], ['art', 330, 30], ['readers', 330, 190], ['picker', 600, 190], ['producer', 870, 190], ['you', 1110, 110], ['prog', 1110, 270], ['research', 60, 300], ['cast', 600, 30], ['mod', 870, 30]];
  var EDGES = [['news', 'art', '封面'], ['news', 'readers', '上架'], ['readers', 'picker', '反饋'], ['picker', 'producer', '每週 2 部'], ['producer', 'you', '關卡'],
    ['you', 'prog', '核准上架'], ['research', 'you', '草稿'], ['readers', 'news', '想看續作'], ['readers', 'cast', '提問'], ['readers', 'mod', '留言']];
  function Flow(p) {
    var _x = usePoll('/api/flow', 15000), d = _x[0];
    if (!d || !p.ov) return h(M.Skeleton, { rows: 2 });
    var byKey = {}; p.ov.agents.forEach(function (a) { byKey[a.key] = a; });
    var pos = {}; NODES.forEach(function (n) { pos[n[0]] = [n[1], n[2]]; });
    var kids = [h('defs', { key: 'd' }, h('marker', { id: 'ar', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto' }, h('path', { d: 'M0 0L10 5L0 10z', className: 'cs-fl-arrow' })))];
    EDGES.forEach(function (e, i) {
      var a = pos[e[0]], b = pos[e[1]]; var x1 = a[0] + 150, y1 = a[1] + 26, x2 = b[0], y2 = b[1] + 26;
      if (x2 <= x1 - 150) { x1 -= 150; x2 += 150; }
      var mx = (x1 + x2) / 2;
      kids.push(h('path', { key: 'e' + i, d: 'M' + x1 + ' ' + y1 + ' C' + mx + ' ' + y1 + ' ' + mx + ' ' + y2 + ' ' + (x2 - 4) + ' ' + y2, className: 'cs-fl-edge', markerEnd: 'url(#ar)' }));
      kids.push(h('text', { key: 'l' + i, x: mx, y: (y1 + y2) / 2 - 6, className: 'cs-fl-label', textAnchor: 'middle' }, e[2]));
    });
    NODES.forEach(function (n) {
      var a = byKey[n[0]], st = a ? a.state : null;
      var name = a ? a.name : n[0] === 'you' ? '你' : '讀者', sub = a ? a.state_label : n[0] === 'you' ? '管理者' : '觀眾';
      var g = h('g', { key: n[0], transform: 'translate(' + n[1] + ',' + n[2] + ')', className: 'cs-fl-node is-' + (st || n[0]) },
        h('rect', { width: 150, height: 52, rx: 14 }), h('text', { x: 46, y: 23, className: 'n' }, name), h('text', { x: 46, y: 40, className: 's' }, sub),
        h('g', { transform: 'translate(12,14)' }, h(M.Icon, { name: a ? a.icon : n[0] === 'you' ? 'hand' : 'user', size: 24 })));
      kids.push(a ? h('a', { key: n[0], href: '#/agents/' + a.key }, g) : g);
    });
    var cols = [['scheduled', '排程中'], ['running', '進行中'], ['wait', '等你決定'], ['block', '受阻'], ['done', '今天完成']];
    return h(React.Fragment, null, h(Top, { title: '工作流' }),
      h(Card, { title: '交接圖', right: h('span', { className: 'md-meta' }, '箭頭＝一位的產出成為另一位的輸入') }, h('div', { className: 'cs-scroll' }, h('svg', { viewBox: '0 0 1300 360', className: 'cs-flow', style: { minWidth: 900 } }, kids))),
      h('div', { className: 'cs-kanban' }, cols.map(function (c) {
        var cards = d.columns[c[0]] || [];
        return h('section', { key: c[0], className: 'cs-kcol', 'aria-label': c[1] }, h('h2', null, c[1], h('span', null, cards.length)),
          cards.map(function (k, i) {
            var inner = [h('span', { key: 'a', className: 'cs-kcard-who' }, h(M.AgentGlyph, { icon: k.icon, size: 22 }), k.name), h('b', { key: 'b' }, k.title), k.meta ? h('span', { key: 'c', className: 'md-meta' }, k.meta) : null,
              k.progress != null ? h(M.ProgressBar, { key: 'd', value: k.progress }) : null];
            return h('a', { key: i, className: 'cs-kcard is-' + c[0], href: k.id ? '#/inbox/' + encodeURIComponent(k.id) : '#/agents/' + k.agent }, inner);
          }));
      })));
  }

  /* ------------------------------------------------------------ resources */
  function Resources() {
    var _x = usePoll('/api/resources', 10000), d = _x[0];
    if (!d) return h(M.Skeleton, { rows: 2 });
    var sm = d.samples || [];
    var W = 1000, H = 160, t0 = sm.length ? sm[0].at : 0, t1 = sm.length ? sm[sm.length - 1].at : 1, tot = (d.gpu && d.gpu.total_gb) || 48;
    var x = function (t) { return 40 + (W - 50) * (t - t0) / Math.max(1, t1 - t0); }, y = function (g) { return H - 20 - (H - 30) * g / tot; };
    var path = function (k) { return sm.map(function (s, i) { return (i ? 'L' : 'M') + x(s.at).toFixed(1) + ' ' + y(s[k] || 0).toFixed(1); }).join(' '); };
    return h(React.Fragment, null, h(Top, { title: '資源' }), h('div', { className: 'cs-two' }, h(Gpu, { gpu: d.gpu }),
      h(Card, { title: '最近 24 小時', right: h('span', { className: 'md-meta' }, '每分鐘取樣 · 琥珀：全部使用量 · 紅：外部行程') },
        sm.length > 1 ? h('svg', { viewBox: '0 0 ' + W + ' ' + H, className: 'cs-chart', role: 'img', 'aria-label': 'GPU 使用量' },
          [0, 0.5, 1].map(function (f) { return h('g', { key: f }, h('line', { x1: 40, x2: W - 10, y1: y(tot * f), y2: y(tot * f), className: 'g' }), h('text', { x: 0, y: y(tot * f) + 4, className: 't' }, Math.round(tot * f) + ' GB')); }),
          h('path', { d: path('used_gb'), className: 'u' }), h('path', { d: path('foreign_gb'), className: 'f' })) : h('p', { className: 'md-meta' }, '還沒有取樣資料（網站每分鐘記錄一次）。'))));
  }

  /* ------------------------------------------------------------ works */
  function Works() {
    var links = [['影片製作', '/studio/board#', 'film', '專案、關卡、分鏡'], ['演員陣容', '/studio/board#actors', 'user', '平台演員與專屬演員'], ['廣告製作', '/studio/board#ads', 'star', '商品網址 → 60 秒廣告'],
      ['觀眾回饋', '/studio/board#feedback', 'chat', '作品的觀看與反應'], ['報導', '/studio/board#news', 'news', '排程紀錄、反饋分數、下架'], ['公開網站的報導', '/news', 'paper', '讀者看到的樣子']];
    return h(React.Fragment, null, h(Top, { title: '作品' }), h('div', { className: 'cs-grid' }, links.map(function (l) {
      return h('a', { key: l[0], href: l[1], className: 'md-acard' }, h('span', { className: 'md-acard-head' }, h(M.AgentGlyph, { icon: l[2] }), h('span', { className: 'md-acard-id' }, h('b', null, l[0]), h('span', null, l[3]))));
    })), h('p', { className: 'md-meta' }, '作品的詳細管理沿用原本的製作看板。'));
  }

  /* ------------------------------------------------------------ new agent */
  var TPL = [['news', '記者', '每天寫新聞報導'], ['research', '研究員', '寫長篇專題研究'], ['film', '製片', '把企劃做成影片'], ['brush', '美術', '封面與定妝照'],
    ['shield', '編審', '審核留言與檢舉'], ['calendar', '節目編排', '排節目表、歸納主題'], ['mask', '演員經紀', '以演員口吻回覆']];
  function NewAgent() {
    var _f = React.useState({ name: '', instructions: '', weekday: 2, time: '10:00', autonomy: 'approve', theme: '' }), f = _f[0], setF = _f[1];
    var _b = React.useState(false), busy = _b[0], setBusy = _b[1];
    function set(k, v) { var n = Object.assign({}, f); n[k] = v; setF(n); }
    function create() {
      setBusy(true);
      api('/api/agents', { method: 'POST', body: Object.assign({ type: 'research' }, f, { weekday: Number(f.weekday) }) })
        .then(function (j) { toast('已新增'); location.hash = '#/agents/' + j.key; }).catch(function (e) { toast(e.message); setBusy(false); });
    }
    var AUT = { propose: ['只提案', '提出計畫，你同意後才動手'], approve: ['做完先給你看', '做完放進「需要你」；沒有人反對就照「需要你」的等待時間發布'], publish: ['發布後可撤回', '直接發布，你可以事後撤回'] };
    return h(React.Fragment, null, h(Top, { title: '新增智能體', back: '#/agents' }),
      h('div', { className: 'cs-new' },
        h('div', { className: 'cs-col' },
          h(Card, { title: '1 · 角色範本' }, h('div', { className: 'cs-tpl' }, TPL.map(function (t, i) {
            var on = t[0] === 'research';
            return h('div', { key: t[0], className: 'cs-tpl-i' + (on ? ' is-on' : ' is-off'), 'aria-disabled': on ? 'false' : 'true' }, h(M.AgentGlyph, { icon: t[0] === 'news' ? 'news' : t[0] === 'research' ? 'paper' : t[0], size: 32 }),
              h('span', null, h('b', null, t[1]), h('span', null, on ? t[2] : '已有內建的一位')));
          })), h('p', { className: 'md-meta' }, '目前可以新增研究員（不同主題、不同排程）。其他角色各有一位內建的，可以在它的頁面調整。')),
          h(Card, { title: '2 · 名稱與排程' }, h('div', { className: 'cs-field cs-inline' },
            h('label', null, h('b', null, '名稱'), h('input', { className: 'md-input', maxLength: 16, placeholder: '例：政策研究員', value: f.name, onChange: function (e) { set('name', e.target.value); } })),
            h('label', null, h('b', null, '星期'), h('select', { className: 'md-input', value: f.weekday, onChange: function (e) { set('weekday', e.target.value); } }, ['一', '二', '三', '四', '五', '六', '日'].map(function (w, i) { return h('option', { key: i, value: i }, '週' + w); }))),
            h('label', null, h('b', null, '時間'), h(TimeSelect, { value: f.time, onChange: function (v) { set('time', v); } })))),
          h(Card, { title: '3 · 工作說明' }, h('textarea', { className: 'md-input', rows: 5, maxLength: 2000, value: f.instructions, placeholder: '例：每週挑一個和 AI 政策、法規有關的主題，比較美國、歐盟與台灣的做法；至少引用 3 份官方文件。',
            onChange: function (e) { set('instructions', e.target.value); } }), h('label', { className: 'cs-field' }, h('b', null, '固定主題（可留白）'), h('input', { className: 'md-input', maxLength: 200, value: f.theme, onChange: function (e) { set('theme', e.target.value); } }))),
          h(Card, { title: '4 · 自主程度' }, h('div', { className: 'cs-choice' }, Object.keys(AUT).map(function (k) {
            return h('button', { key: k, type: 'button', className: f.autonomy === k ? 'is-on' : '', 'aria-pressed': f.autonomy === k ? 'true' : 'false', onClick: function () { set('autonomy', k); } }, h('b', null, AUT[k][0]), h('span', null, AUT[k][1]));
          })))),
        h(Card, { title: '這位智能體會…', className: 'cs-preview' },
          h('span', { className: 'md-acard-head' }, h(M.AgentGlyph, { icon: 'paper', size: 44 }), h('span', { className: 'md-acard-id' }, h('b', null, f.name || '研究員'), h('span', null, '每週' + '一二三四五六日'[f.weekday] + ' ' + f.time + ' · ' + AUT[f.autonomy][0]))),
          h('ol', { className: 'cs-ol' }, h('li', null, f.theme ? '研究固定主題「' + f.theme + '」' : '從最近 7 天的報導找一個反覆出現的主題'), h('li', null, '讀相關報導的原始來源、Hacker News 與 arXiv（至少 12 個來源）'),
            h('li', null, '寫 6 節以上、4,000–8,000 字，每個論點附引用'), h('li', null, '自動檢查字數、引用數'), h('li', null, f.autonomy === 'publish' ? '直接發布到「報導」' : '放進「需要你」；你沒有反對就自動發布')),
          h('p', { className: 'md-meta' }, '每次約用 Qwen 1–2 小時；GPU 被佔用時順延。'),
          h(M.Button, { variant: 'primary', icon: 'check', onClick: create, disabled: busy }, busy ? '建立中' : '建立'))));
  }

  /* ------------------------------------------------------------ app */
  function App() {
    var route = useHash();
    var _me = React.useState(null), me = _me[0], setMe = _me[1];
    var _x = usePoll('/api/agents', 10000), ov = _x[0], refresh = _x[1], err = _x[2];
    React.useEffect(function () {
      api('/api/meta').then(function (j) { if (!j.me || !j.me.admin) location.replace('/studio/board'); setMe(j.me); }).catch(function () {});
    }, []);
    if (ov) ov.agents.forEach(function (a) { ICON[a.key] = a.icon; });
    var page, m;
    if (err && !ov) page = h(M.EmptyState, { title: '暫時載入不了', body: err });
    else if (route === '/' || route === '') page = h(Overview, { ov: ov });
    else if (route === '/agents') page = h(Agents, { ov: ov });
    else if ((m = route.match(/^\/agents\/([\w-]+)/))) page = h(AgentPage, { key: m[1], agentKey: m[1], refresh: refresh });
    else if (route === '/new') page = h(NewAgent);
    else if ((m = route.match(/^\/inbox(?:\/(.+))?$/))) page = h(Inbox, { itemId: m[1] ? decodeURIComponent(m[1]) : null, refresh: refresh });
    else if (route === '/flow') page = h(Flow, { ov: ov });
    else if (route === '/resources') page = h(Resources);
    else if (route === '/works') page = h(Works);
    else page = h(M.EmptyState, { title: '找不到這一頁' });
    return h(Shell, { route: route, ov: ov, me: me }, page);
  }

  ReactDOM.createRoot(document.getElementById('root')).render(h(App));
})();
