import { ReloadOutlined, SendOutlined, SettingOutlined } from '@ant-design/icons';
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  Input,
  InputNumber,
  List,
  Modal,
  Row,
  Space,
  Statistic,
  Switch,
  Tag,
  Typography,
} from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  fetchKoulingStatus,
  runKouling,
  saveKoulingSettings,
} from '../../api/lingxiKouling';
import type { KoulingAccount, KoulingStatus } from '../../api/lingxiKouling';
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

function labelOf(account?: KoulingAccount): string {
  if (!account) return '请选择账号';
  return account.name && account.phone_masked && !account.phone_masked.endsWith(account.name)
    ? `${account.name} · ${account.phone_masked}`
    : account.phone_masked || account.id;
}

function badgeOf(account?: KoulingAccount): { text: string; color: string } {
  if (!account) return { text: '未选择', color: 'default' };
  if (account.status !== 'active') return { text: '需登录', color: 'warning' };
  if (account.pending) return { text: '结果待核实', color: 'warning' };
  const code = account.observation?.code;
  if (!code) return { text: '未查询', color: 'default' };
  if (code === 'WON') return { text: '本期已中奖', color: 'success' };
  if (code === 'SUCCESS') return { text: '可参与', color: 'blue' };
  if (account.saved_word?.word) return { text: '已保存待抢', color: 'blue' };
  if (code === 'HAVE_NEW' || code === 'NOT_HAVE_NEW') return { text: '暂未发布', color: 'default' };
  return { text: account.observation?.state_label || code, color: 'default' };
}

export function LingxiKoulingPage() {
  const { message } = App.useApp();
  const [data, setData] = useState<KoulingStatus | null>(null);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<KoulingStatus['settings']>({
    enabled: true,
    fetch_time: '09:00:00',
    submit_time: '09:59:50',
    repeat_count: 8,
    interval: 2,
  });
  const initialized = useRef(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const result = await fetchKoulingStatus();
      setData(result);
      if (!initialized.current) {
        initialized.current = true;
        if (result.settings) setForm(result.settings);
      }
      setSelected((prev) => {
        if (result.accounts.some((a) => a.id === prev)) return prev;
        const active = result.accounts.find((a) => a.status === 'active') || result.accounts[0];
        return active?.id || '';
      });
    } catch (err) {
      if (!silent) void message.error(err instanceof Error ? err.message : '读取灵犀口令红包状态失败。');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(true), 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  const account = useMemo(() => data?.accounts.find((a) => a.id === selected), [data, selected]);
  const obs = account?.observation;
  const savedWord = account?.saved_word;
  const cfg = { ...form, ...(data?.settings || {}) };
  const activeAccount = Boolean(account && account.status === 'active');
  const accountBusy = Boolean(!activeAccount || account?.running || busy.endsWith(selected) || busy === 'all');

  const canClaim = !accountBusy && !account?.pending && (!obs || obs.code === 'SUCCESS');
  const canBurst =
    !accountBusy &&
    !account?.pending &&
    (Boolean(savedWord?.word) || !obs || obs.code === 'SUCCESS' || (obs.code === 'HAVE_NEW' && Boolean(obs.preview_word)));

  const run = async (kind: 'refresh' | 'prepare' | 'claim' | 'burst', all = false) => {
    const key = all ? 'all' : selected;
    setBusy(key);
    try {
      const result = await runKouling(kind, all ? null : selected);
      if (result?.message) void message.success(result.message);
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
      const result = await saveKoulingSettings({
        ...form,
        fetch_time: form.fetch_time.length === 5 ? `${form.fetch_time}:00` : form.fetch_time,
      });
      if (result?.message) void message.success(result.message);
      setSettingsOpen(false);
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setSaving(false);
    }
  };

  const displayWord = obs?.word || savedWord?.word || obs?.preview_word || '';
  const currentPrizes = obs?.win_records || [];
  const historyPrizes = obs?.history_records || [];

  const hint = account?.pending
    ? account.pending_detail?.word
      ? `上次已提交口令「${account.pending_detail.word}」，正在等待官方获奖记录确认；请点“仅复查状态”或在 APP 核对，不会自动重发。`
      : '上次提交结果待核实，请点“仅复查状态”核对官方记录。'
    : savedWord?.word && obs?.code !== 'WON'
      ? cfg.enabled
        ? `已保存今日口令「${savedWord.word}」（${savedWord.token_ready ? '灵犀凭据已就绪' : '到达发送时间自动校验凭据'}），将于 ${cfg.submit_time} 自动发送 ${cfg.repeat_count} 次（间隔 ${cfg.interval} 秒）。`
        : `已保存今日口令「${savedWord.word}」（${savedWord.token_ready ? '灵犀凭据已就绪' : '到达发送时间自动校验凭据'}）。`
      : obs?.next_hint
        ? `${obs.state_label} · ${obs.next_hint}`
        : obs
          ? `当前官方状态：${obs.state_label}（仅以独立活动记录确认奖品）。`
          : '先查询官方当期口令状态，提前保存口令供定时或手动参与。';

  return (
    <WorkspaceShell title="灵犀口令红包">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              {data?.campaign?.title || '灵犀口令红包'}
            </Title>
            <Text type="secondary">
              {cfg.enabled
                ? `自动计划：${cfg.fetch_time} 提前取词保存 → ${cfg.submit_time} 自动发送 ${cfg.repeat_count} 次（间隔 ${cfg.interval} 秒），活动时段 10:00—23:00。`
                : '已暂停自动参与；可随时手动刷新取词、单次发送或按配置多次参与。'}
            </Text>
          </div>
          <Space wrap>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
              刷新状态
            </Button>
            <Button icon={<SettingOutlined />} onClick={openSettings}>
              自动设置
            </Button>
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={busy === 'all'}
              disabled={!data?.accounts?.some((a) => a.status === 'active')}
              onClick={() => void run('burst', true)}
            >
              全部账号多次参与
            </Button>
          </Space>
        </Flex>

        {data?.warning && <Alert type="warning" showIcon message={data.warning} />}

        <Row gutter={16} wrap>
          <Col xs={24} lg={6}>
            <Card size="small" title={`共享账号 ${data?.accounts?.length ?? 0}`}>
              <Flex vertical gap={6}>
                {(data?.accounts ?? []).map((acc) => (
                  <Button
                    key={acc.id}
                    type={acc.id === selected ? 'primary' : 'default'}
                    block
                    onClick={() => {
                      setSelected(acc.id);
                      if (acc.status === 'active') void run('refresh');
                    }}
                    style={{ textAlign: 'left', height: 'auto', padding: '6px 10px' }}
                  >
                    <Flex vertical align="flex-start" style={{ lineHeight: 1.3 }}>
                      <Text strong style={{ color: 'inherit' }}>
                        {acc.name || (acc.phone_masked || '').slice(-4)}
                      </Text>
                      <Text style={{ color: 'inherit', fontSize: 12 }}>
                        {acc.status !== 'active'
                          ? '需登录'
                          : acc.running
                            ? '执行中'
                            : acc.pending
                              ? '待核实'
                              : acc.saved_word?.word
                                ? '已存口令'
                                : '已登录'}{' '}
                        · {acc.phone_masked}
                      </Text>
                    </Flex>
                  </Button>
                ))}
                {(data?.accounts ?? []).length === 0 && <Empty description="共享账号池为空" />}
              </Flex>
            </Card>
          </Col>
          <Col xs={24} lg={18}>
            <Flex vertical gap={16}>
              <Card>
                <Flex justify="space-between" wrap gap={12}>
                  <div>
                    <Text type="secondary">{labelOf(account)}</Text>
                    <Title level={5} style={{ margin: '4px 0' }}>
                      {displayWord || (obs ? obs.state_label : '等待查询当期口令')}
                    </Title>
                    <Text type="secondary">{hint}</Text>
                  </div>
                  <Space>
                    {displayWord && (
                      <Button
                        size="small"
                        onClick={() => {
                          void navigator.clipboard?.writeText(displayWord);
                          void message.success('口令已复制。');
                        }}
                      >
                        复制口令
                      </Button>
                    )}
                    <Tag color={badgeOf(account).color}>{badgeOf(account).text}</Tag>
                  </Space>
                </Flex>

                <Row gutter={12} style={{ marginTop: 16 }}>
                  <Col span={8}>
                    <Statistic title="当前官方状态" value={obs ? obs.state_label : '—'} />
                  </Col>
                  <Col span={8}>
                    <Statistic title="本期获奖" value={currentPrizes.length} />
                  </Col>
                  <Col span={8}>
                    <Statistic title="历史获奖" value={historyPrizes.length} />
                  </Col>
                </Row>

                <Text type="secondary" style={{ display: 'block', margin: '12px 0' }}>
                  {account?.running
                    ? account.records?.[0]?.state === 'running'
                      ? account.records[0].message
                      : '任务已排队或正在执行，结果将自动两次复查。'
                    : account?.pending
                      ? '上次提交结果待核实，请点击“仅复查状态”核对官方记录。'
                      : account?.records?.[0]?.message || '仅按官方独立活动记录确认奖品，结果不确定时只做只读复查，绝不重发。'}
                </Text>

                <Space wrap>
                  <Button disabled={!activeAccount || busy.endsWith(selected)} loading={busy === selected} onClick={() => void run('refresh')}>
                    刷新取词
                  </Button>
                  <Button disabled={!activeAccount || busy.endsWith(selected)} onClick={() => void run('refresh')}>
                    仅复查状态
                  </Button>
                  <Button
                    type="primary"
                    disabled={!canClaim}
                    loading={busy === selected}
                    onClick={() => void run('claim')}
                  >
                    {account?.running ? '执行中…' : account?.pending ? '结果待核实（已防重发）' : '单次发送并复查'}
                  </Button>
                  <Button disabled={!canBurst} loading={busy === selected} onClick={() => void run('burst')}>
                    {account?.running ? '发送与复查中…' : `多次参与（${cfg.repeat_count}次）`}
                  </Button>
                </Space>
              </Card>

              <Row gutter={16} wrap>
                <Col xs={24} md={12}>
                  <Card title={`本期获奖记录 ${currentPrizes.length}`}>
                    {currentPrizes.length === 0 ? (
                      <Text type="secondary">
                        {activeAccount ? '本期暂无官方获奖记录。' : '请先在账号管理恢复登录。'}
                      </Text>
                    ) : (
                      <List
                        size="small"
                        dataSource={currentPrizes}
                        renderItem={(item) => (
                          <List.Item>
                            <Flex vertical>
                              <Text>{item.prizeName || '官方未提供奖品名称'}</Text>
                              <Text type="secondary">
                                {[fmtDate(item.winTime), item.lxWord ? `口令：${item.lxWord}` : '', item.useStatus || '']
                                  .filter(Boolean)
                                  .join(' · ')}
                              </Text>
                            </Flex>
                          </List.Item>
                        )}
                      />
                    )}
                  </Card>
                </Col>
                <Col xs={24} md={12}>
                  <Card title={`历史获奖记录 ${historyPrizes.length}`}>
                    {historyPrizes.length === 0 ? (
                      <Text type="secondary">
                        {activeAccount ? '暂无历史获奖记录。' : '请先在账号管理恢复登录。'}
                      </Text>
                    ) : (
                      <List
                        size="small"
                        dataSource={historyPrizes}
                        renderItem={(item) => (
                          <List.Item>
                            <Flex vertical>
                              <Text>{item.prizeName || '官方未提供奖品名称'}</Text>
                              <Text type="secondary">
                                {[fmtDate(item.winTime), item.lxWord ? `口令：${item.lxWord}` : '', item.useStatus || '']
                                  .filter(Boolean)
                                  .join(' · ')}
                              </Text>
                            </Flex>
                          </List.Item>
                        )}
                      />
                    )}
                  </Card>
                </Col>
              </Row>

              <Card title="执行记录">
                {(account?.records || []).length === 0 ? (
                  <Text type="secondary">暂无执行记录。</Text>
                ) : (
                  <Flex vertical gap={6}>
                    {(account?.records || []).slice(0, 20).map((record, index) => (
                      <div key={index}>
                        <Text type="secondary">{fmtDate(record.at)} </Text>
                        <Text type={record.state === 'error' || record.state === 'uncertain' ? 'danger' : undefined}>
                          {record.message}
                        </Text>
                      </div>
                    ))}
                  </Flex>
                )}
              </Card>

              {data?.campaign?.rules && (
                <Card size="small" title="活动规则">
                  <Text type="secondary">{data.campaign.rules}</Text>
                </Card>
              )}
            </Flex>
          </Col>
        </Row>
      </Flex>

      <Modal
        open={settingsOpen}
        title="灵犀口令红包自动设置"
        onCancel={() => setSettingsOpen(false)}
        onOk={() => void handleSaveSettings()}
        okText="保存设置"
        cancelText="取消"
        confirmLoading={saving}
      >
        <Flex vertical gap={12}>
          <Flex justify="space-between" align="center">
            <Text strong>启用自动参与</Text>
            <Switch checked={form.enabled} onChange={(checked) => setForm((p) => ({ ...p, enabled: checked }))} />
          </Flex>
          <Row gutter={12}>
            <Col span={12}>
              <Text>提前取词时间</Text>
              <Input
                type="time"
                step={1}
                value={form.fetch_time}
                onChange={(event) => setForm((p) => ({ ...p, fetch_time: event.target.value }))}
                style={{ marginTop: 4 }}
              />
            </Col>
            <Col span={12}>
              <Text>自动发送时间</Text>
              <Input
                type="time"
                value={form.submit_time}
                onChange={(event) => setForm((p) => ({ ...p, submit_time: event.target.value }))}
                style={{ marginTop: 4 }}
              />
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <Text>发送次数</Text>
              <InputNumber
                min={1}
                value={form.repeat_count}
                onChange={(value) => setForm((p) => ({ ...p, repeat_count: Number(value) || 1 }))}
                style={{ display: 'block', marginTop: 4, width: '100%' }}
              />
            </Col>
            <Col span={12}>
              <Text>发送间隔（秒）</Text>
              <InputNumber
                min={0.1}
                step={0.1}
                value={form.interval}
                onChange={(value) => setForm((p) => ({ ...p, interval: Number(value) || 0.1 }))}
                style={{ display: 'block', marginTop: 4, width: '100%' }}
              />
            </Col>
          </Row>
        </Flex>
      </Modal>
    </WorkspaceShell>
  );
}
