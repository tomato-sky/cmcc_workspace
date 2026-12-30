import { Alert, Button, Card, Flex, Space, Switch, Typography } from 'antd';
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../../core/http';

const { Text } = Typography;

interface AutoExchangeStatus {
  enabled: boolean;
  records: Record<string, { message?: string; date?: string }>;
  running: string[];
  strategy: string;
  queued?: number;
}

export function AutoExchangeCard() {
  const [status, setStatus] = useState<AutoExchangeStatus | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await apiRequest<AutoExchangeStatus>('/api/checkin/beans/auto-exchange'));
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取自动兑换设置失败');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const act = async (body: Record<string, unknown>) => {
    setBusy(true);
    try {
      setStatus(
        await apiRequest<AutoExchangeStatus>('/api/checkin/beans/auto-exchange', {
          method: 'POST',
          body,
        }),
      );
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失败');
    } finally {
      setBusy(false);
    }
  };

  const latest = status
    ? Object.values(status.records).map((r) => r.message).filter(Boolean).pop()
    : '';

  return (
    <Card size="small" title="AI豆自动顶格兑换">
      <Flex vertical gap={8}>
        {error && <Alert type="error" showIcon message={error} />}
        <Flex justify="space-between" align="center" wrap gap={8}>
          <Text type="secondary" style={{ fontSize: 12, maxWidth: 640 }}>
            {status?.strategy ?? '正在读取设置…'}
            {latest ? ` 最近结果：${latest}` : ''}
          </Text>
          <Space>
            <Switch
              checked={Boolean(status?.enabled)}
              disabled={busy || !status}
              onChange={(checked) => void act({ enabled: checked })}
            />
            <Button size="small" disabled={busy} onClick={() => void act({ run: true })}>
              立即顶格兑换
            </Button>
          </Space>
        </Flex>
      </Flex>
    </Card>
  );
}
