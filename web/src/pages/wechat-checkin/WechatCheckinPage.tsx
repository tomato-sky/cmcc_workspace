import { PlusOutlined, ReloadOutlined, SettingOutlined } from '@ant-design/icons';
import {
  Alert,
  App,
  Button,
  Card,
  Empty,
  Flex,
  Input,
  Modal,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  addWechatCheckinAccount,
  fetchWechatCheckinStatus,
  loginWechatCheckin,
  removeWechatCheckinAccount,
  runWechatCheckin,
  saveWechatCheckinSettings,
  sendWechatCheckinSms,
} from '../../api/wechatCheckin';
import type { WechatCheckinAccount, WechatCheckinStatus } from '../../api/wechatCheckin';
import { WorkspaceShell } from '../../shell/WorkspaceShell';

const { Text, Title } = Typography;

const STATE_NAMES: Record<string, string> = {
  login_required: '渠道待登录',
  ready: '已登录',
  running: '正在检查',
  queued: '等待检查',
  signed: '今日已签到',
  completed: '本周期已完成',
  unsigned: '今日未签到',
  unknown: '尚未查询',
  failed: '检查失败',
  error: '检查失败',
  ineligible: '不符合活动资格',
  rate_limited: '请求频繁',
  uncertain: '结果待核实',
  unknown_result: '结果待核实',
};

function fmtDate(value?: string): string {
  if (!value) return '—';
  const stamp = Date.parse(value);
  if (!Number.isFinite(stamp)) return value;
  return new Date(stamp).toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function stateOf(account: WechatCheckinAccount): string {
  return account.activity_state || 'unknown';
}

const ATTENTION_STATES = [
  'login_required',
  'failed',
  'error',
  'ineligible',
  'rate_limited',
  'uncertain',
  'unknown_result',
];

type FilterKey = 'all' | 'signed' | 'unsigned' | 'attention';

export function WechatCheckinPage() {
  const { message } = App.useApp();
  const [data, setData] = useState<WechatCheckinStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [filter, setFilter] = useState<FilterKey>('all');
  const [search, setSearch] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsForm, setSettingsForm] = useState({ enabled: true, time: '08:00' });
  const [saving, setSaving] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [addForm, setAddForm] = useState({ phone: '', label: '', shared_id: '' });
  const [adding, setAdding] = useState(false);
  const [loginAccount, setLoginAccount] = useState<WechatCheckinAccount | null>(null);
  const [loginCode, setLoginCode] = useState('');
  const [smsStatus, setSmsStatus] = useState('');
  const [smsDeadline, setSmsDeadline] = useState(0);
  const [smsBusy, setSmsBusy] = useState(false);
  const [historyAccount, setHistoryAccount] = useState<WechatCheckinAccount | null>(null);
  const [, forceTick] = useState(0);
  const initialized = useRef(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const result = await fetchWechatCheckinStatus();
      setData(result);
      if (!initialized.current) {
        initialized.current = true;
        if (result.settings) setSettingsForm(result.settings);
      }
    } catch (err) {
      if (!silent) void message.error(err instanceof Error ? err.message : '读取微信渠道签到状态失败。');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(true), 15000);
    const tick = window.setInterval(() => forceTick((n) => n + 1), 1000);
    return () => {
      window.clearInterval(timer);
      window.clearInterval(tick);
    };
  }, [load]);

  const accounts = data?.accounts ?? [];
  const visible = useMemo(() => {
    const keyword = search.trim().toLocaleLowerCase();
    return accounts.filter((account) => {
      if (keyword && !`${account.label || ''} ${account.phone_masked || ''}`.toLocaleLowerCase().includes(keyword)) {
        return false;
      }
      if (filter === 'signed') return account.today_signed === true;
      if (filter === 'unsigned') {
        return account.today_signed === false && !account.cycle_complete && stateOf(account) !== 'completed';
      }
      if (filter === 'attention') return ATTENTION_STATES.includes(stateOf(account));
      return true;
    });
  }, [accounts, filter, search]);

  const signed = accounts.filter((a) => a.today_signed === true).length;
  const needLogin = accounts.filter((a) => stateOf(a) === 'login_required').length;

  const run = async (account: WechatCheckinAccount, kind: 'refresh' | 'signin') => {
    setBusy(`${kind}-${account.id}`);
    try {
      await runWechatCheckin(account.id, kind);
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '操作失败。');
    } finally {
      setBusy('');
    }
  };

  const handleRefresh = async () => {
    setLoading(true);
    try {
      await load(true);
      const targets = accounts.filter((a) => (data?.independent ? stateOf(a) !== 'login_required' : a.status === 'active'));
      for (const account of targets) {
        await runWechatCheckin(account.id, 'refresh').catch(() => undefined);
      }
      await load(true);
    } finally {
      setLoading(false);
    }
  };

  const handleRemove = (account: WechatCheckinAccount) => {
    Modal.confirm({
      title: `移除 ${account.label || account.phone_masked}？`,
      okText: '移除',
      cancelText: '取消',
      onOk: async () => {
        try {
          const result = await removeWechatCheckinAccount(account.id);
          void message.success(result.message || '已移除号码。');
          await load(true);
        } catch (err) {
          void message.error(err instanceof Error ? err.message : '移除失败。');
        }
      },
    });
  };

  const openSettings = () => {
    if (data?.settings) setSettingsForm(data.settings);
    setSettingsOpen(true);
  };

  const handleSaveSettings = async () => {
    setSaving(true);
    try {
      await saveWechatCheckinSettings(settingsForm);
      setSettingsOpen(false);
      void message.success('自动签到设置已保存。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setSaving(false);
    }
  };

  const openAdd = () => {
    setAddForm({ phone: '', label: '', shared_id: '' });
    setAddOpen(true);
  };

  const handleAdd = async () => {
    setAdding(true);
    try {
      const result = await addWechatCheckinAccount(addForm);
      setAddOpen(false);
      void message.success(result.message || '手机号已添加。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '添加失败。');
    } finally {
      setAdding(false);
    }
  };

  const openLogin = (account: WechatCheckinAccount) => {
    setLoginAccount(account);
    setLoginCode('');
    setSmsStatus('请点击“获取验证码”主动发送本渠道登录短信。');
  };

  const handleSendSms = async () => {
    if (!loginAccount || smsBusy) return;
    setSmsBusy(true);
    try {
      const result = await sendWechatCheckinSms(loginAccount.id);
      setSmsDeadline(Date.now() + (result.retry_after ?? 60) * 1000);
      setSmsStatus(result.message || '验证码已发送，请填写本次收到的验证码。');
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '发送验证码失败。');
    } finally {
      setSmsBusy(false);
    }
  };

  const handleLogin = async () => {
    if (!loginAccount) return;
    setBusy(`login-${loginAccount.id}`);
    try {
      await loginWechatCheckin(loginAccount.id, loginCode.trim());
      setLoginCode('');
      setLoginAccount(null);
      void message.success('本渠道登录已恢复，将按自动设置核对今天的签到。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '登录失败。');
    } finally {
      setBusy('');
    }
  };

  const remaining = Math.max(0, Math.ceil((smsDeadline - Date.now()) / 1000));

  const columns: TableColumnsType<WechatCheckinAccount> = [
    {
      title: '账号',
      width: 180,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text strong>{account.label || account.phone_masked}</Text>
          <Text type="secondary">{account.phone_masked}</Text>
          {account.status === 'login_required' && <Text type="danger">共享 APP 登录需恢复</Text>}
        </Flex>
      ),
    },
    {
      title: '今日',
      width: 150,
      render: (_: unknown, account) => {
        const state = stateOf(account);
        const complete = account.cycle_complete === true || state === 'completed';
        let tag = <Tag>尚未查询</Tag>;
        if (account.today_signed === true) tag = <Tag color="success">今日已签到</Tag>;
        else if (complete) tag = <Tag color="success">本周期已完成</Tag>;
        else if (account.today_signed === false) tag = <Tag color="warning">今日未签到</Tag>;
        return (
          <Flex vertical gap={2}>
            {tag}
            {state === 'login_required' ? (
              <Text type="secondary">本渠道需要单独登录</Text>
            ) : ATTENTION_STATES.includes(state) || ['running', 'queued'].includes(state) ? (
              <Text type="secondary">{STATE_NAMES[state] || state}</Text>
            ) : null}
          </Flex>
        );
      },
    },
    {
      title: '本渠道累计次数',
      width: 170,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text strong>
            {account.marked_times ?? '—'} / {account.total_times ?? '—'}
          </Text>
          {(account.prizes || [])
            .filter((p) => p.status === 'UNUSED' || p.status === 'USED')
            .map((prize, idx) => (
              <Text key={idx} type="secondary">
                {prize.name}
                {prize.status === 'USED' ? ' · 已使用' : ''}
              </Text>
            ))}
        </Flex>
      ),
    },
    {
      title: '最近',
      width: 230,
      render: (_: unknown, account) => (
        <Flex vertical gap={2}>
          <Text type="secondary">{fmtDate(account.last_at)}</Text>
          <Text>{account.message || '尚未核对官方签到进度'}</Text>
        </Flex>
      ),
    },
    {
      title: '下次自动签到',
      width: 180,
      render: (_: unknown, account) => (
        <Text>{data?.settings?.enabled ? fmtDate(account.next_run_at) : '自动签到未开启'}</Text>
      ),
    },
    {
      title: '操作',
      width: 280,
      render: (_: unknown, account) => {
        const state = stateOf(account);
        const complete = account.cycle_complete === true || state === 'completed';
        const isBusy = busy.endsWith(account.id);
        return (
          <Space size={4} wrap>
            <Button
              size="small"
              loading={busy === `refresh-${account.id}`}
              disabled={isBusy}
              onClick={() => void run(account, 'refresh')}
            >
              查询
            </Button>
            {state === 'login_required' || account.activity_login_required ? (
              <Button size="small" type="primary" disabled={isBusy} onClick={() => openLogin(account)}>
                短信登录
              </Button>
            ) : (
              <Button
                size="small"
                disabled={isBusy || complete || account.today_signed === true || state === 'ineligible'}
                loading={busy === `signin-${account.id}`}
                onClick={() => void run(account, 'signin')}
              >
                签到
              </Button>
            )}
            <Button size="small" onClick={() => setHistoryAccount(account)}>
              记录
            </Button>
            {data?.independent && (
              <Button size="small" danger onClick={() => handleRemove(account)}>
                移除
              </Button>
            )}
          </Space>
        );
      },
    },
  ];

  return (
    <WorkspaceShell title="微信渠道签到">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              微信渠道签到
            </Title>
            <Text type="secondary">
              {data?.settings?.enabled ? `每天 ${data.settings.time} 起` : '自动签到已关闭'}
            </Text>
          </div>
          <Space wrap>
            <Button icon={<PlusOutlined />} onClick={openAdd}>
              添加手机号
            </Button>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void handleRefresh()}>
              刷新
            </Button>
            <Button icon={<SettingOutlined />} onClick={openSettings}>
              自动设置
            </Button>
          </Space>
        </Flex>

        {data?.warning && <Alert type="warning" showIcon message={data.warning} />}

        <Card>
          <Flex gap={24} wrap>
            <Statistic title="今日已签到" value={signed} />
            <Statistic title="渠道待登录" value={needLogin} />
            <Statistic title="账号总数" value={accounts.length} />
            <Statistic
              title="自动签到时间"
              value={data?.settings?.enabled ? data.settings.time : '已关闭'}
            />
          </Flex>
        </Card>

        <Card>
          <Flex justify="space-between" wrap gap={12} style={{ marginBottom: 12 }}>
            <div>
              <Text strong style={{ fontSize: 16 }}>
                共享账号
              </Text>
              <Text type="secondary" style={{ display: 'block' }}>
                显示 {visible.length} / {accounts.length} 个账号 · 今日已签到 {signed} 个
              </Text>
            </div>
            <Space wrap>
              <Select<FilterKey>
                value={filter}
                onChange={setFilter}
                style={{ width: 140 }}
                options={[
                  { value: 'all', label: '全部账号' },
                  { value: 'signed', label: '今日已签到' },
                  { value: 'unsigned', label: '今日未签到' },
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
          <Table<WechatCheckinAccount>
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
                    accounts.length
                      ? '当前筛选下没有账号。'
                      : data?.independent
                        ? '尚未添加微信渠道手机号，请点击上方“添加手机号”。'
                        : '共享账号池为空，请先从左侧“账号管理”添加账号。'
                  }
                />
              ),
            }}
          />
          <Text type="secondary" style={{ display: 'block', marginTop: 8 }}>
            北京时间 · 最近同步 {fmtDate(data?.server_time)}
          </Text>
        </Card>
      </Flex>

      <Modal
        open={settingsOpen}
        title="自动签到设置"
        onCancel={() => setSettingsOpen(false)}
        onOk={() => void handleSaveSettings()}
        okText="保存设置"
        cancelText="取消"
        confirmLoading={saving}
      >
        <Flex vertical gap={12}>
          <Flex justify="space-between" align="center">
            <Text strong>每日自动签到</Text>
            <Switch
              checked={settingsForm.enabled}
              onChange={(checked) => setSettingsForm((prev) => ({ ...prev, enabled: checked }))}
            />
          </Flex>
          <div>
            <Text>每日开始时间（北京时间）</Text>
            <Input
              type="time"
              value={settingsForm.time}
              onChange={(event) => setSettingsForm((prev) => ({ ...prev, time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
        </Flex>
      </Modal>

      <Modal
        open={addOpen}
        title="添加微信渠道手机号"
        onCancel={() => setAddOpen(false)}
        onOk={() => void handleAdd()}
        okText="添加"
        cancelText="取消"
        confirmLoading={adding}
      >
        <Flex vertical gap={12}>
          {(data?.shared_references || []).length > 0 && (
            <div>
              <Text>从共享账号选择（可选）</Text>
              <Select
                style={{ width: '100%', marginTop: 4 }}
                value={addForm.shared_id || ''}
                onChange={(value) => setAddForm((prev) => ({ ...prev, shared_id: value }))}
                options={[
                  { value: '', label: '手动输入手机号' },
                  ...(data?.shared_references || []).map((ref) => ({
                    value: ref.id,
                    label: `${ref.label} · ${ref.phone_masked}`,
                  })),
                ]}
              />
            </div>
          )}
          <div>
            <Text>手机号</Text>
            <Input
              value={addForm.phone}
              onChange={(event) => setAddForm((prev) => ({ ...prev, phone: event.target.value }))}
              placeholder="11 位手机号"
              style={{ marginTop: 4 }}
            />
          </div>
          <div>
            <Text>备注（可选）</Text>
            <Input
              value={addForm.label}
              onChange={(event) => setAddForm((prev) => ({ ...prev, label: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
        </Flex>
      </Modal>

      <Modal
        open={Boolean(loginAccount)}
        title={`短信登录${loginAccount ? ` · ${loginAccount.label || loginAccount.phone_masked}` : ''}`}
        onCancel={() => setLoginAccount(null)}
        onOk={() => void handleLogin()}
        okText="登录"
        cancelText="取消"
        confirmLoading={busy === `login-${loginAccount?.id}`}
      >
        <Flex vertical gap={12}>
          <Text type="secondary">{smsStatus}</Text>
          <Space>
            <Button
              onClick={() => void handleSendSms()}
              loading={smsBusy}
              disabled={remaining > 0}
            >
              {remaining > 0 ? `${remaining} 秒后重发` : '获取验证码'}
            </Button>
            <Input
              value={loginCode}
              onChange={(event) => setLoginCode(event.target.value)}
              placeholder="输入短信验证码"
              style={{ width: 180 }}
            />
          </Space>
        </Flex>
      </Modal>

      <Modal
        open={Boolean(historyAccount)}
        title={`执行记录${historyAccount ? ` · ${historyAccount.label || historyAccount.phone_masked}` : ''}`}
        footer={null}
        onCancel={() => setHistoryAccount(null)}
      >
        {(historyAccount?.records ?? []).length === 0 ? (
          <Text type="secondary">暂无本渠道执行记录。</Text>
        ) : (
          <Flex vertical gap={8}>
            {[...(historyAccount!.records || [])].reverse().map((record, index) => (
              <div key={index} style={{ borderBottom: '1px solid var(--ws-border, #f0f0f0)', paddingBottom: 8 }}>
                <Flex justify="space-between">
                  <Text type="secondary">{fmtDate(record.time || record.at)}</Text>
                  <Tag color={record.state === 'signed' ? 'success' : 'default'}>
                    {STATE_NAMES[record.state || ''] || record.state || '执行记录'}
                  </Tag>
                </Flex>
                <Text>{record.message}</Text>
              </div>
            ))}
          </Flex>
        )}
      </Modal>
    </WorkspaceShell>
  );
}
