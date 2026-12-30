(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g,
    (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let data = null;
  let taskCategory = '全部', awardCategory = '全部';
  const TITLES = {'mh-overview': '总览', 'mh-numbers': '号码', 'mh-rights': '权益与调度',
                  'mh-quota': '额度', 'mh-account': '账户'};

  // ---- theme: 自动/浅色/深色, shared with desktop via workspace-theme ----
  const systemDark = matchMedia('(prefers-color-scheme: dark)');
  function themePref() {
    try {
      const value = localStorage.getItem('workspace-theme');
      return ['system', 'light', 'dark'].includes(value) ? value : 'system';
    } catch { return 'system'; }
  }
  function applyTheme() {
    const pref = themePref();
    document.documentElement.dataset.theme =
      pref === 'dark' || (pref === 'system' && systemDark.matches) ? 'dark' : 'light';
    document.querySelectorAll('#mh-theme button').forEach((b) =>
      b.classList.toggle('active', b.dataset.themePref === pref));
  }
  systemDark.addEventListener('change', applyTheme);
  $('#mh-theme').addEventListener('click', (ev) => {
    const pref = ev.target.dataset?.themePref;
    if (!pref) return;
    try { localStorage.setItem('workspace-theme', pref); } catch {}
    applyTheme();
  });
  applyTheme();

  // ---- api with CSRF ----
  let csrf = document.querySelector('meta[name="workspace-csrf-token"]')?.content || '';
  async function api(path, payload) {
    const init = payload === undefined ? {} : {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    };
    if (payload !== undefined) {
      if (!csrf) {
        const r = await fetch('/api/csrf');
        csrf = (await r.json().catch(() => ({}))).csrf_token || '';
      }
      init.headers['X-CSRF-Token'] = csrf;
    }
    const response = await fetch(path, init);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (body.code === 'CSRF_REJECTED') csrf = '';
      throw new Error(body.error || ('请求失败 HTTP ' + response.status));
    }
    return body;
  }
  function feedback(text, ok) {
    const el = $('#mh-feedback');
    el.textContent = text; el.hidden = !text;
    el.className = 'mh-feedback' + (ok ? ' success' : '');
    if (ok) setTimeout(() => { el.hidden = true; }, 3500);
  }
  async function act(run) {
    try { const result = await run(); if (result?.message) feedback(result.message, true); await load(); }
    catch (error) { feedback(error.message); await load(); }
  }

  const switchHtml = (attrs, on, label) =>
    `<button type="button" class="mh-switch" role="switch" aria-checked="${!!on}"
       aria-label="${esc(label)}" ${attrs}><span></span></button>`;
  const timeText = (v) => String(v || '').replace('T', ' ').slice(5, 16);

  // ---- overview ----
  function renderHero() {
    const accounts = data.accounts || [];
    const primary = accounts.find((a) => a.logged_in) || accounts[0];
    const stats = data.stats || {};
    if (!primary) {
      $('#mh-hero').innerHTML = `<p class="mh-hero-empty">暂无共享账号</p>
        <a class="mh-hero-link" href="/accounts">去账号管理添加 →</a>`;
      return;
    }
    $('#mh-hero').innerHTML = `
      <div class="mh-hero-top"><span>中国移动 · ${esc(primary.region_name || '')}</span>
        <span class="mh-hero-badge">${primary.logged_in ? '已登录' : '需重新登录'}</span></div>
      <div class="mh-hero-phone">${esc(primary.phone_masked)}</div>
      <div class="mh-hero-name">${esc(primary.name || '共享账号')}</div>
      <div class="mh-hero-stats">
        <div><strong>${esc(stats.accounts_active)}/${esc(stats.accounts_total)}</strong><span>有效号码</span></div>
        <div><strong>${esc(stats.auto_enabled)}/${esc(stats.auto_total)}</strong><span>自动托管</span></div>
        <div><strong>${esc(stats.ledger_today_count)}</strong><span>今日到账</span></div>
        <div><strong>${esc(stats.ledger_month_count)}</strong><span>本月到账</span></div>
      </div>`;
  }
  function renderStats() {
    const s = data.stats || {};
    const cards = [
      [s.features_enabled + ' / ' + s.features_total, '已开启任务'],
      [s.auto_enabled + ' / ' + s.auto_total, '自动执行中'],
      [s.ledger_today_count, '今日到账笔数'],
      [s.accounts_login_required, '需重新登录'],
    ];
    $('#mh-stats').innerHTML = cards.map(([value, label]) =>
      `<div class="mh-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('');
  }
  function renderGrid() {
    const rows = [...(data.features || [])]
      .sort((a, b) => (b.enabled - a.enabled) ||
        ((b.auto?.enabled || 0) - (a.auto?.enabled || 0))).slice(0, 12);
    $('#mh-features').innerHTML = rows.map((f) => `
      <a class="mh-task" href="${esc(f.home)}"><strong>${esc(f.title)}</strong>
      <small class="${f.enabled ? 'on' : 'off'}">${f.enabled ? '● 已开启' : '○ 已关闭'}${
        f.auto ? (f.auto.enabled ? ' · 自动' + esc(f.auto.start_time) : ' · 手动') : ''}</small>
      <small>${esc(f.category || '')}</small></a>`).join('');
  }
  const awardRow = (e) => `<li><div class="grow">${esc(e.name)}
    <small>${esc(timeText(e.at))} · ${esc(e.source)} · ${esc(e.account)}</small></div>
    <span class="mh-badge ok">${esc(e.amount ? e.amount + (e.unit || '') : '已到账')}</span></li>`;
  function renderLatest() {
    const entries = (data.ledger?.entries || []).slice(0, 8);
    $('#mh-latest').innerHTML = entries.length ? entries.map(awardRow).join('')
      : '<li class="mh-empty">本月暂无到账记录，任务运行后会显示在这里。</li>';
  }

  // ---- numbers ----
  function renderAccounts() {
    const accounts = data.accounts || [];
    $('#mh-accounts').innerHTML = accounts.length ? accounts.map((a) => `
      <div class="mh-card mh-account-card">
        <div class="mh-avatar">${esc((a.name || a.phone_masked || '?').slice(0, 1))}</div>
        <div class="grow"><strong>${esc(a.name || a.phone_masked)}</strong>
          <small>${esc(a.phone_masked)} · ${esc(a.region_name || '地区未确认')}${
            a.message ? ' · ' + esc(a.message) : ''}</small></div>
        <span class="mh-badge ${a.logged_in ? 'ok' : 'warn'}">${a.logged_in ? '已登录' : '需重新登录'}</span>
      </div>`).join('')
      : '<div class="mh-card"><p class="mh-empty">暂无共享账号，请先在账号管理添加。</p></div>';
  }

  // ---- rights: awards ----
  function renderAwardChips() {
    const categories = data.ledger?.by_category || {};
    const names = ['全部', ...Object.values(categories).map((c) => c.label)];
    if (!names.includes(awardCategory)) awardCategory = '全部';
    $('#mh-award-chips').innerHTML = names.map((name) =>
      `<button type="button" class="mh-chip ${name === awardCategory ? 'active' : ''}"
         data-award-chip="${esc(name)}">${esc(name)}</button>`).join('');
  }
  function renderAwards() {
    renderAwardChips();
    const query = ($('#mh-award-search').value || '').trim();
    const labels = Object.fromEntries(Object.entries(data.ledger?.by_category || {})
      .map(([key, c]) => [key, c.label]));
    const rows = (data.ledger?.entries || []).filter((e) =>
      (awardCategory === '全部' || labels[e.category] === awardCategory) &&
      (!query || `${e.name} ${e.source} ${e.account}`.includes(query)));
    $('#mh-awards').innerHTML = rows.length ? rows.map(awardRow).join('')
      : '<li class="mh-empty">没有匹配的战果记录。</li>';
  }

  // ---- rights: tasks ----
  function renderHosting() {
    const eligible = (data.features || []).filter((f) => f.auto && f.enabled);
    const on = eligible.length > 0 && eligible.every((f) => f.auto.enabled);
    const sw = $('#mh-hosting-switch');
    sw.setAttribute('aria-checked', String(on));
    $('#mh-hosting-note').textContent =
      `已开启模块中 ${eligible.filter((f) => f.auto.enabled).length}/${eligible.length} 个活动自动执行`;
  }
  function renderTaskChips() {
    const names = ['全部', ...(data.categories || [])];
    if (!names.includes(taskCategory)) taskCategory = '全部';
    $('#mh-task-chips').innerHTML = names.map((name) =>
      `<button type="button" class="mh-chip ${name === taskCategory ? 'active' : ''}"
         data-task-chip="${esc(name)}">${esc(name)}</button>`).join('');
  }
  function renderTasks() {
    renderHosting(); renderTaskChips();
    const query = ($('#mh-task-search').value || '').trim();
    const accounts = data.accounts || [];
    const rows = (data.features || []).filter((f) =>
      (taskCategory === '全部' || f.category === taskCategory) &&
      (!query || f.title.includes(query) || f.id.includes(query)));
    $('#mh-tasks').innerHTML = rows.length ? rows.map((f) => {
      const selection = f.account_selection || [];
      const selectValue = selection.length === 0 ? ''
        : selection.length === 1 ? selection[0] : '__multi';
      return `<div class="mh-card mh-task-row">
        <div class="mh-task-main">
          <a class="grow" href="${esc(f.home)}"><strong>${esc(f.title)}</strong>
            <small>${esc(f.category)}${f.auto?.start_time ? ' · 每日 ' + esc(f.auto.start_time) : ''}${
              f.state && f.state !== 'running' ? ' · ' + esc(f.state) : ''}</small></a>
          <label class="mh-switch-label">启用${switchHtml(
            `data-feature-toggle="${esc(f.id)}"`, f.enabled, f.title + '启用')}</label>
          ${f.auto ? `<label class="mh-switch-label">自动${switchHtml(
            `data-auto-toggle="${esc(f.id)}"`, f.auto.enabled, f.title + '自动执行')}</label>` : ''}
        </div>
        ${f.auto ? `<div class="mh-task-accounts"><span>执行号码</span>
          <select data-account-select="${esc(f.id)}" aria-label="${esc(f.title)}执行号码">
            <option value="" ${selectValue === '' ? 'selected' : ''}>全部有效号码</option>
            ${selectValue === '__multi'
              ? `<option value="__multi" selected>已选 ${selection.length} 个号码</option>` : ''}
            ${accounts.map((a) => `<option value="${esc(a.id)}"
              ${selectValue === a.id ? 'selected' : ''}>${esc(a.name || a.phone_masked)} ${esc(a.phone_masked)}</option>`).join('')}
          </select></div>` : ''}
      </div>`;
    }).join('') : '<div class="mh-card"><p class="mh-empty">没有匹配的任务。</p></div>';
  }

  // ---- rights: logs ----
  function renderLogs() {
    const query = ($('#mh-log-search').value || '').trim();
    const rows = (data.logs || []).filter((row) =>
      !query || `${row.source_title} ${row.state} ${row.message}`.includes(query));
    $('#mh-log-list').innerHTML = rows.length ? rows.map((row) => `
      <li><div class="grow">${esc(row.message || row.state)}
      <small>${esc(timeText(row.at))} · ${esc(row.source_title || row.source)}</small></div>
      <span class="mh-badge ${row.state === 'completed' ? 'ok'
        : ['failed', 'uncertain', 'login_required'].includes(row.state) ? 'warn' : ''}">${esc(row.state || '')}</span></li>`).join('')
      : '<li class="mh-empty">暂无执行记录，任务运行后会显示在这里。</li>';
  }

  // ---- quota ----
  function totalsText(totals) {
    return Object.entries(totals || {}).map(([unit, amount]) => `${amount}${unit}`).join(' · ') || '—';
  }
  function renderQuota() {
    const ledger = data.ledger || {};
    const categories = Object.values(ledger.by_category || {});
    $('#mh-ledger').innerHTML = categories.length ? categories.map((c) =>
      `<div class="mh-ledger-row"><span>${esc(c.label)} <small>${esc(c.count)} 笔</small></span>
       <strong>${esc(totalsText(c.totals))}</strong></div>`).join('')
      + `<p class="mh-footnote">${esc(ledger.note || '')}</p>`
      : `<p class="mh-empty">${esc(ledger.month || '')} 暂无到账记录。${esc(ledger.note || '')}</p>`;
    const byAccount = Object.entries(ledger.by_account || {});
    $('#mh-ledger-accounts').innerHTML = byAccount.length ? byAccount.map(([account, value]) =>
      `<div class="mh-ledger-row"><span>${esc(account)} <small>${esc(value.count)} 笔</small></span>
       <strong>${esc(totalsText(value.totals))}</strong></div>`).join('')
      : '<p class="mh-empty">暂无记录</p>';
    const entries = ledger.entries || [];
    $('#mh-ledger-entries').innerHTML = entries.length
      ? entries.slice(0, 50).map(awardRow).join('')
      : '<li class="mh-empty">暂无记录</li>';
  }

  // ---- account: notify ----
  function renderNotify() {
    const n = data.notify;
    if (!n) {
      $('#mh-notify').innerHTML = '<p class="mh-empty">推送服务未启用。</p>';
      return;
    }
    const channels = (n.channels || []).join('、') || '未配置渠道';
    $('#mh-notify').innerHTML = `
      <div class="mh-row"><div class="grow"><strong>推送配置</strong>
        <small>渠道：${esc(channels)}${n.last_result ? ' · 最近：' + esc(n.last_result) : ''}</small></div>
        ${switchHtml('data-notify-toggle="enabled"', n.enabled, '推送开关')}</div>
      <div class="mh-row"><div class="grow"><strong>每日战报</strong>
        <small>${esc(n.report_time)} 推送当日战果 · 今日事件 ${esc(n.events_today)}</small></div>
        ${switchHtml('data-notify-toggle="report_enabled"', n.report_enabled, '每日战报')}</div>
      <div class="mh-row"><div class="grow"><strong>测试推送</strong>
        <small>${esc(n.config_hint || '')}</small></div>
        <button type="button" class="mh-btn" id="mh-notify-test">发送测试</button></div>`;
    $('#mh-notify-test').addEventListener('click', () =>
      act(() => api('/api/notify/test', {})));
  }

  function render() {
    $('#mh-subtitle').textContent =
      '北京时间 ' + String(data.server_time || '').replace('T', ' ').slice(0, 16);
    renderHero(); renderStats(); renderGrid(); renderLatest();
    renderAccounts(); renderAwards(); renderTasks(); renderLogs();
    renderQuota(); renderNotify();
  }
  async function load() {
    try {
      data = await api('/api/mobile/overview');
      render();
    } catch (error) { feedback(error.message); }
  }

  // ---- navigation ----
  function showPage(id) {
    if (!TITLES[id]) id = 'mh-overview';
    document.querySelectorAll('.mh-page').forEach((page) =>
      page.hidden = page.id !== id);
    document.querySelectorAll('.mh-tabbar a').forEach((a) =>
      a.classList.toggle('active', a.dataset.tab === id));
    $('#mh-title').textContent = TITLES[id];
    window.scrollTo(0, 0);
  }
  document.querySelectorAll('.mh-tabbar a').forEach((a) =>
    a.addEventListener('click', () => showPage(a.dataset.tab)));
  document.querySelectorAll('[data-goto]').forEach((b) =>
    b.addEventListener('click', () => {
      location.hash = b.dataset.goto; showPage(b.dataset.goto);
    }));
  document.querySelectorAll('[data-subtab]').forEach((b) =>
    b.addEventListener('click', () => {
      document.querySelectorAll('[data-subtab]').forEach((x) =>
        x.classList.toggle('active', x === b));
      ['awards', 'tasks', 'logs'].forEach((name) =>
        $('#mh-panel-' + name).hidden = name !== b.dataset.subtab);
    }));
  showPage(location.hash.slice(1));

  // ---- actions (delegated; rows re-render after each change) ----
  document.addEventListener('click', (ev) => {
    const featureToggle = ev.target.closest('[data-feature-toggle]');
    if (featureToggle) {
      const on = featureToggle.getAttribute('aria-checked') !== 'true';
      act(() => api('/api/features/' + featureToggle.dataset.featureToggle,
                    {enabled: on}));
      return;
    }
    const autoToggle = ev.target.closest('[data-auto-toggle]');
    if (autoToggle) {
      const on = autoToggle.getAttribute('aria-checked') !== 'true';
      act(() => api('/api/mobile/features/' + autoToggle.dataset.autoToggle + '/auto',
                    {enabled: on}));
      return;
    }
    const notifyToggle = ev.target.closest('[data-notify-toggle]');
    if (notifyToggle) {
      const on = notifyToggle.getAttribute('aria-checked') !== 'true';
      act(() => api('/api/notify/settings',
                    {[notifyToggle.dataset.notifyToggle]: on}));
      return;
    }
    const taskChip = ev.target.closest('[data-task-chip]');
    if (taskChip) { taskCategory = taskChip.dataset.taskChip; renderTasks(); return; }
    const awardChip = ev.target.closest('[data-award-chip]');
    if (awardChip) { awardCategory = awardChip.dataset.awardChip; renderAwards(); }
  });
  document.addEventListener('change', (ev) => {
    const select = ev.target.closest('[data-account-select]');
    if (!select || select.value === '__multi') return;
    act(() => api('/api/' + select.dataset.accountSelect + '/accounts',
                  {ids: select.value ? [select.value] : []}));
  });
  $('#mh-hosting-switch').addEventListener('click', (ev) => {
    const on = ev.currentTarget.getAttribute('aria-checked') !== 'true';
    if (on && !confirm('开启全自动托管？已开启模块的活动将全部开启每日自动执行。')) return;
    act(() => api('/api/mobile/auto-hosting', {enabled: on}));
  });
  $('#mh-refresh').addEventListener('click', load);
  $('#mh-task-search').addEventListener('input', renderTasks);
  $('#mh-award-search').addEventListener('input', renderAwards);
  $('#mh-log-search').addEventListener('input', renderLogs);
  load();
  setInterval(load, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
