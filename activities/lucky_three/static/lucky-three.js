(() => {
  const id = document.body.dataset.activity;
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let state = null, timer = null;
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
    const obs = row.observation || {}, att = row.attempt || {};
    if (row.running) return '<span class="act-badge pending">处理中</span>';
    if (obs.done) return '<span class="act-badge success">本期已完成</span>';
    if (obs.eligible === false) return '<span class="act-badge attention">无资格</span>';
    if (att.state === 'uncertain') return '<span class="act-badge attention">结果待核实</span>';
    if (['failed','rate_limited','verification_required','login_required'].includes(att.state))
      return '<span class="act-badge attention">需要处理</span>';
    return '<span class="act-badge">待执行</span>';
  }
  function render() {
    if (!state) return;
    const camp = state.campaign || {};
    $('#act-period').textContent = camp.ended ? '活动已结束' :
      (camp.end_at ? '截止 ' + camp.end_at.slice(0,10) : '长期活动') +
      ' · 本期 ' + state.period.replace('week:','周起 ');
    const note = $('#act-note');
    note.textContent = camp.note || ''; note.hidden = !camp.note;
    $('#act-total').textContent = state.accounts.length;
    const s = state.settings;
    $('#act-auto-summary').textContent = s.enabled
      ? `自动任务已开启：每日 ${s.start_time} 起覆盖全部有效账号，晚启动/恢复登录后先核对官方进度再补做。`
      : '自动任务已关闭：可在「自动设置」开启，或逐个账号手动执行。';
    const actions = Object.entries(state.actions || {});
    $('#act-accounts').innerHTML = state.accounts.length ? state.accounts.map((row) => {
      const obs = row.observation || {}, last = row.last_result || {};
      const fields = Object.entries(obs.fields || {}).map(([k,v]) => `${k}：${v}`).join('\n');
      const prizes = (obs.prizes || []).map((p) => p.name + (p.status ? '（'+p.status+'）' : '')).join('、');
      const buttons = [['refresh','查询'], ...actions].map(([kind,label]) =>
        `<button type="button" data-run="${esc(row.id)}" data-kind="${esc(kind)}" ${row.running || row.status !== 'active' ? 'disabled' : ''}>${esc(label)}</button>`).join('');
      return `<tr id="account-${esc(row.id)}">
        <td><strong>${esc(row.name || row.phone_masked || row.id)}</strong><small>${esc(row.phone_masked || '')}</small>
            <small>${row.status === 'active' ? '已登录' : '需恢复登录'}</small></td>
        <td>${badge(row)}<small>${esc(obs.summary || '')}</small></td>
        <td><div class="act-fields">${esc(fields)}</div>${prizes ? `<small>奖品：${esc(prizes)}</small>` : ''}</td>
        <td><div class="act-result">${esc(last.message || '—')}</div><small>${esc((last.at || '').replace('T',' ').slice(0,19))}</small></td>
        <td><div class="act-row-actions">${buttons}</div></td></tr>`;
    }).join('') : '<tr><td class="act-empty" colspan="5">暂无共享账号，请先在账号管理添加。</td></tr>';
    $('#act-sync').textContent = '北京时间 · ' + (state.server_time || '').replace('T',' ').slice(0,19) +
      (state.warning ? ' · ' + state.warning : '');
    document.querySelectorAll('[data-run]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { const r = await api(`/api/${id}/run`, {id: b.dataset.run, kind: b.dataset.kind});
        feedback(r.message, true); setTimeout(load, 1200);
      } catch (e) { feedback(e.message); b.disabled = false; }
    }));
  }
  async function load() {
    try { state = await api(`/api/${id}/status`); render(); }
    catch (e) { feedback(e.message); }
  }
  function openSettings() {
    const s = state.settings, extra = state.extra_settings || {};
    $('#act-enabled').checked = !!s.enabled;
    $('#act-start-time').value = s.start_time;
    $('#act-extra').innerHTML = Object.entries(extra).map(([key, meta]) => meta.kind === 'bool'
      ? `<label class="act-toggle"><span><strong>${esc(meta.label)}</strong></span>
         <input type="checkbox" data-extra="${esc(key)}" ${s[key] ? 'checked' : ''} role="switch"></label>`
      : `<div class="act-field"><label>${esc(meta.label)}</label>
         <input data-extra="${esc(key)}" type="${meta.kind === 'int' ? 'number' : 'text'}"
           value="${esc(s[key] ?? '')}" ${meta.kind === 'int' ? 'min="0" step="1"' : ''}></div>`).join('');
    $('#act-settings').showModal();
  }
  $('#act-refresh').addEventListener('click', async () => {
    try { const r = await api(`/api/${id}/refresh`, {}); feedback(r.message, true); setTimeout(load, 1200); }
    catch (e) { feedback(e.message); }
  });
  $('#act-configure').addEventListener('click', openSettings);
  document.querySelectorAll('[data-act-close]').forEach((b) =>
    b.addEventListener('click', () => $('#act-settings').close()));
  $('#act-settings-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const payload = {enabled: $('#act-enabled').checked, start_time: $('#act-start-time').value};
    document.querySelectorAll('[data-extra]').forEach((el) => {
      payload[el.dataset.extra] = el.type === 'checkbox' ? el.checked
        : el.type === 'number' ? Number(el.value) : el.value;
    });
    try { const r = await api(`/api/${id}/settings`, payload);
      $('#act-settings').close(); feedback(r.message, true); load();
    } catch (e) { feedback(e.message); }
  });
  load();
  timer = setInterval(load, 15000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
