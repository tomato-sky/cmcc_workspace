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
  Modal,
  Radio,
  Row,
  Space,
  Switch,
  Tag,
  Typography,
  Checkbox,
} from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  fetchCloudStatus,
  fetchSurveySchema,
  runCloudTask,
  saveCloudSettings,
  submitSurvey,
} from '../../api/cloudTasks';
import type {
  CloudAccount,
  CloudSettings,
  CloudStatus,
  CloudTaskItem,
  SurveySchema,
} from '../../api/cloudTasks';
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
  if (value === null || value === undefined || value === '') return '—';
  const stamp = new Date(value).getTime();
  return Number.isFinite(stamp) ? clock.format(stamp) : String(value);
}

function badgeOf(account?: CloudAccount): { text: string; color: string } {
  if (!account) return { text: '未选择', color: 'default' };
  if (account.status !== 'active') return { text: '需登录', color: 'warning' };
  if (account.pending) return { text: '结果待核实', color: 'warning' };
  const obs = account.observation;
  if (!obs) return { text: '未查询', color: 'default' };
  if (obs.today_signed) return { text: '今日已签到', color: 'success' };
  return { text: '今日未签到', color: 'default' };
}

function categoryTag(task: CloudTaskItem): { text: string; color: string } {
  if (task.done) return { text: '已完成', color: 'success' };
  if (task.category === 'claimable') return { text: '待领奖励', color: 'gold' };
  if (task.category === 'executable') return { text: '可自动执行', color: 'blue' };
  if (task.category === 'needs_survey') return { text: '需手动填问卷', color: 'gold' };
  if (task.category === 'needs_device') return { text: '待采设备档案', color: 'gold' };
  if (task.category === 'disabled_by_setting') return { text: '设置未启用', color: 'default' };
  return { text: '已排除', color: 'default' };
}

const CATEGORY_ORDER: Record<string, number> = {
  claimable: 0,
  executable: 1,
  needs_survey: 2,
  needs_device: 3,
  disabled_by_setting: 4,
  done: 5,
  excluded: 6,
};

export function CloudTasksPage() {
  const { message } = App.useApp();
  const [data, setData] = useState<CloudStatus | null>(null);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [form, setForm] = useState<CloudSettings>({
    enabled: true,
    run_time: '08:15:00',
    enable_task_522: false,
    enable_task_620: false,
  });
  const [saving, setSaving] = useState(false);
  const [surveyOpen, setSurveyOpen] = useState(false);
  const [surveyLoading, setSurveyLoading] = useState(false);
  const [survey, setSurvey] = useState<SurveySchema | null>(null);
  const [surveyScore, setSurveyScore] = useState<number | null>(null);
  const [surveyImp, setSurveyImp] = useState<string[]>([]);
  const [surveyOther, setSurveyOther] = useState('');
  const [surveySuggestion, setSurveySuggestion] = useState('');
  const [surveyFollowUp, setSurveyFollowUp] = useState<string>('');
  const [surveySubmitting, setSurveySubmitting] = useState(false);
  const initialized = useRef(false);

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const result = await fetchCloudStatus();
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
        if (!silent) void message.error(err instanceof Error ? err.message : '读取移动云盘状态失败。');
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [message],
  );

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (!document.hidden) void load(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [load]);

  const account = useMemo(
    () => data?.accounts.find((a) => a.id === selected),
    [data, selected],
  );
  const obs = account?.observation;
  const cfg = { ...form, ...(data?.settings || {}) };
  const active = Boolean(account && account.status === 'active');
  const busyAccount = Boolean(!active || account?.running || busy.endsWith(selected) || busy === 'all');
  const tasks = obs?.tasks || [];
  const doneCount = tasks.filter((t) => t.done).length;
  const sortedTasks = useMemo(
    () =>
      [...tasks].sort(
        (a, b) => (CATEGORY_ORDER[a.category || ''] ?? 9) - (CATEGORY_ORDER[b.category || ''] ?? 9) || a.id - b.id,
      ),
    [tasks],
  );
  const task118 = tasks.find((t) => t.id === 118 && !t.done);
  const task522 = tasks.find((t) => t.id === 522 && !t.done);

  const selectAccount = (id: string) => {
    setSelected(id);
    const target = data?.accounts.find((a) => a.id === id);
    if (target?.status === 'active') void run('refresh', id);
  };

  const run = async (
    kind: 'refresh' | 'device' | 'cleanup' | 'sign' | 'tasks' | 'all' | 'task_522',
    id?: string | null,
  ) => {
    const targetId = id === undefined ? selected : id;
    const key = targetId || 'all';
    setBusy(key);
    try {
      const result = await runCloudTask(kind, targetId || null);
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
      const result = await saveCloudSettings({
        ...form,
        run_time: form.run_time.length === 5 ? `${form.run_time}:00` : form.run_time,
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

  const openSurvey = async () => {
    setSurveyOpen(true);
    setSurveyLoading(true);
    setSurvey(null);
    setSurveyScore(null);
    setSurveyImp([]);
    setSurveyOther('');
    setSurveySuggestion('');
    setSurveyFollowUp('');
    try {
      const schema = await fetchSurveySchema();
      setSurvey(schema);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '读取问卷失败。');
    } finally {
      setSurveyLoading(false);
    }
  };

  const handleSubmitSurvey = async () => {
    if (!survey) return;
    if (surveyScore === null || !surveyFollowUp) {
      void message.warning('请先选择 1–10 分评分以及是否愿意接受回访。');
      return;
    }
    setSurveySubmitting(true);
    try {
      const result = await submitSurvey(selected, {
        score: surveyScore,
        improvements: surveyScore <= 6 ? surveyImp : [],
        other: surveyScore <= 6 && surveyImp.includes('其他') ? surveyOther.trim() : '',
        suggestion: surveySuggestion.trim(),
        follow_up: surveyFollowUp === 'true',
      });
      if (result?.message) void message.success(result.message);
      setSurveyOpen(false);
      await load(true);
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '提交失败。');
    } finally {
      setSurveySubmitting(false);
    }
  };

  const q = survey?.questions || [];
  const q1 = q[0];
  const q2 = q[1];
  const q3 = q[2];
  const q4 = q[3];
  const showQ2 = surveyScore !== null && surveyScore >= 1 && surveyScore <= 6;

  const label = account
    ? account.name && account.phone_masked && !account.phone_masked.endsWith(account.name)
      ? `${account.name} · ${account.phone_masked}`
      : account.phone_masked || account.id
    : '请选择账号';

  const extras: string[] = [];
  if (cfg.enable_task_522) extras.push('含 522 批量上传');
  if (cfg.enable_task_620) extras.push('含 620 星动日访问');

  return (
    <WorkspaceShell title="移动云盘任务">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Text type="secondary">长期活动 · 内嵌 V8 数美设备档案 · 三域凭据复用与写前防重</Text>
            <Title level={4} style={{ margin: '4px 0' }}>
              移动云盘任务
            </Title>
            <Text type="secondary">
              {cfg.enabled
                ? `自动计划：每日 ${cfg.run_time}（北京时间）自动签到与执行任务${extras.length ? `（${extras.join('、')}）` : ''}，晚启动自动补做。`
                : '已暂停每日自动任务；可随时手动刷新状态、签到、执行任务或填答调查问卷。'}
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
              icon={<ThunderboltOutlined />}
              loading={busy === 'all'}
              disabled={!data?.accounts?.some((a) => a.status === 'active')}
              onClick={() => void run('all', null)}
            >
              全部账号执行
            </Button>
          </Space>
        </Flex>

        {data?.warning && <Alert type="warning" showIcon message={data.warning} />}

        <Row gutter={16} wrap>
          <Col xs={24} lg={6}>
            <Card size="small" title={`共享账号 ${data?.accounts?.length ?? 0}`}>
              <Flex vertical gap={6}>
                {(data?.accounts ?? []).map((acc) => {
                  const isActive = acc.id === selected;
                  return (
                    <Button
                      key={acc.id}
                      type={isActive ? 'primary' : 'default'}
                      block
                      onClick={() => selectAccount(acc.id)}
                      style={{ textAlign: 'left', height: 'auto', padding: '6px 10px' }}
                    >
                      <Flex vertical align="flex-start" style={{ lineHeight: 1.3 }}>
                        <Text strong style={{ color: 'inherit' }}>
                          {acc.name || (acc.phone_masked || '').slice(-4)}
                        </Text>
                        <Text style={{ color: 'inherit', fontSize: 12 }}>{acc.phone_masked}</Text>
                      </Flex>
                    </Button>
                  );
                })}
                {(data?.accounts ?? []).length === 0 && <Empty description="共享账号池为空" />}
              </Flex>
              <Text type="secondary" style={{ display: 'block', marginTop: 8 }}>
                与其他功能共用登录
              </Text>
            </Card>
          </Col>
          <Col xs={24} lg={18}>
            <Flex vertical gap={16}>
              <Card>
                <Flex justify="space-between" wrap gap={12}>
                  <div>
                    <Text type="secondary">{label}</Text>
                    <Title level={5} style={{ margin: '4px 0' }}>
                      {obs
                        ? obs.today_signed
                          ? `今日已签到 · 当前余额 ${obs.total} AI 豆`
                          : `今日尚未签到 · 当前余额 ${obs.total} AI 豆`
                        : '等待查询移动云盘状态'}
                    </Title>
                    <Text type="secondary">
                      {account?.device_ready
                        ? `已持久保存进程内 V8 数美设备档案（${account.device_summary?.prefix || 'B…'}，采集于 ${fmtDate(account.device_summary?.created_at)}），自动复用。`
                        : '尚未采集数美设备档案；首次执行签到或领取 AI 豆奖励时将自动通过内嵌 V8 采集并加密保存。'}
                    </Text>
                  </div>
                  <Tag color={badgeOf(account).color}>{badgeOf(account).text}</Tag>
                </Flex>

                <Row gutter={12} style={{ marginTop: 16 }}>
                  <Col span={6}>
                    <Text type="secondary">专属 AI 豆余额</Text>
                    <div>
                      <Text strong style={{ fontSize: 20 }}>
                        {obs ? obs.total : '—'}
                      </Text>
                    </div>
                  </Col>
                  <Col span={6}>
                    <Text type="secondary">本月 / 累计签到</Text>
                    <div>
                      <Text strong style={{ fontSize: 20 }}>
                        {obs ? `${obs.month_days} / ${obs.sign_count}` : '—'}
                      </Text>
                    </div>
                  </Col>
                  <Col span={6}>
                    <Text type="secondary">可领待领收益</Text>
                    <div>
                      <Text strong style={{ fontSize: 20 }}>
                        {obs ? (obs.pending_rewards || []).length : 0}
                      </Text>
                    </div>
                  </Col>
                  <Col span={6}>
                    <Text type="secondary">数美设备档案</Text>
                    <div>
                      <Text strong style={{ fontSize: 20 }}>
                        {account?.device_ready ? '已就绪' : '待采集'}
                      </Text>
                    </div>
                  </Col>
                </Row>

                <Text type="secondary" style={{ display: 'block', margin: '12px 0' }}>
                  {account?.running
                    ? account.records?.[0]?.message || '云盘任务正在后台执行并核对官方状态…'
                    : account?.pending
                      ? `存在待核实记录（${(account.pending_keys || []).join('、')}），请点“刷新状态”核对官方结果，不会重复提交。`
                      : account?.records?.[0]?.message || '所有写入先落盘防重，网络异常时仅只读复查，绝不盲目重发。'}
                </Text>

                <Space wrap>
                  <Button
                    disabled={busyAccount}
                    loading={busy === selected}
                    onClick={() => void run('device')}
                  >
                    刷新设备档案
                  </Button>
                  <Button disabled={busyAccount} onClick={() => void run('cleanup')}>
                    清理过期自检文件
                  </Button>
                  <Button
                    disabled={busyAccount || Boolean(obs?.today_signed)}
                    onClick={() => void run('sign')}
                  >
                    立即签到
                  </Button>
                  <Button disabled={busyAccount} onClick={() => void run('tasks')}>
                    执行任务与领奖
                  </Button>
                  <Button type="primary" disabled={busyAccount} onClick={() => void run('all')}>
                    {account?.running ? '执行中…' : '一键签到+任务'}
                  </Button>
                </Space>
              </Card>

              <Card
                title="云朵任务清单"
                extra={
                  <Space wrap>
                    {task522 && cfg.enable_task_522 && (
                      <Button size="small" disabled={busyAccount} onClick={() => void run('task_522')}>
                        后台执行 100 文件任务 (522)
                      </Button>
                    )}
                    {task118 && (
                      <Button size="small" disabled={busyAccount} onClick={() => void openSurvey()}>
                        填写调查问卷 (118)
                      </Button>
                    )}
                    <Tag color="blue">
                      {doneCount}/{tasks.length}
                    </Tag>
                  </Space>
                }
              >
                {sortedTasks.length === 0 ? (
                  <Empty
                    description={
                      active
                        ? '刷新后显示当前账号的官方云朵任务清单。'
                        : '请先在账号管理恢复登录。'
                    }
                  />
                ) : (
                  <Flex vertical gap={8}>
                    {sortedTasks.map((task) => {
                      const tag = categoryTag(task);
                      const meta: string[] = [];
                      if (task.cloud_num) meta.push(`奖励 ${task.cloud_num} AI 豆`);
                      if (task.reason) meta.push(task.reason);
                      else if (task.state) meta.push(`官方状态：${task.state}`);
                      return (
                        <Flex
                          key={task.id}
                          justify="space-between"
                          align="center"
                          style={{
                            border: '1px solid var(--ws-border, #f0f0f0)',
                            borderRadius: 8,
                            padding: '8px 12px',
                          }}
                        >
                          <div>
                            <Space size={6}>
                              <Text strong>{task.name || `任务 ${task.id}`}</Text>
                              <Text type="secondary">
                                #{task.id}
                                {task.limit_type ? ` · ${task.limit_type}` : ''}
                              </Text>
                            </Space>
                            {meta.length > 0 && (
                              <div>
                                <Text type="secondary">{meta.join(' · ')}</Text>
                              </div>
                            )}
                          </div>
                          <Tag color={tag.color}>{tag.text}</Tag>
                        </Flex>
                      );
                    })}
                  </Flex>
                )}
              </Card>

              <Card title="执行记录">
                {(account?.records ?? []).length === 0 ? (
                  <Text type="secondary">暂无执行记录。</Text>
                ) : (
                  <Flex vertical gap={6}>
                    {account!.records!.slice(0, 20).map((record, index) => (
                      <div key={index}>
                        <Text type="secondary">{fmtDate(record.at)} </Text>
                        <Text
                          type={
                            record.state === 'error' || record.state === 'uncertain' ? 'danger' : undefined
                          }
                        >
                          {record.message}
                        </Text>
                      </div>
                    ))}
                  </Flex>
                )}
              </Card>
            </Flex>
          </Col>
        </Row>
      </Flex>

      <Modal
        open={settingsOpen}
        title="移动云盘自动设置"
        onCancel={() => setSettingsOpen(false)}
        onOk={() => void handleSaveSettings()}
        okText="保存设置"
        cancelText="取消"
        confirmLoading={saving}
      >
        <Flex vertical gap={12}>
          <Flex justify="space-between" align="center">
            <Text strong>每日自动签到、执行云盘任务并领取 AI 豆</Text>
            <Switch
              checked={form.enabled}
              onChange={(checked) => setForm((prev) => ({ ...prev, enabled: checked }))}
            />
          </Flex>
          <div>
            <Text>每日开始执行时间 · 北京时间（精确到秒）</Text>
            <Input
              type="time"
              step={1}
              value={form.run_time.length === 5 ? `${form.run_time}:00` : form.run_time}
              onChange={(event) => setForm((prev) => ({ ...prev, run_time: event.target.value }))}
              style={{ marginTop: 4 }}
            />
          </div>
          <Flex justify="space-between" align="center">
            <Text>启用月度 100 文件上传任务（522，默认关闭）</Text>
            <Switch
              checked={form.enable_task_522}
              onChange={(checked) => setForm((prev) => ({ ...prev, enable_task_522: checked }))}
            />
          </Flex>
          <Flex justify="space-between" align="center">
            <Text>启用访问全球通星动日任务（620，默认关闭，独立会话防冲突）</Text>
            <Switch
              checked={form.enable_task_620}
              onChange={(checked) => setForm((prev) => ({ ...prev, enable_task_620: checked }))}
            />
          </Flex>
          <Text type="secondary">
            每日自动任务默认覆盖全部有效共享账号；程序晚启动或账号恢复登录后将先核对官方进度再补做，已完成的不会重复提交。
            任务 118（调查问卷）须由账号本人在页面手动填答提交。
          </Text>
        </Flex>
      </Modal>

      <Modal
        open={surveyOpen}
        title="填写调查问卷 (118)"
        onCancel={() => setSurveyOpen(false)}
        onOk={() => void handleSubmitSurvey()}
        okText="提交问卷"
        cancelText="取消"
        confirmLoading={surveySubmitting}
        okButtonProps={{ disabled: surveyLoading || !survey }}
        width={640}
      >
        {surveyLoading && <Text type="secondary">正在读取问卷…</Text>}
        {!surveyLoading && survey && (
          <Flex vertical gap={14}>
            <div>
              <Text strong>1. {q1?.name}（1～10 分）</Text>
              <div style={{ marginTop: 6 }}>
                <Radio.Group
                  value={surveyScore}
                  onChange={(event) => setSurveyScore(Number(event.target.value))}
                >
                  <Space wrap>
                    {Array.from({ length: 10 }, (_, idx) => (
                      <Radio key={idx} value={idx + 1}>
                        {idx + 1} 分
                      </Radio>
                    ))}
                  </Space>
                </Radio.Group>
              </div>
            </div>
            {showQ2 && (
              <div>
                <Text strong>2. {q2?.name}（评分 1～6 分时必填）</Text>
                <div style={{ marginTop: 6 }}>
                  <Checkbox.Group
                    value={surveyImp}
                    onChange={(values) => setSurveyImp(values as string[])}
                  >
                    <Flex vertical gap={4}>
                      {(q2?.tags || []).map((tag) => (
                        <Checkbox key={tag} value={tag}>
                          {tag}
                        </Checkbox>
                      ))}
                    </Flex>
                  </Checkbox.Group>
                </div>
                {surveyImp.includes('其他') && (
                  <Input
                    placeholder="请填写其他需要改进的方面"
                    value={surveyOther}
                    onChange={(event) => setSurveyOther(event.target.value)}
                    style={{ marginTop: 6 }}
                  />
                )}
              </div>
            )}
            <div>
              <Text strong>
                3. {q3?.name}
                {q3?.required ? '（必填）' : '（选填）'}
              </Text>
              <Input.TextArea
                rows={3}
                value={surveySuggestion}
                onChange={(event) => setSurveySuggestion(event.target.value)}
                style={{ marginTop: 6 }}
              />
            </div>
            <div>
              <Text strong>4. {q4?.name}</Text>
              <div style={{ marginTop: 6 }}>
                <Radio.Group
                  value={surveyFollowUp}
                  onChange={(event) => setSurveyFollowUp(String(event.target.value))}
                >
                  <Space>
                    <Radio value="true">是</Radio>
                    <Radio value="false">否</Radio>
                  </Space>
                </Radio.Group>
              </div>
            </div>
          </Flex>
        )}
      </Modal>
    </WorkspaceShell>
  );
}
