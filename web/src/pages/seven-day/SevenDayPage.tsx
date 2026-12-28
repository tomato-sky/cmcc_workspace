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
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  claimSevenDay,
  fetchSevenDayStatus,
  runSevenDay,
  saveSevenDaySettings,
  sendSevenDaySms,
} from '../../api/sevenDay';
import type { SevenDayAccount, SevenDayStatus } from '../../api/sevenDay';
import { WorkspaceShell } from '../../shell/WorkspaceShell';

const { Text, Title } = Typography;

const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});

function fmtDate(value?: string | null): string {
  if (!value) return '—';
  const stamp = new Date(value).getTime();
  return Number.isFinite(stamp) ? clock.format(stamp) : String(value);
}

function prizeName(value: unknown): string {
  if (!value) return '';
  if (typeof value === 'string') return value;
  const obj = value as { name?: string; skuName?: string };
  return obj.name || obj.skuName || '';
}

type FilterKey = 'all' | 'signin' | 'claim' | 'draw' | 'attention';

export function SevenDayPage() {
  const { message } = App.useApp();
  const [data, setData] = useState<SevenDayStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [filter, setFilter] = useState<FilterKey>('all');
  const [search, setSearch] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<SevenDayStatus['settings']>({
    signin_enabled: true,
    signin_time: '00:01',
    draw_enabled: true,
    burst_count: 5,
    burst_interval: 0.2,
    retry_interval_minutes: 5,
    max_attempts: 5,
  });
  const [claimAccount, setClaimAccount] = useState<SevenDayAccount | null>(null);
  const [claimCode, setClaimCode] = useState('');
  const [claimSending, setClaimSending] = useState(false);
  const initialized = useRef(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const result = await fetchSevenDayStatus();
      setData(result);
      if (!initialized.current) {
        initialized.current = true;
        if (result.settings) setForm(result.settings);
      }
    } catch (err) {
      if (!silent) void message.error(err instanceof Error ? err.message : '读取7日打卡状态失败。');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(true), 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  const accounts = data?.accounts ?? [];
  const campaign = data?.campaign;

  const available = (account: SevenDayAccount) =>
    account.status === 'active' && account.observation?.eligible !== false;

  const visible = useMemo(() => {
    const keyword = search.trim().toLocaleLowerCase();
    return accounts.filter((account) => {
      if (keyword && !`${account.name || ''} ${account.phone_masked || ''}`.toLocaleLowerCase().includes(keyword)) {
        return false;
      }
      const progress = account.observation || {};
      if (filter === 'signin') return available(account) && !progress.checked_today && !progress.completed && !progress.claimed;
      if (filter === 'claim') return Boolean(progress.completed && !progress.claimed);
      if (filter === 'draw') return available(account) && (progress.chances === null || progress.chances === undefined || progress.chances > 0);
      if (filter === 'attention') {
        return account.status !== 'active' || progress.eligible === false || Boolean(account.retry_exhausted || progress.error || progress.message);
      }
      return true;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accounts, filter, search]);

  const signed = accounts.filter((a) => a.observation?.checked_today).length;
  const rewards = accounts.filter((a) => a.observation?.claimed).length;

  const run = async (account: SevenDayAccount, kind: 'refresh' | 'signin' | 'draw') => {
    setBusy(`${kind}-${account.id}`);
    try {
      await runSevenDay(account.id, kind);
      await load(true);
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
      await saveSevenDaySettings(form);
      setSettingsOpen(false);
      void message.success('设置已保存。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setSaving(false);
    }
  };

  const openClaim = (account: SevenDayAccount) => {
    setClaimAccount(account);
    setClaimCode('');
  };

  const handleSendCode = async () => {
    if (!claimAccount) return;
    setClaimSending(true);
    try {
      await sendSevenDaySms(claimAccount.id);
      void message.success('验证码已发送。');
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '发送失败。');
    } finally {
      setClaimSending(false);
    }
  };

  const handleClaim = async () => {
    if (!claimAccount) return;
    setBusy(`claim-${claimAccount.id}`);
    try {
      await claimSevenDay(claimAccount.id, claimCode.trim());
      setClaimAccount(null);
      void message.success('领取请求已提交。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '领取失败。');
    } finally {
      setBusy('');
    }
  };

  const columns: TableColumnsType<SevenDayAccount> = [
    {
      title: '共享账号',
      width: 160,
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
      width: 120,
      render: (_: unknown, account) => {
        const p = account.observation || {};
        if (p.checked_today) return <Tag color="success">今日已打卡</Tag>;
        if (p.completed || p.claimed) return <Tag color="success">本轮已完成</Tag>;
        if (campaign?.sold_out) return <Tag color="warning">打卡收官</Tag>;
        if (p.eligible === false) return <Tag color="warning">资格未通过</Tag>;
        return <Tag color={p.checked_today === false ? 'warning' : 'default'}>{p.checked_today === false ? '今日待打卡' : '待查询'}</Tag>;
      },
    },
    {
      title: '连续打卡',
      width: 170,
      render: (_: unknown, account) => {
        const p = account.observation || {};
        return (
          <Flex vertical gap={2}>
            <Text strong>{p.days === null || p.days === undefined ? '—' : p.days} / 7 天</Text>
            <Text type="secondary">累计 {p.total_amount === null || p.total_amount === undefined ? '—' : p.total_amount} 元</Text>
          </Flex>
        );
      },
    },
    {
      title: '红包',
      width: 130,
      render: (_: unknown, account) => {
        const p = account.observation || {};
        if (p.claimed) return <Tag color="success">已领取</Tag>;
        if (campaign?.sold_out) return <Tag color="warning">红包已抢完</Tag>;
        if (p.completed) return <Tag color="warning">待短信领取</Tag>;
        if (p.eligible === false) return <Tag color="warning">暂不可参与</Tag>;
        return <Tag>待满 7 天</Tag>;
      },
    },
    {
      title: '夺宝',
      width: 150,
      render: (_: unknown, account) => {
        const p = account.observation || {};
        const prize = prizeName(p.draw_prize);
        return (
          <Flex vertical gap={2}>
            <Tag color={p.chances === 0 ? 'success' : p.eligible === false ? 'warning' : p.chances && p.chances > 0 ? 'gold' : 'default'}>
              {p.chances === 0
                ? '今日机会已用完'
                : p.eligible === false
                  ? '暂不可参与'
                  : p.chances && p.chances > 0
                    ? `剩余 ${p.chances} 次`
                    : '待查询'}
            </Tag>
            {prize && <Text>{prize}</Text>}
          </Flex>
        );
      },
    },
    {
      title: '最近',
      width: 200,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text type="secondary">{fmtDate(account.last_run)}</Text>
          <Text>{account.running ? '正在核对并执行…' : account.message || account.observation?.message || '等待自动检查'}</Text>
        </Flex>
      ),
    },
    {
      title: '操作',
      width: 260,
      render: (_: unknown, account) => {
        const p = account.observation || {};
        const blockedBase = !campaign?.active || account.status !== 'active' || account.running || busy.endsWith(account.id);
        const blocked = blockedBase || p.eligible === false;
        return (
          <Space size={4} wrap>
            <Button
              size="small"
              disabled={blockedBase || Boolean(campaign?.sold_out || p.checked_today || p.completed || p.claimed)}
              onClick={() => void run(account, 'signin')}
            >
              打卡
            </Button>
            {!campaign?.sold_out && p.completed && !p.claimed && (
              <Button size="small" type="primary" disabled={blocked} onClick={() => openClaim(account)}>
                领红包
              </Button>
            )}
            <Button size="small" disabled={blocked || p.chances === 0} onClick={() => void run(account, 'draw')}>
              夺宝
            </Button>
            <Button size="small" loading={busy === `refresh-${account.id}`} onClick={() => void run(account, 'refresh')}>
              查询
            </Button>
          </Space>
        );
      },
    },
  ];

  return (
    <WorkspaceShell title="7日打卡分百万">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              {campaign?.title || '7日打卡分百万'}
            </Title>
            <Text type="secondary">
              打卡 {data?.settings?.signin_enabled ? `${data.settings.signin_time} 起自动检查` : '未开启'} · 夺宝{' '}
              {data?.settings?.draw_enabled ? '每天 00:00 自动参与' : '未开启'}
            </Text>
          </div>
          <Space wrap>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
              刷新
            </Button>
            <Button icon={<SettingOutlined />} disabled={campaign?.ended} onClick={openSettings}>
              自动设置
            </Button>
          </Space>
        </Flex>

        {data?.warning && <Alert type="warning" showIcon message={data.warning} />}
        {campaign?.ended && (
          <Alert type="info" showIcon message="活动已结束" description="自动任务已停止，已有记录仍可在下方查看。" />
        )}
        {campaign?.notice && <Alert type="info" showIcon message={campaign.notice} />}

        <Card>
          <Flex justify="space-between" wrap gap={12} style={{ marginBottom: 12 }}>
            <div>
              <Text strong style={{ fontSize: 16 }}>
                共享账号
              </Text>
              <Text type="secondary" style={{ display: 'block' }}>
                显示 {visible.length} / {accounts.length} 个 · 今日已打卡 {signed} 个 · 红包已领 {rewards} 个
              </Text>
            </div>
            <Space wrap>
              <Select<FilterKey>
                value={filter}
                onChange={setFilter}
                style={{ width: 150 }}
                options={[
                  { value: 'all', label: '全部账号' },
                  { value: 'signin', label: '今日待打卡' },
                  { value: 'claim', label: '待领红包' },
                  { value: 'draw', label: '可夺宝' },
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
          <Table<SevenDayAccount>
            rowKey="id"
            size="small"
            pagination={false}
            loading={loading && !data}
            dataSource={visible}
            columns={columns}
            scroll={{ x: 1150 }}
            locale={{
              emptyText: (
                <Empty
                  description={
                    accounts.length ? '当前筛选下没有账号。' : '共享账号池为空，请从左侧“账号管理”登录账号。'
                  }
                />
              ),
            }}
          />
        </Card>

        {campaign?.rules_text && (
          <Card size="small" title="活动规则">
            <Text type="secondary">{campaign.rules_text}</Text>
          </Card>
        )}
      </Flex>

      <Modal
        open={settingsOpen}
        title="自动任务设置"
        onCancel={() => setSettingsOpen(false)}
        onOk={() => void handleSaveSettings()}
        okText="保存设置"
        cancelText="取消"
        confirmLoading={saving}
      >
        <Flex vertical gap={12}>
          <Flex justify="space-between" align="center">
            <Text strong>每日自动打卡</Text>
            <Switch
              checked={form.signin_enabled}
              onChange={(checked) => setForm((prev) => ({ ...prev, signin_enabled: checked }))}
            />
          </Flex>
          <div>
            <Text>打卡开始时间</Text>
            <Input
              type="time"
              value={form.signin_time}
              onChange={(event) => setForm((prev) => ({ ...prev, signin_time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
          <Flex justify="space-between" align="center">
            <Text strong>每日自动夺宝</Text>
            <Switch
              checked={form.draw_enabled}
              onChange={(checked) => setForm((prev) => ({ ...prev, draw_enabled: checked }))}
            />
          </Flex>
          <Flex gap={12} wrap>
            <div>
              <Text>连发次数</Text>
              <InputNumber
                min={1}
                value={form.burst_count}
                onChange={(value) => setForm((prev) => ({ ...prev, burst_count: Number(value) || 1 }))}
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
            <div>
              <Text>连发间隔（秒）</Text>
              <InputNumber
                min={0.1}
                step={0.1}
                value={form.burst_interval}
                onChange={(value) => setForm((prev) => ({ ...prev, burst_interval: Number(value) || 0.1 }))}
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
            <div>
              <Text>重试间隔（分钟）</Text>
              <InputNumber
                min={1}
                value={form.retry_interval_minutes}
                onChange={(value) =>
                  setForm((prev) => ({ ...prev, retry_interval_minutes: Number(value) || 1 }))
                }
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
            <div>
              <Text>每日最多尝试</Text>
              <InputNumber
                min={1}
                value={form.max_attempts}
                onChange={(value) => setForm((prev) => ({ ...prev, max_attempts: Number(value) || 1 }))}
                style={{ display: 'block', marginTop: 4 }}
              />
            </div>
          </Flex>
        </Flex>
      </Modal>

      <Modal
        open={Boolean(claimAccount)}
        title="领取红包"
        onCancel={() => setClaimAccount(null)}
        onOk={() => void handleClaim()}
        okText="领取"
        cancelText="取消"
        confirmLoading={busy === `claim-${claimAccount?.id}`}
      >
        <Flex vertical gap={12}>
          <Text type="secondary">
            {claimAccount ? `${claimAccount.name || claimAccount.phone_masked} · 需短信验证码领取` : ''}
          </Text>
          <Space>
            <Button loading={claimSending} onClick={() => void handleSendCode()}>
              发送验证码
            </Button>
            <Input
              value={claimCode}
              onChange={(event) => setClaimCode(event.target.value)}
              placeholder="输入验证码"
              style={{ width: 180 }}
            />
          </Space>
        </Flex>
      </Modal>
    </WorkspaceShell>
  );
}
