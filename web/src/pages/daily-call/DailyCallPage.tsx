import { ReloadOutlined, SettingOutlined } from '@ant-design/icons';
import {
  Alert,
  App,
  Button,
  Card,
  Empty,
  Flex,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  fetchDailyCallStatus,
  refreshDailyCall,
  runDailyCall,
  saveDailyCallSettings,
} from '../../api/dailyCall';
import type {
  DailyCallAccount,
  DailyCallCalendarCell,
  DailyCallPrize,
  DailyCallSettings,
  DailyCallStatus,
} from '../../api/dailyCall';
import { WorkspaceShell } from '../../shell/WorkspaceShell';

const { Text, Title } = Typography;

const stampFmt = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});
const dayFmt = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

function fmtDate(value?: string | null): string {
  if (!value) return '—';
  const stamp = Date.parse(value);
  return Number.isFinite(stamp) ? stampFmt.format(stamp) : '—';
}

function todayOf(serverTime?: string): string {
  const stamp = Date.parse(serverTime || '');
  return dayFmt.format(Number.isFinite(stamp) ? stamp : Date.now());
}

type FilterKey = 'all' | 'pending' | 'signed' | 'prizes' | 'attention';

const ATTENTION_STATES = [
  'failed',
  'login_required',
  'ineligible',
  'rate_limited',
  'verification_required',
  'uncertain',
  'unknown_result',
];

export function DailyCallPage() {
  const { message } = App.useApp();
  const [data, setData] = useState<DailyCallStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [filter, setFilter] = useState<FilterKey>('all');
  const [search, setSearch] = useState('');
  const [month, setMonth] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<DailyCallSettings>({
    enabled: true,
    start_time: '00:00:01',
    repeat_count: 5,
    interval_seconds: 1,
  });
  const [recordsAccount, setRecordsAccount] = useState<DailyCallAccount | null>(null);
  const loadedOnce = useRef(false);

  const load = useCallback(
    async (targetMonth?: string) => {
      setLoading(true);
      try {
        const result = await fetchDailyCallStatus(targetMonth || month || undefined);
        setData(result);
        if (!month && result.month) setMonth(result.month);
        if (!loadedOnce.current) {
          loadedOnce.current = true;
          if (result.settings) setForm(result.settings);
        }
      } catch (err) {
        void message.error(err instanceof Error ? err.message : '读取打电话活动状态失败。');
      } finally {
        setLoading(false);
      }
    },
    [message, month],
  );

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const today = todayOf(data?.server_time);
  const signedToday = useCallback(
    (account: DailyCallAccount) =>
      account.observation?.date === today ? account.observation?.signed : undefined,
    [today],
  );

  const visibleAccounts = useMemo(() => {
    const accounts = data?.accounts ?? [];
    const keyword = search.trim().toLocaleLowerCase();
    return accounts.filter((account) => {
      if (keyword && !`${account.name || ''} ${account.phone_masked || ''}`.toLocaleLowerCase().includes(keyword)) {
        return false;
      }
      const signed = signedToday(account);
      if (filter === 'pending') return account.status === 'active' && signed !== true;
      if (filter === 'signed') return signed === true;
      if (filter === 'prizes') return (account.observation?.prizes?.length ?? 0) > 0;
      if (filter === 'attention') {
        return account.status !== 'active' || ATTENTION_STATES.includes(account.last_result?.state || '');
      }
      return true;
    });
  }, [data, filter, search, signedToday]);

  const signedCount = (data?.accounts ?? []).filter((a) => signedToday(a) === true).length;

  const handleRefresh = async () => {
    setLoading(true);
    try {
      await refreshDailyCall();
      await load(month);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '刷新失败。');
    } finally {
      setLoading(false);
    }
  };

  const handleRun = async (account: DailyCallAccount, kind: 'refresh' | 'signin') => {
    setBusy(`${kind}-${account.id}`);
    try {
      await runDailyCall(account.id, kind);
      void message.success(kind === 'signin' ? '已提交打卡。' : '已查询。');
      await load(month);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '操作失败。');
    } finally {
      setBusy('');
    }
  };

  const openSettings = () => {
    if (data?.settings) setForm(data.settings);
    setSettingsOpen(true);
  };

  const handleSaveSettings = async () => {
    setSaving(true);
    try {
      await saveDailyCallSettings(form);
      void message.success('设置已保存。');
      setSettingsOpen(false);
      await load(month);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setSaving(false);
    }
  };

  const renderPrizes = (prizes?: DailyCallPrize[]) => {
    if (!prizes) return <Text type="secondary">奖品待查询</Text>;
    if (!prizes.length) return <Text type="secondary">暂无已领奖品</Text>;
    return (
      <Flex vertical gap={4}>
        {prizes.map((prize, index) => (
          <div key={index}>
            <Text>{prize.name || '奖品名称待核对'}</Text>{' '}
            {prize.status && <Tag>{prize.status}</Tag>}
            {prize.received_at && <Text type="secondary">{fmtDate(prize.received_at)}</Text>}
          </div>
        ))}
      </Flex>
    );
  };

  const columns: TableColumnsType<DailyCallAccount> = [
    {
      title: '共享账号',
      width: 180,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text strong>{account.name || account.phone_masked}</Text>
          <Text type="secondary">{account.phone_masked}</Text>
          {account.status !== 'active' && <Text type="danger">需要重新登录</Text>}
        </Flex>
      ),
    },
    {
      title: '今日打卡',
      width: 130,
      render: (_: unknown, account) => {
        const signed = signedToday(account);
        const dialPending = signed !== true && account.last_result?.state === 'dial_required';
        const label =
          signed === true ? '今日已参与' : dialPending ? '待对账' : signed === false ? '今日未参与' : '待查询';
        const color = signed === true ? 'success' : signed === false ? 'warning' : 'default';
        const tag = <Tag color={color}>{label}</Tag>;
        if (signed !== true && account.observation?.prize_state === '已抢光') {
          return <Tooltip title="今日任务已完成，奖品已抢光">{tag}</Tooltip>;
        }
        return tag;
      },
    },
    {
      title: '已领奖品',
      render: (_: unknown, account) => renderPrizes(account.observation?.prizes),
    },
    {
      title: '下次自动打卡 · 北京时间',
      width: 170,
      render: (_: unknown, account) => (
        <Text>
          {data?.campaign?.ended
            ? '已停止'
            : data?.settings?.enabled
              ? fmtDate(account.next_run)
              : '未开启'}
        </Text>
      ),
    },
    {
      title: '最终结果',
      width: 220,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text>
            {account.running || busy.endsWith(account.id) ? '正在核对并执行…' : account.last_result?.message || '尚未查询'}
          </Text>
          <Text type="secondary">{fmtDate(account.last_result?.at)}</Text>
        </Flex>
      ),
    },
    {
      title: '操作',
      width: 250,
      render: (_: unknown, account) => {
        const signed = signedToday(account);
        const disabledBase =
          !data?.campaign?.active || account.status !== 'active' || account.running || busy.endsWith(account.id);
        return (
          <Space size={4} wrap>
            <Button
              size="small"
              loading={busy === `refresh-${account.id}`}
              disabled={disabledBase}
              onClick={() => void handleRun(account, 'refresh')}
            >
              查询
            </Button>
            <Button
              size="small"
              type="primary"
              loading={busy === `signin-${account.id}`}
              disabled={disabledBase || signed === true}
              onClick={() => void handleRun(account, 'signin')}
            >
              立即打卡
            </Button>
            <Button size="small" onClick={() => setRecordsAccount(account)}>
              记录
            </Button>
          </Space>
        );
      },
    },
  ];

  const calendar = data?.calendar ?? {};
  const calendarDays = Object.keys(calendar)
    .map(Number)
    .sort((a, b) => a - b);
  const months = data?.months?.length ? data.months : data?.month ? [data.month] : [];
  const doneDays = calendarDays.filter((day) => (calendar[String(day)]?.done ?? 0) > 0).length;
  const firstDay = data?.month ? new Date(`${data.month}-01T00:00:00+08:00`) : null;
  const offset = firstDay ? (firstDay.getUTCDay() + 6) % 7 : 0;

  return (
    <WorkspaceShell title="APP打电话领话费">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Space size={8}>
              <Tag color="blue">短期活动</Tag>
              <Text type="secondary">
                {data?.campaign?.end_at ? `至 ${fmtDate(data.campaign.end_at)}` : '活动期限待官方确认'}
              </Text>
            </Space>
            <Title level={4} style={{ margin: '4px 0' }}>
              APP打电话领话费
            </Title>
            <Text type="secondary">每日用 APP 通话页打一次电话，集中查看各账号的打卡与奖品。</Text>
          </div>
          <Space wrap>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void handleRefresh()}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<SettingOutlined />}
              disabled={!data || data.campaign?.ended}
              onClick={openSettings}
            >
              自动设置
            </Button>
          </Space>
        </Flex>

        {data?.warning && <Alert type="warning" showIcon message={data.warning} />}

        {data?.campaign?.ended && (
          <Alert
            type="info"
            showIcon
            message="活动已结束"
            description="自动任务已停止，已领奖品仍可在下方查看。可前往平台管理永久移除此活动。"
          />
        )}

        <Card>
          <Flex align="center" justify="space-between" wrap gap={12} style={{ marginBottom: 12 }}>
            <div>
              <Space>
                <Text strong style={{ fontSize: 16 }}>
                  共享账号
                </Text>
                <Tag color="blue">{data?.accounts?.length ?? '—'}</Tag>
              </Space>
              <Text type="secondary" style={{ display: 'block' }}>
                显示 {visibleAccounts.length} / {data?.accounts?.length ?? 0} 个 · 今日已参与 {signedCount} 个
              </Text>
            </div>
            <Space wrap>
              <Select<FilterKey>
                value={filter}
                onChange={setFilter}
                style={{ width: 150 }}
                options={[
                  { value: 'all', label: '全部账号' },
                  { value: 'pending', label: '今日未参与' },
                  { value: 'signed', label: '今日已参与' },
                  { value: 'prizes', label: '有已领奖品' },
                  { value: 'attention', label: '需要处理' },
                ]}
              />
              <Input
                allowClear
                placeholder="搜索备注或号码尾号"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                style={{ width: 180 }}
              />
            </Space>
          </Flex>

          <Alert
            type="info"
            style={{ marginBottom: 12 }}
            message={
              data?.settings?.enabled
                ? `每天 ${data.settings.start_time} 起 · 最多 ${data.settings.repeat_count} 次 · 间隔 ${data.settings.interval_seconds} 秒 · 全部有效账号`
                : '每日自动打卡已关闭'
            }
          />

          <Table<DailyCallAccount>
            rowKey="id"
            size="small"
            pagination={false}
            loading={loading && !data}
            dataSource={visibleAccounts}
            columns={columns}
            scroll={{ x: 1050 }}
            locale={{ emptyText: <Empty description="共享账号池为空，请从左侧“账号管理”登录。" /> }}
          />
          <Flex justify="space-between" style={{ marginTop: 8 }}>
            <Text type="secondary">北京时间</Text>
            <Text type="secondary">已完成的打卡不会重复提交</Text>
          </Flex>
        </Card>

        <Card
          title={
            <Flex vertical>
              <Text strong>任务记录</Text>
              <Text type="secondary" style={{ fontWeight: 400 }}>
                {calendarDays.length
                  ? `${data?.month} · 共 ${calendarDays.length} 天 · 已有 ${doneDays} 天获得奖励`
                  : '本月还没有可查看的任务记录。'}
              </Text>
            </Flex>
          }
          extra={
            <Space wrap>
              <Select
                value={month || undefined}
                onChange={(value) => {
                  setMonth(value);
                  void load(value);
                }}
                style={{ width: 140 }}
                options={months.map((m) => ({ value: m, label: `${m.replace('-', ' 年 ')} 月` }))}
              />
              <Tag color="success">已获得</Tag>
              <Tag>未获得</Tag>
            </Space>
          }
        >
          {calendarDays.length === 0 ? (
            <Empty description="本月还没有可查看的任务记录。" />
          ) : (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(7, minmax(0, 1fr))',
                gap: 6,
              }}
            >
              {['一', '二', '三', '四', '五', '六', '日'].map((text) => (
                <div key={text} style={{ textAlign: 'center' }}>
                  <Text type="secondary">{text}</Text>
                </div>
              ))}
              {Array.from({ length: offset }).map((_, index) => (
                <div key={`blank-${index}`} />
              ))}
              {calendarDays.map((day) => {
                const cell: DailyCallCalendarCell | undefined = calendar[String(day)];
                if (!cell) return null;
                const complete = cell.done > 0;
                const missed = !complete && cell.state === '已抢光';
                return (
                  <Tooltip
                    key={day}
                    title={`${cell.date} · ${cell.prize} · ${
                      complete ? `已获得 ${cell.done}/${cell.total}` : missed ? '任务已完成 · 奖品已抢光' : '未获得'
                    }`}
                  >
                    <div
                      style={{
                        border: '1px solid var(--ws-border, #e5e7eb)',
                        borderRadius: 8,
                        padding: '6px 4px',
                        textAlign: 'center',
                        background: complete
                          ? 'rgba(34,197,94,0.12)'
                          : missed
                            ? 'rgba(239,68,68,0.08)'
                            : undefined,
                        minHeight: 58,
                      }}
                    >
                      <div>
                        <Text strong>{cell.day}</Text>
                      </div>
                      <div style={{ fontSize: 12, lineHeight: '16px' }}>
                        <Text type="secondary">{cell.prize}</Text>
                      </div>
                      {cell.total > 1 && (
                        <div style={{ fontSize: 11 }}>
                          <Text type="secondary">
                            {cell.done}/{cell.total}
                          </Text>
                        </div>
                      )}
                    </div>
                  </Tooltip>
                );
              })}
            </div>
          )}
        </Card>

        {data?.campaign?.rules_text && (
          <Card size="small" title="活动规则">
            <Text type="secondary">{data.campaign.rules_text}</Text>
          </Card>
        )}
      </Flex>

      <Modal
        open={settingsOpen}
        title="自动打卡设置"
        onCancel={() => setSettingsOpen(false)}
        onOk={() => void handleSaveSettings()}
        okText="保存设置"
        cancelText="取消"
        confirmLoading={saving}
        okButtonProps={{ disabled: data?.campaign?.ended }}
      >
        <Flex vertical gap={12}>
          <Text type="secondary">应用于所有有效账号，无需逐个选择。</Text>
          <Flex justify="space-between" align="center">
            <div>
              <Text strong>每日自动打卡</Text>
              <Text type="secondary" style={{ display: 'block' }}>
                晚启动或账号恢复后，补做当天尚未完成的打卡。
              </Text>
            </div>
            <Switch
              checked={form.enabled}
              onChange={(checked) => setForm((prev) => ({ ...prev, enabled: checked }))}
            />
          </Flex>
          <div>
            <Text>每日开始时间（北京时间，精确到秒）</Text>
            <Input
              type="time"
              step={1}
              value={form.start_time}
              onChange={(event) => setForm((prev) => ({ ...prev, start_time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
          <Flex gap={12} wrap>
            <div>
              <Text>最多尝试次数</Text>
              <InputNumber
                min={1}
                step={1}
                value={form.repeat_count}
                onChange={(value) => setForm((prev) => ({ ...prev, repeat_count: Number(value) || 1 }))}
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
            <div>
              <Text>尝试间隔（秒）</Text>
              <InputNumber
                min={0.1}
                step={0.1}
                value={form.interval_seconds}
                onChange={(value) =>
                  setForm((prev) => ({ ...prev, interval_seconds: Number(value) || 0.1 }))
                }
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
          </Flex>
          <Text type="secondary">
            打卡时自动确认参与、上报 APP 拨号时间并与活动页对账；活动页确认今日已参与后即停止本轮。
            暂未对账完成时按间隔自动复查，异常时保留原因。
          </Text>
        </Flex>
      </Modal>

      <Modal
        open={Boolean(recordsAccount)}
        title={`打卡记录${recordsAccount ? ` · ${recordsAccount.name || recordsAccount.phone_masked}` : ''}`}
        footer={null}
        onCancel={() => setRecordsAccount(null)}
      >
        {(recordsAccount?.ledger ?? []).length === 0 ? (
          <Text type="secondary">本月还没有任务记录。</Text>
        ) : (
          <Flex vertical gap={8}>
            {recordsAccount!.ledger!.map((cell, index) => (
              <div key={index} style={{ borderBottom: '1px solid var(--ws-border, #f0f0f0)', paddingBottom: 8 }}>
                <Flex justify="space-between">
                  <Text strong>{cell.date}</Text>
                  <Tag color={cell.state === '已获得' ? 'success' : 'default'}>{cell.state}</Tag>
                </Flex>
                <div>{cell.prize || '奖品待核对'}</div>
                <Text type="secondary">{cell.at || '尚未完成领取'}</Text>
              </div>
            ))}
          </Flex>
        )}
      </Modal>
    </WorkspaceShell>
  );
}
