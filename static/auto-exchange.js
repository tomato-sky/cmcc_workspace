(() => {
  'use strict';
  const toggle = document.getElementById('checkin-auto-exchange-enabled');
  if (!toggle) return;
  const status = document.getElementById('checkin-auto-exchange-status');
  const runButton = document.getElementById('checkin-auto-exchange-run');

  async function api(body) {
    const response = await fetch('/api/checkin/beans/auto-exchange', body === undefined
      ? { credentials: 'same-origin' }
      : { method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
    return data;
  }

  function render(data) {
    toggle.checked = Boolean(data.enabled);
    const records = Object.values(data.records || {});
    const latest = records.map(r => r.message).filter(Boolean).pop();
    status.textContent = data.enabled
      ? `已开启：每日任务后顶格兑换。${latest || ''}`
      : `已关闭（默认）。开启后按 5→2→1.5→1 元顶格兑换，跳过 0.5 元与加赠券。${latest || ''}`;
  }

  async function refresh() {
    try { render(await api()); }
    catch (error) { status.textContent = error.message; }
  }

  toggle.addEventListener('change', async () => {
    try { render(await api({ enabled: toggle.checked })); }
    catch (error) { status.textContent = error.message; await refresh(); }
  });
  runButton.addEventListener('click', async () => {
    try {
      const data = await api({ run: true });
      status.textContent = `已安排 ${data.queued} 个账号顶格兑换，稍后刷新查看结果。`;
    } catch (error) { status.textContent = error.message; }
  });
  void refresh();
})();
