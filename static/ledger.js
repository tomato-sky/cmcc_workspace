(() => {
  'use strict';
  const root = document.getElementById('ledger-settings');
  if (!root) return;
  const $ = id => document.getElementById(id);

  async function refresh() {
    const month = $('ledger-month').value.trim();
    try {
      const response = await fetch(`/api/ledger${month ? `?month=${encodeURIComponent(month)}` : ''}`,
        { credentials: 'same-origin' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
      $('ledger-month').value = data.month;
      const totals = Object.values(data.by_category).map(row =>
        `${row.label} ${row.count} 条（到手 ${Object.entries(row.totals).map(([u, v]) => v + u).join(' + ') || '—'}）`).join(' · ');
      $('ledger-summary').textContent = `${data.month} 共 ${data.count} 条到账。${totals} ${data.note}`;
      $('ledger-list').replaceChildren(...data.entries.map(entry => {
        const row = document.createElement('li');
        row.textContent = `${entry.at.slice(5, 16).replace('T', ' ')} ${entry.account} [${entry.source}] ${entry.name}` +
          (entry.amount ? ` ${entry.amount}${entry.unit}` : '') + (entry.counted ? '' : '（付费/门槛，不计入到手）');
        return row;
      }));
    } catch (error) {
      $('ledger-summary').textContent = error.message;
    }
  }

  $('ledger-refresh').addEventListener('click', refresh);
  void refresh();
})();
