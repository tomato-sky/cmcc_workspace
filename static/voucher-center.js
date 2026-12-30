(() => {
  'use strict';
  const root = document.getElementById('voucher-center');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const stateLabels = { ready: '可免费领', claimed: '已领过', paid: '付费跳过', threshold: '有门槛跳过', unavailable: '暂不可领' };

  async function api(url, body) {
    const response = await fetch(url, body === undefined
      ? { credentials: 'same-origin' }
      : { method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
    return data;
  }

  function feedback(message, error = false) {
    const node = $('voucher-feedback');
    node.textContent = message;
    node.hidden = !message;
    node.classList.toggle('error', error);
  }

  async function loadAccounts() {
    try {
      const data = await api('/api/coupons/accounts');
      const select = $('voucher-account');
      select.replaceChildren(...(data.accounts || [])
        .filter(account => account.status === 'active')
        .map(account => {
          const option = document.createElement('option');
          option.value = account.id;
          option.textContent = account.phone_masked || account.label || account.id;
          return option;
        }));
      if (!select.options.length) feedback('暂无已登录的共享账号。', true);
    } catch (error) { feedback(error.message, true); }
  }

  $('voucher-probe').addEventListener('click', async () => {
    const loginId = $('voucher-account').value;
    if (!loginId) return;
    feedback('正在只读扫描领券中心券池…');
    try {
      const data = await api(`/api/coupons/voucher/probe?login_id=${encodeURIComponent(loginId)}`);
      const list = $('voucher-list');
      list.replaceChildren(...data.items.map(item => {
        const row = document.createElement('li');
        row.textContent = `[${stateLabels[item.state] || item.state}] ${item.name}` +
          (item.amount ? ` ${item.amount}` : '') + (item.info ? ` · ${item.info}` : '');
        return row;
      }));
      feedback(`券池 ${data.total} 张，其中 ${data.ready} 张可免费领取（付费/有门槛券已自动跳过）。`);
    } catch (error) { feedback(error.message, true); }
  });

  $('voucher-claim').addEventListener('click', async () => {
    const loginId = $('voucher-account').value;
    if (!loginId) return;
    feedback('正在领取免费券…');
    try {
      const data = await api('/api/coupons/voucher/claim', { login_id: loginId });
      feedback(data.message + (data.claimed.length
        ? '：' + data.claimed.map(row => `${row.name} ${row.amount}`).join('、') : ''));
    } catch (error) { feedback(error.message, true); }
  });

  void loadAccounts();
})();
