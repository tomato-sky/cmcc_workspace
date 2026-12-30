import { Alert, Button, Card, Flex, Space, Tag, Typography } from 'antd';
import { useState } from 'react';
import { apiRequest } from '../../core/http';

const { Text } = Typography;

interface VoucherItem {
  batch_id: string;
  name: string;
  info: string;
  amount: string;
  state: string;
}

interface ProbeResult {
  total: number;
  ready: number;
  items: VoucherItem[];
}

interface ClaimResult {
  claimed: Array<{ batch_id: string; name: string; amount: string }>;
  uncertain: string[];
  message: string;
}

const STATE_LABELS: Record<string, { label: string; color: string }> = {
  ready: { label: '可免费领', color: 'success' },
  claimed: { label: '已领过', color: 'default' },
  paid: { label: '付费跳过', color: 'warning' },
  threshold: { label: '有门槛跳过', color: 'warning' },
  unavailable: { label: '暂不可领', color: 'default' },
};

export function VoucherCenterCard({ loginId }: { loginId: string }) {
  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const runProbe = async () => {
    setBusy(true);
    try {
      const data = await apiRequest<ProbeResult>(
        `/api/coupons/voucher/probe?login_id=${encodeURIComponent(loginId)}`,
      );
      setProbe(data);
      setMessage(`券池 ${data.total} 张，其中 ${data.ready} 张可免费领取。`);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '扫描券池失败');
    } finally {
      setBusy(false);
    }
  };

  const runClaim = async () => {
    setBusy(true);
    try {
      const data = await apiRequest<ClaimResult>('/api/coupons/voucher/claim', {
        method: 'POST',
        body: { login_id: loginId },
      });
      setMessage(
        data.message +
          (data.claimed.length
            ? '：' + data.claimed.map((row) => `${row.name} ${row.amount}`).join('、')
            : ''),
      );
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '领取失败');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card size="small" title="领券中心 · 扫免费券">
      <Flex vertical gap={8}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          只领免费无门槛券；付费订购的流量业务券与充值/助力类有门槛券自动跳过，重复领取自动跳过。
        </Text>
        {error && <Alert type="error" showIcon message={error} />}
        {message && <Alert type="success" showIcon message={message} />}
        <Space>
          <Button size="small" disabled={busy || !loginId} onClick={() => void runProbe()}>
            只读扫描券池
          </Button>
          <Button
            size="small"
            type="primary"
            disabled={busy || !loginId}
            onClick={() => void runClaim()}
          >
            一键领免费券
          </Button>
        </Space>
        {probe && (
          <Flex vertical gap={4}>
            {probe.items.map((item) => (
              <Flex key={item.batch_id} align="center" gap={8} wrap>
                <Tag color={STATE_LABELS[item.state]?.color ?? 'default'}>
                  {STATE_LABELS[item.state]?.label ?? item.state}
                </Tag>
                <Text>
                  {item.name}
                  {item.amount ? ` ${item.amount}` : ''}
                </Text>
                {item.info && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {item.info}
                  </Text>
                )}
              </Flex>
            ))}
          </Flex>
        )}
      </Flex>
    </Card>
  );
}
