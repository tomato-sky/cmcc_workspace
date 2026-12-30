import {
  Alert,
  Button,
  Empty,
  Flex,
  Grid,
  Input,
  Pagination,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../../core/http';

const { Text } = Typography;

const PAGE_SIZE = 20;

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
  const screens = Grid.useBreakpoint();
  const isCompact = screens.md === false;
  const [summary, setSummary] = useState<LedgerSummary | null>(null);
  const [month, setMonth] = useState('');
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);

  const refresh = useCallback(async (targetMonth?: string) => {
    try {
      const query = targetMonth ? `?month=${encodeURIComponent(targetMonth)}` : '';
      const data = await apiRequest<LedgerSummary>(`/api/ledger${query}`);
      setSummary(data);
      setMonth(data.month);
      setPage(1);
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取台账失败');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const entries = summary?.entries ?? [];
  const pageEntries = entries.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const countedTag = (counted: boolean) =>
    counted ? <Tag color="success">是</Tag> : <Tag>付费/门槛</Tag>;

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
      render: (value: boolean) => countedTag(value),
    },
  ];

  return (
    <Flex vertical gap={12}>
      {error && <Alert type="error" showIcon message={error} />}
      <Space className="ws-ledger-toolbar" wrap>
        <Input
          className="ws-ledger-month"
          value={month}
          onChange={(event) => setMonth(event.target.value)}
          placeholder="2026-12"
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
        <Flex className="ws-ledger-summary" gap={16} wrap>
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
      {isCompact ? (
        entries.length === 0 ? (
          <div style={{ padding: '32px 20px' }}>
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="本月暂无到账记录（台账从上线日起记录）"
            />
          </div>
        ) : (
          <>
            <div className="ws-mobile-card-list" role="list" aria-label="到账台账">
              {pageEntries.map((row, index) => (
                <article
                  key={`${row.at}-${(page - 1) * PAGE_SIZE + index}`}
                  className="ws-mobile-card"
                  role="listitem"
                  aria-label={row.name}
                >
                  <div className="ws-mobile-card-head">
                    <Text strong style={{ minWidth: 0 }}>
                      {row.name}
                    </Text>
                    <Text strong className="tabular-nums ws-nowrap">
                      {row.amount ? `${row.amount}${row.unit}` : '—'}
                    </Text>
                  </div>
                  <dl className="ws-mobile-card-meta">
                    <div className="ws-mobile-card-meta-item">
                      <dt>时间</dt>
                      <dd className="tabular-nums">{row.at.slice(5, 16).replace('T', ' ')}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>账号</dt>
                      <dd>{row.account}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>来源</dt>
                      <dd>{row.source}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>计入到手</dt>
                      <dd>{countedTag(row.counted)}</dd>
                    </div>
                  </dl>
                </article>
              ))}
            </div>
            {entries.length > PAGE_SIZE && (
              <Flex justify="center">
                <Pagination
                  current={page}
                  pageSize={PAGE_SIZE}
                  total={entries.length}
                  showSizeChanger={false}
                  onChange={setPage}
                />
              </Flex>
            )}
          </>
        )
      ) : (
        <Table
          size="small"
          rowKey={(row, index) => `${row.at}-${index}`}
          columns={columns}
          dataSource={entries}
          pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true }}
          locale={{ emptyText: '本月暂无到账记录（台账从上线日起记录）' }}
        />
      )}
    </Flex>
  );
}
