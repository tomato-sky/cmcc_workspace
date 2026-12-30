(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let state = null;
  async function api(path, payload) {
    const r = await fetch(path, payload === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ('请求失败 HTTP ' + r.status));
    return data;
  }
  function feedback(text, ok) {
    const el = $('#act-feedback');
    el.textContent = text; el.hidden = !text;
    el.className = 'act-feedback' + (ok ? ' success' : '');
  }
  function badge(row) {
    const obs = row.observation || {}, last = row.last_result || {};
    if (row.running) return '<span class="act-badge pending">处理中</span>';
    if (obs.finished || obs.signed) return '<span class="act-badge success">今日已完成</span>';
    if (obs.eligible === false) return '<span class="act-badge attention">无资格</span>';
    if (last.state === 'dial_required') return '<span class="act-badge attention">待手机拨号</span>';
    if (last.state === 'uncertain') return '<span class="act-badge attention">结果待核实</span>';
    if (['failed','rate_limited','verification_required','login_required','prize_missed'].includes(last.state))
      return '<span class="act-badge attention">需要处理</span>';
    return '<span class="act-badge">今日待参与</span>';
  }
  function render() {
    if (!state) return;
    const camp = state.campaign || {};
    $('#act-period').textContent = camp.ended ? '活动已结束'
      : `${(camp.start_at || '').slice(0,10)} 至 ${(camp.end_at || '').slice(0,10)}`;
    $('#act-rules').textContent = camp.rules_text || '奖品名称以活动页日历当天显示为准。';
    $('#act-total').textContent = state.accounts.length;
    const s = state.settings || {};
    $('#act-auto-summary').textContent = s.enabled
      ? `自动任务已开启：每日 ${s.start_time} 起覆盖全部有效账号，晚启动/恢复登录后先核对官方记录再补做。`
      : '自动任务已关闭：可在「自动设置」开启，或逐个账号手动执行。';
    $('#act-accounts').innerHTML = state.accounts.length ? state.accounts.map((row) => {
      const obs = row.observation || {}, last = row.last_result || {};
      const prizes = (obs.prizes || []).map((p) => p.name + (p.status ? '（'+p.status+'）' : '')).join('、');
      const buttons = [['refresh','查询'],['signin','参与今日任务']].map(([kind,label]) =>
        `<button type="button" data-run="${esc(row.id)}" data-kind="${kind}" ${row.running || row.status !== 'active' ? 'disabled' : ''}>${label}</button>`).join('');
      return `<tr id="account-${esc(row.id)}">
        <td><strong>${esc(row.name || row.phone_masked || row.id)}</strong><small>${esc(row.phone_masked || '')}</small>
            <small>${row.status === 'active' ? '已登录' : '需恢复登录'}</small></td>
        <td>${badge(row)}<small>${esc(obs.button || obs.join_status || '')}</small></td>
        <td><div class="act-fields">${esc(prizes || '—')}</div></td>
        <td><div class="act-result">${esc(last.message || '—')}</div><small>${esc((last.at || '').replace('T',' ').slice(0,19))}</small></td>
        <td><div class="act-row-actions">${buttons}</div></td></tr>`;
    }).join('') : '<tr><td class="act-empty" colspan="5">暂无共享账号，请先在账号管理添加。</td></tr>';
    $('#act-sync').textContent = '北京时间 · ' + (state.server_time || '').replace('T',' ').slice(0,19) +
      (state.warning ? ' · ' + state.warning : '');
    document.querySelectorAll('[data-run]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api('/api/daily-call/run', {id: b.dataset.run, kind: b.dataset.kind});
        feedback(r.message, true); setTimeout(load, 1200);
      } catch (e) { feedback(e.message); b.disabled = false; }
    }));
  }
  async function load() {
    try { state = await api('/api/daily-call/status'); render(); }
    catch (e) { feedback(e.message); }
  }
  $('#act-refresh').addEventListener('click', async () => {
    try { const r = await api('/api/daily-call/refresh', {}); feedback(r.message, true); setTimeout(load, 1200); }
    catch (e) { feedback(e.message); }
  });
  $('#act-configure').addEventListener('click', () => {
    const s = state.settings || {};
    $('#act-enabled').checked = !!s.enabled;
    $('#act-start-time').value = s.start_time || '00:00:01';
    $('#act-repeat').value = s.repeat_count ?? 5;
    $('#act-interval').value = s.interval_seconds ?? 1;
    $('#act-settings').showModal();
  });
  document.querySelectorAll('[data-act-close]').forEach((b) =>
    b.addEventListener('click', () => $('#act-settings').close()));
  $('#act-settings-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const payload = {enabled: $('#act-enabled').checked, start_time: $('#act-start-time').value,
      repeat_count: Number($('#act-repeat').value), interval_seconds: Number($('#act-interval').value)};
    if (payload.start_time.length === 5) payload.start_time += ':00';
    try { const r = await api('/api/daily-call/settings', payload);
      $('#act-settings').close(); feedback(r.message, true); load();
    } catch (e) { feedback(e.message); }
  });
  load();
  setInterval(load, 15000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
