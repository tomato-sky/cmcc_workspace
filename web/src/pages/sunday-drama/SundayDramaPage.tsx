import { ReloadOutlined, SettingOutlined, ThunderboltOutlined } from '@ant-design/icons';
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Empty,
  Flex,
  Input,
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
  fetchDramaInvite,
  fetchDramaMembership,
  fetchDramaStatus,
  runDrama,
  saveDramaSettings,
} from '../../api/sundayDrama';
import type { DramaAccount, DramaInvitePrize, DramaStatus } from '../../api/sundayDrama';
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

function labelOf(account?: DramaAccount): string {
  if (!account) return '请选择账号';
  return account.name && account.phone_masked && !account.phone_masked.endsWith(account.name)
    ? `${account.name} · ${account.phone_masked}`
    : account.phone_masked || account.id;
}

function isSunday(): boolean {
  const day = new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Shanghai', weekday: 'short' }).format(new Date());
  return day === 'Sun';
}

export function SundayDramaPage() {
  const { message, modal } = App.useApp();
  const [data, setData] = useState<DramaStatus | null>(null);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [form, setForm] = useState<DramaStatus['settings']>({
    enabled: true,
    video_enabled: true,
    task_time: '00:05',
    draw_time: '00:10',
  });
  const [saving, setSaving] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteCommand, setInviteCommand] = useState('');
  const [inviteUrl, setInviteUrl] = useState('');
  const [invitePoster, setInvitePoster] = useState('');
  const [inviteLoading, setInviteLoading] = useState(false);
  const initialized = useRef(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const result = await fetchDramaStatus();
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
      if (!silent) void message.error(err instanceof Error ? err.message : '读取周日追剧状态失败。');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(true), 4000);
    return () => window.clearInterval(timer);
  }, [load]);

  const account = useMemo(() => data?.accounts.find((a) => a.id === selected), [data, selected]);
  const campaign = data?.campaign;
  const obs = account?.observation;
  const blocked = !account || account.status !== 'active' || !campaign?.active || account.running || account.pending || busy.endsWith(selected);

  const run = async (kind: 'refresh' | 'tasks' | 'video' | 'draw' | 'task' | 'invite_claim', extra: Record<string, unknown> = {}, all = false) => {
    const key = all ? 'all' : selected;
    setBusy(key);
    try {
      const result = await runDrama(all ? null : selected, kind, extra);
      if (result?.message) void message.success(result.message);
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '操作失败。');
    } finally {
      setBusy('');
    }
  };

  const selectAccount = (id: string) => {
    setSelected(id);
    const target = data?.accounts.find((a) => a.id === id);
    if (target?.status === 'active') void runDrama(id, 'refresh').then(() => load(true)).catch(() => undefined);
  };

  const openSettings = () => {
    if (data?.settings) setForm(data.settings);
    setSettingsOpen(true);
  };

  const handleSaveSettings = async () => {
    setSaving(true);
    try {
      await saveDramaSettings(form);
      setSettingsOpen(false);
      void message.success('设置已保存。');
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleMembership = async () => {
    if (!account) return;
    setBusy(`${selected}:membership`);
    try {
      const result = await fetchDramaMembership(selected);
      setData((prev) =>
        prev
          ? {
              ...prev,
              accounts: prev.accounts.map((a) => (a.id === selected ? { ...a, membership: result } : a)),
            }
          : prev,
      );
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '查询失败。');
    } finally {
      setBusy('');
    }
  };

  const handleInvite = async () => {
    if (!account) return;
    setInviteOpen(true);
    setInviteLoading(true);
    setInviteCommand('');
    setInviteUrl('');
    setInvitePoster('');
    try {
      const value = await fetchDramaInvite(selected);
      setInviteCommand(typeof value.command === 'string' ? value.command : JSON.stringify(value.command ?? ''));
      setInviteUrl(value.url || '');
      setInvitePoster(/^https:\/\//i.test((value.poster_url || '').trim()) ? (value.poster_url || '').trim() : '');
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '获取邀请信息失败。');
    } finally {
      setInviteLoading(false);
    }
  };

  const confirmInviteClaim = (prize: DramaInvitePrize) => {
    if (!account) return;
    modal.confirm({
      title: '确认领取邀请奖励',
      content: `${labelOf(account)} 将领取「${prize.name}」。`,
      okText: '确认领取',
      cancelText: '取消',
      onOk: () => run('invite_claim', { prize_id: String(prize.id), confirmed: true }),
    });
  };

  const tasks = obs?.tasks || [];
  const doneTasks = tasks.filter((t) => t.taskStage === 'DONE').length;
  const invite = obs?.invite;
  const inviteCount = invite?.count ?? 0;
  const inviteClaimed = Boolean((invite?.prizes || []).some((p) => ['USED', 'UNUSED'].includes(p.useStatus || '')));

  const copyText = async (text: string, tip: string) => {
    try {
      await navigator.clipboard.writeText(text);
      void message.success(tip);
    } catch {
      void message.error('复制失败，请手动复制。');
    }
  };

  return (
    <WorkspaceShell title="周日追剧盛宴">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              {campaign?.title || '周日追剧盛宴'}
            </Title>
            <Text type="secondary">
              {campaign?.end_at
                ? `规则期限：${(campaign.start_at || '').slice(0, 10)} 至 ${(campaign.end_at || '').slice(0, 10)} · 以最新官方规则为准`
                : '正在读取活动规则…'}
            </Text>
          </div>
          <Space wrap>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
              刷新进度
            </Button>
            <Button icon={<SettingOutlined />} onClick={openSettings}>
              自动设置
            </Button>
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={busy === 'all'}
              disabled={!campaign?.active}
              onClick={() => void run('tasks', {}, true)}
            >
              全部账号执行
            </Button>
          </Space>
        </Flex>

        {campaign?.announcement && <Alert type="info" showIcon message={campaign.announcement} />}

        <Row gutter={16} wrap>
          <Col xs={24} lg={6}>
            <Card size="small" title={`共享账号 ${data?.accounts?.length ?? 0}`}>
              <Flex vertical gap={6}>
                {(data?.accounts ?? []).map((acc) => (
                  <Button
                    key={acc.id}
                    type={acc.id === selected ? 'primary' : 'default'}
                    block
                    onClick={() => selectAccount(acc.id)}
                    style={{ textAlign: 'left', height: 'auto', padding: '6px 10px' }}
                  >
                    <Flex vertical align="flex-start" style={{ lineHeight: 1.3 }}>
                      <Text strong style={{ color: 'inherit' }}>
                        {acc.name || (acc.phone_masked || '').slice(-4)}
                      </Text>
                      <Text style={{ color: 'inherit', fontSize: 12 }}>
                        {acc.status === 'active' ? (acc.running ? '执行中' : '已登录') : '需登录'} · {acc.phone_masked}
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
                      攒机会，周日抽好礼
                    </Title>
                    <Text type="secondary">
                      {campaign?.ended
                        ? '活动已结束，保留已有记录'
                        : isSunday()
                          ? '今天为周日，抽奖机会将在周一 00:00 清零'
                          : '每周日开放抽奖 · 机会每周一 00:00 清零'}
                    </Text>
                  </div>
                  <Space wrap>
                    <Button disabled={blocked} loading={busy === selected} onClick={() => void run('tasks')}>
                      {account?.running ? '任务执行中…' : '完成可做任务'}
                    </Button>
                    <Button
                      disabled={blocked || !isSunday() || !((obs?.remaining?.remain ?? 0) > 0)}
                      onClick={() => void run('draw')}
                    >
                      周日抽奖
                    </Button>
                  </Space>
                </Flex>

                <Row gutter={12} style={{ marginTop: 16 }}>
                  <Col span={8}>
                    <Statistic title="剩余抽奖机会" value={obs?.remaining?.remain ?? '—'} />
                  </Col>
                  <Col span={8}>
                    <Statistic
                      title="今日视频次数"
                      value={obs ? `${obs.video?.doneDayCount ?? 0} / ${obs.video?.canDayCount ?? 0}` : '—'}
                    />
                  </Col>
                  <Col span={8}>
                    <Statistic
                      title="本周视频次数"
                      value={obs ? `${obs.video?.doneWeekCount ?? 0} / ${obs.video?.canWeekCount ?? 0}` : '—'}
                    />
                  </Col>
                </Row>

                <Text type="secondary" style={{ display: 'block', margin: '12px 0' }}>
                  {account?.running
                    ? account.records?.[0]?.message || '任务已排队或正在执行，结果将自动核对。'
                    : account?.pending
                      ? '上次提交结果待核实，请刷新查询。'
                      : account?.records?.[0]?.message || '自动执行已接通的免费任务；付费、邀请领奖需单独处理。'}
                </Text>

                <Space wrap>
                  <Button
                    disabled={
                      !account ||
                      account.status !== 'active' ||
                      !campaign?.active ||
                      !obs ||
                      (obs.video?.doneDayCount ?? 0) >= (obs.video?.canDayCount ?? 0)
                    }
                    onClick={() => void run('video')}
                  >
                    执行 5 分钟视频任务
                  </Button>
                  <Button
                    disabled={!account || account.status !== 'active' || !campaign?.active || !obs?.invite?.session}
                    onClick={() => void handleInvite()}
                  >
                    获取邀请口令与海报
                  </Button>
                  <Button
                    disabled={!account || account.status !== 'active' || busy.endsWith(`${selected}:membership`)}
                    loading={busy === `${selected}:membership`}
                    onClick={() => void handleMembership()}
                  >
                    查询现有订购
                  </Button>
                </Space>
              </Card>

              <Card title="每周领机会任务" extra={<Text type="secondary">{tasks.length ? `${doneTasks} / ${tasks.length}` : '—'}</Text>}>
                {tasks.length === 0 ? (
                  <Empty description={account?.status === 'active' ? '查询后显示当前账号的官方任务。' : '请先在账号管理恢复登录。'} />
                ) : (
                  <Flex vertical gap={8}>
                    {tasks.map((task) => {
                      const done = task.taskStage === 'DONE';
                      const ready = task.taskStage === 'WAIT_RECEIVE';
                      const restricted = task.qualification === 'ineligible';
                      const waiting = task.qualification === 'waiting';
                      const stateText = done
                        ? '本周已完成'
                        : ready
                          ? '奖励待领取'
                          : restricted
                            ? '当前不符资格'
                            : waiting
                              ? '等待处理'
                              : task.automatic
                                ? '可自动完成'
                                : '尚未接通';
                      const canRun = !done && (ready || task.automatic);
                      return (
                        <Flex
                          key={task.taskId}
                          justify="space-between"
                          align="center"
                          style={{ border: '1px solid var(--ws-border, #f0f0f0)', borderRadius: 8, padding: '8px 12px' }}
                        >
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <Space size={8} wrap>
                              <Text strong>{task.name}</Text>
                              <Tag color={done ? 'success' : ready ? 'gold' : 'default'}>{stateText}</Tag>
                              {task.earnOpportunity ? <Tag color="blue">+{task.earnOpportunity} 次</Tag> : null}
                            </Space>
                            <div>
                              <Text type="secondary">{task.description || '以官方任务要求为准'}</Text>
                            </div>
                            {task.reason && (
                              <div>
                                <Text type="secondary">{task.reason}</Text>
                              </div>
                            )}
                          </div>
                          {canRun && (
                            <Button
                              size="small"
                              disabled={blocked}
                              onClick={() =>
                                void run('task', { task_id: task.taskId })
                              }
                            >
                              {ready ? '领取机会' : restricted || waiting ? '重新核对' : '去完成'}
                            </Button>
                          )}
                        </Flex>
                      );
                    })}
                  </Flex>
                )}
              </Card>

              <Card
                title="邀请好友得奖品"
                extra={<Text type="secondary">已邀请 {invite?.count ?? '—'} 人</Text>}
              >
                {(invite?.prizes || []).length === 0 ? (
                  <Text type="secondary">暂无邀请奖励档位。</Text>
                ) : (
                  <Flex vertical gap={8}>
                    {(invite?.prizes || []).map((prize) => {
                      const target = [3, 5, 7][Number(prize.stage) - 1] ?? 0;
                      const claimed = ['USED', 'UNUSED'].includes(prize.useStatus || '');
                      const disabled =
                        !campaign?.active ||
                        !invite?.available ||
                        inviteCount < target ||
                        inviteClaimed ||
                        prize.useStatus !== 'WITHOUT' ||
                        Boolean(account?.running) ||
                        Boolean(account?.pending);
                      return (
                        <Flex key={prize.id} justify="space-between" align="center">
                          <div>
                            <Text>{prize.name}</Text>
                            <div>
                              <Text type="secondary">
                                累计邀请 {target} 人 ·{' '}
                                {claimed
                                  ? '已领取'
                                  : prize.useStatus === 'NOSTOCK'
                                    ? '本档暂无库存'
                                    : `还差 ${Math.max(0, target - inviteCount)} 人`}
                              </Text>
                            </div>
                          </div>
                          <Button size="small" disabled={disabled} onClick={() => confirmInviteClaim(prize)}>
                            领取
                          </Button>
                        </Flex>
                      );
                    })}
                  </Flex>
                )}
              </Card>

              <Card title="我的活动奖品">
                {(obs?.prizes || []).length === 0 ? (
                  <Text type="secondary">暂无官方中奖记录。抽奖机会不代表已中奖。</Text>
                ) : (
                  <List
                    size="small"
                    dataSource={obs?.prizes || []}
                    renderItem={(prize) => (
                      <List.Item>
                        <Flex vertical>
                          <Text>{prize.prizeName || prize.name || '官方未提供奖品名称'}</Text>
                          <Text type="secondary">{fmtDate(prize.winAt || prize.winTime || prize.createTime)}</Text>
                        </Flex>
                      </List.Item>
                    )}
                  />
                )}
              </Card>

              <Card title="签到与会员福利">
                <Text type="secondary" style={{ display: 'block', marginBottom: 8 }}>
                  {campaign?.signin_paused
                    ? '官方公告：签到好礼暂时下线，预计 12 月恢复；当前不提交活动签到。'
                    : '活动签到的当前接口尚未接通，未显示为已完成。'}
                </Text>
                <Text type="secondary" style={{ display: 'block', marginBottom: 8 }}>
                  {account?.membership
                    ? `${(account.membership.services || []).length ? `已查到 ${account.membership.services!.length} 项相关订购；不等于已确认活动奖励资格。` : '已核对现有业务，未发现爱奇艺或随心看相关订购。'} ${account.membership.message || ''}`
                    : '可核对本号相关订购；活动办理与权益领取接口仍待确认，不自动付费。'}
                </Text>
                {(account?.membership?.services || []).length > 0 && (
                  <List
                    size="small"
                    dataSource={account?.membership?.services || []}
                    renderItem={(item) => (
                      <List.Item>
                        <Flex vertical>
                          <Text>{item.name}</Text>
                          <Text type="secondary">{[item.fee, item.status].filter(Boolean).join(' · ') || '官方未提供资费或状态'}</Text>
                        </Flex>
                      </List.Item>
                    )}
                  />
                )}
              </Card>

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

              {campaign?.rules && (
                <Card size="small" title="活动规则">
                  <Text type="secondary">{campaign.rules}</Text>
                </Card>
              )}
            </Flex>
          </Col>
        </Row>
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
            <Text strong>启用自动任务</Text>
            <Switch checked={form.enabled} onChange={(checked) => setForm((p) => ({ ...p, enabled: checked }))} />
          </Flex>
          <Flex justify="space-between" align="center">
            <Text strong>启用视频任务</Text>
            <Switch
              checked={form.video_enabled}
              onChange={(checked) => setForm((p) => ({ ...p, video_enabled: checked }))}
            />
          </Flex>
          <div>
            <Text>任务开始时间</Text>
            <Input
              type="time"
              value={form.task_time}
              onChange={(event) => setForm((p) => ({ ...p, task_time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
          <div>
            <Text>抽奖开始时间</Text>
            <Input
              type="time"
              value={form.draw_time}
              onChange={(event) => setForm((p) => ({ ...p, draw_time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
        </Flex>
      </Modal>

      <Modal
        open={inviteOpen}
        title="邀请好友助力"
        onCancel={() => setInviteOpen(false)}
        footer={null}
      >
        <Flex vertical gap={12}>
          {inviteLoading && <Text type="secondary">正在获取官方邀请信息…</Text>}
          {!inviteLoading && (
            <>
              <div>
                <Text>邀请口令</Text>
                <Flex gap={8} style={{ marginTop: 4 }}>
                  <Input value={inviteCommand} readOnly />
                  <Button disabled={!inviteCommand} onClick={() => void copyText(inviteCommand, '邀请口令已复制。')}>
                    复制口令
                  </Button>
                </Flex>
              </div>
              <div>
                <Text>邀请链接</Text>
                <Flex gap={8} style={{ marginTop: 4 }}>
                  <Input value={inviteUrl} readOnly />
                  <Button disabled={!inviteUrl} onClick={() => void copyText(inviteUrl, '邀请链接已复制。')}>
                    复制链接
                  </Button>
                </Flex>
              </div>
              {invitePoster && (
                <img src={invitePoster} alt="邀请海报" style={{ maxWidth: '100%', borderRadius: 8 }} />
              )}
            </>
          )}
        </Flex>
      </Modal>
    </WorkspaceShell>
  );
}
