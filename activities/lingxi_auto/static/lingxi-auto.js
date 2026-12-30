(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>\"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  let state = null;
  async function api(path, payload) {
    const r = await fetch(path, payload === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ('请求失败 HTTP ' + r.status));
    return data;
  }
  function feedback(text, ok) {
    const el = $('#la-feedback');
    el.textContent = text; el.hidden = !text;
    el.className = 'act-feedback' + (ok ? ' success' : '');
  }
  function guessBadge(row) {
    if (row.qualified || row.status === 'qualified') return '<span class="act-badge success">已获资格</span>';
    if (row.status === 'running') return '<span class="act-badge pending">进行中</span>';
    if (row.status === 'pending') return '<span class="act-badge attention">待手动选答</span>';
    if (row.status === 'no_option') return '<span class="act-badge">无选项</span>';
    if (row.status === 'answered') return '<span class="act-badge attention">已答待确认</span>';
    if (row.status === 'error') return '<span class="act-badge attention">失败</span>';
    return '<span class="act-badge">未参与</span>';
  }
  function guessDetail(row) {
    const options = Array.isArray(row.options) ? row.options : [];
    if (!row.clue && !options.length && !row.early && !row.answer && !row.reply && !row.error)
      return '<div class="act-result">今日尚未参与</div>';
    let html = '';
    if (row.clue) html += `<div class="act-fields">${esc(row.clue)}</div>`;
    if (options.length) html += '<div class="la-options">' + options.map((opt, i) =>
      `<button type="button" data-answer="${esc(row.id)}" data-option="${i}" data-label="${esc(opt.txt)}"><strong>${esc(opt.txt)}</strong>${opt.return_txt ? ' ' + esc(opt.return_txt) : ''}</button>`).join('') + '</div>';
    if (row.early && row.early.ok) html += `<div class="act-result">已写入口令：${esc(row.early.date)} 09:50 自动抢先发「${esc(row.early.word)}」</div>`;
    if (row.early && !row.early.ok) html += `<div class="act-result">写入口令失败：${esc(row.early.error)}</div>`;
    if (row.answer) html += `<div class="act-result">已作答：${esc(row.answer)}</div>`;
    if (row.reply) html += `<div class="act-result">灵犀回复：${esc(row.reply)}</div>`;
    if (row.error) html += `<div class="act-result">错误：${esc(row.error)}</div>`;
    return html;
  }
  function render() {
    if (!state) return;
    const guess = state.guess || {}, claim = state.claim || {};
    const rows = guess.rows || [], claimRows = claim.rows || [];
    const qualified = rows.filter((r) => r.qualified || r.status === 'qualified').length;
    $('#la-meta').textContent = guess.now
      ? `现在 ${guess.now} · ${WEEKDAYS[guess.weekday] || ''} · ${guess.is_run_day ? '猜口令日' : '非运行日'}${guess.is_activity_day ? ' · 活动日' : ''}`
      : '长期活动';
    $('#la-guess-total').textContent = `${qualified} / ${rows.length} 已获资格`;
    const s = guess.settings || {};
    $('#la-guess-summary').textContent = s.enabled
      ? `自动任务已开启：${(s.weekdays || []).map((d) => WEEKDAYS[d]).join('、')} ${s.run_time || '08:05'} 起覆盖全部有效账号${s.auto_answer ? '，自动选答案' : '，题目转人工选答'}。`
      : '自动任务已关闭：可在「猜口令设置」开启，或逐个账号手动执行。';
    $('#la-guess-rows').innerHTML = rows.length ? rows.map((row) => `<tr id="account-${esc(row.id)}">
      <td><strong>${esc(row.phone || String(row.id).slice(0, 8))}</strong></td>
      <td>${guessBadge(row)}</td>
      <td>${guessDetail(row)}</td>
      <td><div class="act-row-actions"><button type="button" data-guess-run="${esc(row.id)}">立即猜口令</button></div></td></tr>`).join('')
      : '<tr><td class="act-empty" colspan="4">暂无有效账号，请先在账号管理添加并登录。</td></tr>';
    const cfg = claim.settings || {};
    $('#la-claim-total').textContent = claimRows.length;
    $('#la-claim-config').textContent =
      `取词 ${cfg.fetch_time || '09:00:00'} · 提交 ${cfg.submit_time || '09:50:00'} · ${cfg.repeat_count || 8} 次×${cfg.interval || 2}s` +
      (claim.warning ? ' · ' + claim.warning : '');
    $('#la-claim-rows').innerHTML = claimRows.length ? claimRows.map((row) => {
      const saved = row.saved || {}, obs = row.obs || {}, last = row.last || {};
      const savedHtml = saved.word
        ? `<span class="act-badge success">已写入</span><div class="act-fields">${esc(saved.date)} 09:50 · 口令：${esc(saved.word)}</div>`
        : '<span class="act-badge">未写入口令</span>';
      const obsHtml = (obs.label || obs.code)
        ? `<span class="act-badge">${esc(obs.label || obs.code)}</span>${obs.word ? `<div class="act-fields">${esc(obs.word)}</div>` : ''}<small>${esc((obs.queried_at || '').replace('T', ' ').slice(0, 19))}</small>`
        : '<div class="act-result">暂无查询</div>';
      const lastHtml = (last.message || last.at)
        ? `<div class="act-result">${esc((last.at || '').replace('T', ' ').slice(0, 19))} · ${esc(last.message || last.state || '')}</div>`
        : '<div class="act-result">—</div>';
      return `<tr><td><strong>${esc(row.phone || String(row.id).slice(0, 8))}</strong>
        <small>${row.status === 'active' ? '已登录' : '需恢复登录'}</small></td>
        <td>${savedHtml}</td><td>${obsHtml}</td><td>${lastHtml}</td>
        <td><div class="act-row-actions">
          <button type="button" data-claim-run="${esc(row.id)}" data-kind="refresh">查询</button>
          <button type="button" data-claim-run="${esc(row.id)}" data-kind="prepare">提前取词</button>
          <button type="button" data-claim-run="${esc(row.id)}" data-kind="claim">发口令</button>
        </div></td></tr>`;
    }).join('') : '<tr><td class="act-empty" colspan="5">暂无共享账号，请先在账号管理添加。</td></tr>';
    const recent = guess.recent || [];
    $('#la-recent').textContent = recent.length
      ? recent.map((r) => `${r.date} ${r.phone || ''} ${r.qualified ? '已获资格' : (r.status || '')}${r.error ? ' ' + r.error : ''}`).join('\n')
      : '暂无记录';
    $('#la-log').textContent = (guess.log || []).map((l) => `${(l.at || '').replace('T', ' ').slice(0, 19)} ${l.text || ''}`).join('\n');
    $('#la-sync').textContent = '北京时间 · ' + (guess.now || '');
    bindRowButtons();
  }
  async function act(button, fn, doneText) {
    button.disabled = true;
    try { const r = await fn(); feedback((r && r.message) || doneText, true); await load(); }
    catch (e) { feedback(e.message); button.disabled = false; }
  }
  function bindRowButtons() {
    document.querySelectorAll('[data-guess-run]').forEach((b) => b.addEventListener('click', () => {
      if (!confirm('让该账号发「猜口令赢先抢」并自动作答？每号每天仅 1 次机会。')) return;
      act(b, () => api('/api/lingxi-auto/guess-run', {id: b.dataset.guessRun}), '已执行猜口令。');
    }));
    document.querySelectorAll('[data-answer]').forEach((b) => b.addEventListener('click', () => {
      if (!confirm(`用「${b.dataset.label}」作答？每号每天仅 1 次机会。`)) return;
      act(b, () => api('/api/lingxi-auto/guess-answer', {id: b.dataset.answer, option: Number(b.dataset.option)}), '已提交作答。');
    }));
    document.querySelectorAll('[data-claim-run]').forEach((b) => b.addEventListener('click', () => {
      if (b.dataset.kind === 'claim' && !confirm('立即向灵犀发送口令参与抢红包？')) return;
      act(b, () => api('/api/lingxi-auto/kouling-run', {id: b.dataset.claimRun, kind: b.dataset.kind}), '已安排执行。');
    }));
  }
  async function load() {
    try { state = await api('/api/lingxi-auto/status'); render(); }
    catch (e) { feedback(e.message); }
  }
  document.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
    $('#la-guess-panel').hidden = b.dataset.tab !== 'guess';
    $('#la-claim-panel').hidden = b.dataset.tab !== 'claim';
  }));
  $('#la-refresh').addEventListener('click', load);
  $('#la-run-all').addEventListener('click', (ev) => {
    if (!confirm('让全部账号发「猜口令赢先抢」并自动作答？（已参与过的号也会尝试）')) return;
    act(ev.currentTarget, () => api('/api/lingxi-auto/guess-run', {}), '已执行一轮。');
  });
  $('#la-configure').addEventListener('click', () => {
    const s = (state && state.guess && state.guess.settings) || {};
    $('#la-enabled').checked = s.enabled !== false;
    $('#la-auto-answer').checked = s.auto_answer !== false;
    $('#la-run-time').value = s.run_time || '08:05';
    $('#la-settings').showModal();
  });
  document.querySelectorAll('[data-la-close]').forEach((b) =>
    b.addEventListener('click', () => $('#la-settings').close()));
  $('#la-settings-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      await api('/api/lingxi-auto/guess-settings', {
        enabled: $('#la-enabled').checked,
        auto_answer: $('#la-auto-answer').checked,
        run_time: $('#la-run-time').value,
      });
      $('#la-settings').close(); feedback('设置已保存。', true); load();
    } catch (e) { feedback(e.message); }
  });
  load();
  setInterval(load, 15000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
