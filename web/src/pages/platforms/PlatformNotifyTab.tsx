import { Alert, Button, Flex, Input, Space, Switch, Tag, Typography } from 'antd';
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../../core/http';

const { Text } = Typography;

interface ChannelHint {
  configured: boolean;
  hint?: string;
  host?: string;
  kind?: string;
}

interface NotifyStatus {
  enabled: boolean;
  channels: string[];
  bark: ChannelHint;
  bark_server: string;
  serverchan: ChannelHint;
  pushplus: ChannelHint;
  webhook: ChannelHint;
  report_enabled: boolean;
  report_time: string;
  last_report_at: string;
  last_result: string;
  events_today: number;
  config_hint: string;
}

const CHANNEL_LABELS: Record<string, string> = {
  bark: 'Bark',
  serverchan: 'Server酱',
  pushplus: 'PushPlus',
  webhook: '通用 Webhook',
};

export function PlatformNotifyTab() {
  const [status, setStatus] = useState<NotifyStatus | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [reportTime, setReportTime] = useState('');
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const data = await apiRequest<NotifyStatus>('/api/notify/status');
      setStatus(data);
      setReportTime(data.report_time);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取推送配置失败');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const save = async (payload: Record<string, unknown>) => {
    setBusy(true);
    try {
      const data = await apiRequest<NotifyStatus>('/api/notify/settings', {
        method: 'POST',
        body: payload,
      });
      setStatus(data);
      setReportTime(data.report_time);
      setMessage('推送设置已保存。');
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setBusy(false);
    }
  };

  const act = async (url: string, okText: string) => {
    setBusy(true);
    try {
      await apiRequest(url, { method: 'POST', body: {} });
      setMessage(okText);
      setError('');
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : '发送失败，请检查渠道配置');
    } finally {
      setBusy(false);
    }
  };

  if (!status) {
    return <Text type="secondary">{error || '正在读取推送配置…'}</Text>;
  }

  const channelRows: Array<[string, ChannelHint, string]> = [
    ['bark', status.bark, `服务器 ${status.bark_server}`],
    ['serverchan', status.serverchan, 'sctapi.ftqq.com'],
    ['pushplus', status.pushplus, 'pushplus.plus'],
    ['webhook', status.webhook, status.webhook.host || '企微/钉钉/飞书自动识别'],
  ];

  return (
    <Flex vertical gap={16}>
      {error && <Alert type="error" showIcon message={error} />}
      {message && <Alert type="success" showIcon message={message} />}
      <Alert type="info" showIcon message={status.config_hint} />
      <Flex className="ws-notify-channels" vertical gap={8}>
        {channelRows.map(([key, hint, note]) => (
          <Flex key={key} justify="space-between" align="center" wrap gap={8}>
            <Space>
              <Text strong>{CHANNEL_LABELS[key]}</Text>
              <Text type="secondary" style={{ fontSize: 12 }}>
                {note}
              </Text>
            </Space>
            {hint.configured ? (
              <Tag color="success">已配置{hint.hint ? ` ${hint.hint}` : ''}</Tag>
            ) : (
              <Tag>未配置</Tag>
            )}
          </Flex>
        ))}
      </Flex>
      <Flex className="ws-notify-switch-row" justify="space-between" align="center" gap={12}>
        <Flex vertical>
          <Text strong>启用推送</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            失败通知同账号同类 12 小时内只发一条；战报 20 小时内不重复。
          </Text>
        </Flex>
        <Switch
          checked={status.enabled}
          disabled={busy || status.channels.length === 0}
          onChange={(checked) => void save({ enabled: checked })}
        />
      </Flex>
      <Flex className="ws-notify-report-row" justify="space-between" align="center" wrap gap={8}>
        <Flex vertical>
          <Text strong>每日战报</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            今日已记录 {status.events_today} 条结果
            {status.last_report_at ? ` · 上次战报 ${status.last_report_at}` : ''}
            {status.last_result ? ` · ${status.last_result}` : ''}
          </Text>
        </Flex>
        <Space className="ws-notify-report-controls">
          <Input
            className="ws-notify-report-time"
            value={reportTime}
            onChange={(event) => setReportTime(event.target.value)}
            placeholder="21:30"
            aria-label="战报时间"
          />
          <Button disabled={busy} onClick={() => void save({ report_time: reportTime })}>
            保存时间
          </Button>
          <Switch
            checked={status.report_enabled}
            disabled={busy}
            onChange={(checked) => void save({ report_enabled: checked })}
          />
        </Space>
      </Flex>
      <Space className="ws-notify-actions" wrap>
        <Button
          type="primary"
          disabled={busy || status.channels.length === 0}
          onClick={() => void act('/api/notify/test', '测试推送已发送，请查看手机。')}
        >
          发送测试推送
        </Button>
        <Button
          disabled={busy || status.channels.length === 0}
          onClick={() => void act('/api/notify/report', '今日战报已发送。')}
        >
          立即发送今日战报
        </Button>
        <Button disabled={busy} onClick={() => void refresh()}>
          刷新
        </Button>
      </Space>
    </Flex>
  );
}
