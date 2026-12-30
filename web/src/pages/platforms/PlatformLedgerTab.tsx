import { Alert, Button, Flex, Input, Space, Table, Tag, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../../core/http';

const { Text } = Typography;

interface LedgerEntry {
  at: string;
  account: string;
  source: string;
  name: string;
  amount: string;
  unit: string;
  category: string;
  counted: boolean;
}

interface LedgerSummary {
  month: string;
  count: number;
  by_category: Record<string, { count: number; totals: Record<string, string>; label: string }>;
  by_account: Record<string, { count: number; totals: Record<string, string> }>;
  entries: LedgerEntry[];
  note: string;
}

function totalsText(totals: Record<string, string>): string {
  const parts = Object.entries(totals).map(([unit, value]) => `${value}${unit}`);
  return parts.length ? parts.join(' + ') : '—';
}

export function PlatformLedgerTab() {
  const [summary, setSummary] = useState<LedgerSummary | null>(null);
  const [month, setMonth] = useState('');
  const [error, setError] = useState('');

  const refresh = useCallback(async (targetMonth?: string) => {
    try {
      const query = targetMonth ? `?month=${encodeURIComponent(targetMonth)}` : '';
      const data = await apiRequest<LedgerSummary>(`/api/ledger${query}`);
      setSummary(data);
      setMonth(data.month);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取台账失败');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const columns: TableColumnsType<LedgerEntry> = [
    { title: '时间', dataIndex: 'at', render: (value: string) => value.slice(5, 16).replace('T', ' ') },
    { title: '账号', dataIndex: 'account' },
    { title: '来源', dataIndex: 'source' },
    { title: '奖品', dataIndex: 'name' },
    {
      title: '面额',
      key: 'amount',
      render: (_, row) => (row.amount ? `${row.amount}${row.unit}` : '—'),
    },
    {
      title: '计入到手',
      dataIndex: 'counted',
      render: (value: boolean) =>
        value ? <Tag color="success">是</Tag> : <Tag>付费/门槛</Tag>,
    },
  ];

  return (
    <Flex vertical gap={12}>
      {error && <Alert type="error" showIcon message={error} />}
      <Space wrap>
        <Input
          value={month}
          onChange={(event) => setMonth(event.target.value)}
          placeholder="2026-12"
          style={{ width: 110 }}
          aria-label="台账月份"
        />
        <Button onClick={() => void refresh(month)}>查询</Button>
        {summary && (
          <Text type="secondary">
            {summary.month} 共 {summary.count} 条到账 · {summary.note}
          </Text>
        )}
      </Space>
      {summary && (
        <Flex gap={16} wrap>
          {Object.entries(summary.by_category).map(([key, value]) => (
            <Text key={key}>
              <Text strong>{value.label}</Text> {value.count} 条 · 到手 {totalsText(value.totals)}
            </Text>
          ))}
          {Object.entries(summary.by_account).map(([account, value]) => (
            <Text key={account} type="secondary">
              {account}：{value.count} 条 · {totalsText(value.totals)}
            </Text>
          ))}
        </Flex>
      )}
      <Table
        size="small"
        rowKey={(row, index) => `${row.at}-${index}`}
        columns={columns}
        dataSource={summary?.entries ?? []}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
        locale={{ emptyText: '本月暂无到账记录（台账从上线日起记录）' }}
      />
    </Flex>
  );
}
