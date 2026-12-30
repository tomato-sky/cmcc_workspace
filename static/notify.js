(() => {
  'use strict';
  const root = document.getElementById('notify-settings');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const labels = { bark: 'Bark', serverchan: 'Server酱', pushplus: 'PushPlus', webhook: '通用 Webhook' };
  let status = null;

  async function api(url, body) {
    const response = await fetch(url, body === undefined
      ? { credentials: 'same-origin' }
      : { method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || data.reason || `请求失败（HTTP ${response.status}）`);
    return data;
  }

  function feedback(message, error = false) {
    const node = $('notify-feedback');
    node.textContent = message;
    node.hidden = !message;
    node.classList.toggle('error', error);
  }

  function render() {
    if (!status) return;
    $('notify-hint').textContent = status.config_hint;
    const rows = [['bark', status.bark], ['serverchan', status.serverchan],
      ['pushplus', status.pushplus], ['webhook', status.webhook]];
    $('notify-channels').textContent = rows.map(([key, hint]) =>
      `${labels[key]}：${hint.configured ? `已配置${hint.hint ? ' ' + hint.hint : ''}${hint.host ? '（' + hint.host + '）' : ''}` : '未配置'}`).join(' · ');
    $('notify-enabled').checked = status.enabled;
    $('notify-enabled').disabled = status.channels.length === 0;
    $('notify-report-enabled').checked = status.report_enabled;
    $('notify-report-time').value = status.report_time;
    $('notify-test').disabled = status.channels.length === 0;
    $('notify-report').disabled = status.channels.length === 0;
    $('notify-meta').textContent =
      `今日已记录 ${status.events_today} 条结果` +
      (status.last_report_at ? ` · 上次战报 ${status.last_report_at}` : '') +
      (status.last_result ? ` · ${status.last_result}` : '');
  }

  async function refresh() {
    try { status = await api('/api/notify/status'); render(); }
    catch (error) { feedback(error.message, true); }
  }

  async function save(payload) {
    try {
      status = await api('/api/notify/settings', payload);
      render(); feedback('推送设置已保存。');
    } catch (error) { feedback(error.message, true); await refresh(); }
  }

  $('notify-enabled').addEventListener('change', event => save({ enabled: event.target.checked }));
  $('notify-report-enabled').addEventListener('change', event => save({ report_enabled: event.target.checked }));
  $('notify-save-time').addEventListener('click', () => save({ report_time: $('notify-report-time').value }));
  $('notify-test').addEventListener('click', async () => {
    try { await api('/api/notify/test', {}); feedback('测试推送已发送，请查看手机。'); }
    catch (error) { feedback(error.message, true); }
    await refresh();
  });
  $('notify-report').addEventListener('click', async () => {
    try { await api('/api/notify/report', {}); feedback('今日战报已发送。'); }
    catch (error) { feedback(error.message, true); }
    await refresh();
  });
  void refresh();
})();
