(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>\"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let features = [];

  function feedback(text) {
    const el = $('#mh-feedback');
    el.textContent = text; el.hidden = !text;
  }
  function renderStats(stats) {
    const cards = [
      [stats.accounts_active + ' / ' + stats.accounts_total, '有效号码'],
      [stats.features_enabled + ' / ' + stats.features_total, '已开启任务'],
      [stats.ledger_today_count, '今日到账笔数'],
      [stats.ledger_month_count, '本月到账笔数'],
    ];
    $('#mh-stats').innerHTML = cards.map(([value, label]) =>
      `<div class="mh-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('');
  }
  function renderAccounts(accounts) {
    $('#mh-accounts').innerHTML = accounts.length ? accounts.map((a) => {
      const ok = a.logged_in;
      return `<li><div class="grow"><strong>${esc(a.name || a.phone_masked)}</strong>
        <small>${esc(a.phone_masked)}${a.message ? ' · ' + esc(a.message) : ''}</small></div>
        <span class="mh-badge ${ok ? 'ok' : 'warn'}">${ok ? '已登录' : '需重新登录'}</span></li>`;
    }).join('') : '<li class="mh-empty">暂无共享账号，请先在账号管理添加。</li>';
  }
  function renderFeatures() {
    const query = ($('#mh-search').value || '').trim();
    const rows = features.filter((f) => !query || f.title.includes(query) || f.id.includes(query));
    $('#mh-features').innerHTML = rows.length ? rows.map((f) => `
      <a class="mh-task" href="${esc(f.home)}"><strong>${esc(f.title)}</strong>
      <small class="${f.enabled ? 'on' : 'off'}">${f.enabled ? '● 已开启' : '○ 已关闭'}${f.temporary ? ' · 限时活动' : ''}</small></a>`).join('')
      : '<p class="mh-empty">没有匹配的任务。</p>';
  }
  function renderLedger(ledger) {
    const categories = Object.values(ledger.by_category || {});
    if (!categories.length) {
      $('#mh-ledger').innerHTML = `<p class="mh-empty">${esc(ledger.month)} 暂无到账记录。${esc(ledger.note || '')}</p>`;
      return;
    }
    $('#mh-ledger').innerHTML = categories.map((c) => {
      const totals = Object.entries(c.totals || {}).map(([unit, amount]) => `${amount}${unit}`).join(' · ');
      return `<div class="mh-ledger-row"><span>${esc(c.label)} <small>${esc(c.count)} 笔</small></span><strong>${esc(totals || '—')}</strong></div>`;
    }).join('') + `<p class="mh-footnote">${esc(ledger.note || '')}</p>`;
  }
  function renderLogs(logs, entries) {
    const awardLogs = (entries || []).map((e) => ({
      at: e.at, source: e.source, state: '到账',
      message: `${e.account || ''} ${e.name || ''}${e.amount ? ' ' + e.amount + (e.unit || '') : ''}`.trim(),
    }));
    const rows = [...logs, ...awardLogs]
      .sort((a, b) => String(b.at).localeCompare(String(a.at))).slice(0, 50);
    $('#mh-log-list').innerHTML = rows.length ? rows.map((row) => `
      <li><div class="grow">${esc(row.message || row.state)}
      <small>${esc(String(row.at || '').replace('T', ' ').slice(0, 19))} · ${esc(row.source || '')}</small></div>
      <span class="mh-badge">${esc(row.state || '')}</span></li>`).join('')
      : '<li class="mh-empty">暂无执行记录，任务运行后会显示在这里。</li>';
  }
  async function load() {
    try {
      const response = await fetch('/api/mobile/overview');
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || ('请求失败 HTTP ' + response.status));
      feedback('');
      $('#mh-subtitle').textContent = '北京时间 ' + String(data.server_time || '').replace('T', ' ').slice(0, 16);
      features = data.features || [];
      renderStats(data.stats || {});
      renderAccounts(data.accounts || []);
      renderFeatures();
      renderLedger(data.ledger || {});
      renderLogs(data.logs || [], (data.ledger || {}).entries || []);
    } catch (error) {
      feedback(error.message);
    }
  }
  $('#mh-refresh').addEventListener('click', load);
  $('#mh-search').addEventListener('input', renderFeatures);
  document.querySelectorAll('.mh-tabbar a').forEach((a) => a.addEventListener('click', () => {
    document.querySelectorAll('.mh-tabbar a').forEach((x) => x.classList.toggle('active', x === a));
  }));
  load();
  setInterval(load, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
