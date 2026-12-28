import { ReloadOutlined, SendOutlined } from '@ant-design/icons';
import {
  Alert,
  App,
  Button,
  Card,
  Empty,
  Flex,
  Input,
  Segmented,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  answerLingxiGuess,
  fetchLingxiAutoStatus,
  runLingxiGuess,
  saveLingxiGuessSettings,
} from '../../api/lingxiAuto';
import type {
  LingxiAutoStatus,
  LingxiClaimRow,
  LingxiGuessRow,
  LingxiGuessSettings,
} from '../../api/lingxiAuto';
import { WorkspaceShell } from '../../shell/WorkspaceShell';

const { Text, Title } = Typography;

const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];

type TabKey = 'guess' | 'claim';

function guessTag(row: LingxiGuessRow) {
  if (row.qualified || row.status === 'qualified') return <Tag color="success">已获资格</Tag>;
  if (row.status === 'running') return <Tag>进行中</Tag>;
  if (row.status === 'pending') return <Tag color="warning">待手动选答</Tag>;
  if (row.status === 'no_option') return <Tag>无选项</Tag>;
  if (row.status === 'answered') return <Tag color="warning">已答待确认</Tag>;
  if (row.status === 'error') return <Tag color="error">失败</Tag>;
  return <Tag>未参与</Tag>;
}

function fmtStamp(value?: string | null): string {
  if (!value) return '';
  return String(value).slice(5, 19).replace('T', ' ');
}

export function LingxiAutoPage() {
  const { message, modal } = App.useApp();
  const [status, setStatus] = useState<LingxiAutoStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [tab, setTab] = useState<TabKey>('guess');
  const [form, setForm] = useState<LingxiGuessSettings>({
    enabled: true,
    auto_answer: true,
    run_time: '08:05',
    weekdays: [2, 4],
  });
  const formTouched = useRef(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await fetchLingxiAutoStatus();
      setStatus(data);
      if (!formTouched.current && data.guess?.settings) {
        setForm(data.guess.settings);
      }
    } catch (err) {
      if (!silent) void message.error(err instanceof Error ? err.message : '读取灵犀口令状态失败。');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(true), 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  const guess = status?.guess;
  const claim = status?.claim;
  const rows = guess?.rows ?? [];
  const qualified = rows.filter((r) => r.qualified || r.status === 'qualified').length;

  const handleAnswer = (row: LingxiGuessRow, option: number, label: string) => {
    modal.confirm({
      title: `用「${label}」作答？`,
      content: '每号每天仅 1 次机会。',
      okText: '确认作答',
      cancelText: '取消',
      onOk: async () => {
        setBusy(`answer-${row.id}`);
        try {
          await answerLingxiGuess(row.id, option);
          void message.success('已提交作答。');
          await load();
        } catch (err) {
          void message.error(err instanceof Error ? err.message : '作答失败。');
        } finally {
          setBusy('');
        }
      },
    });
  };

  const handleRunAll = () => {
    modal.confirm({
      title: '立即猜口令（全部账号）',
      content: '让全部账号发「猜口令赢先抢」并自动作答？（已参与过的号也会尝试）',
      okText: '立即执行',
      cancelText: '取消',
      onOk: async () => {
        setBusy('run-all');
        try {
          await runLingxiGuess();
          void message.success('已执行一轮。');
          await load();
        } catch (err) {
          void message.error(err instanceof Error ? err.message : '执行失败。');
        } finally {
          setBusy('');
        }
      },
    });
  };

  const handleSaveSettings = async () => {
    setBusy('save');
    try {
      const result = await saveLingxiGuessSettings({
        enabled: form.enabled,
        auto_answer: form.auto_answer,
        run_time: form.run_time || '08:05',
      });
      if (result.settings) setForm(result.settings);
      formTouched.current = false;
      void message.success('设置已保存。');
      await load();
    } catch (err) {
      void message.error(err instanceof Error ? err.message : '保存失败。');
    } finally {
      setBusy('');
    }
  };

  const guessColumns: TableColumnsType<LingxiGuessRow> = [
    {
      title: '账号',
      dataIndex: 'phone',
      width: 150,
      render: (_: unknown, row) => <Text strong>{row.phone || String(row.id).slice(0, 8)}</Text>,
    },
    {
      title: '状态',
      width: 120,
      render: (_: unknown, row) => guessTag(row),
    },
    {
      title: '题目 / 选项 / 作答',
      render: (_: unknown, row) => {
        const hasOptions = Array.isArray(row.options) && row.options.length > 0;
        const empty = !row.clue && !hasOptions && !row.early && !row.answer && !row.reply && !row.error;
        if (empty) return <Text type="secondary">今日尚未参与</Text>;
        return (
          <Flex vertical gap={6}>
            {row.clue && <Text>{row.clue}</Text>}
            {hasOptions && (
              <Space wrap>
                {row.options!.map((opt, index) => (
                  <Button
                    key={`${row.id}-${index}`}
                    size="small"
                    loading={busy === `answer-${row.id}`}
                    onClick={() => handleAnswer(row, index, opt.txt)}
                  >
                    <b>{opt.txt}</b>
                    {opt.return_txt ? <Text type="secondary"> {opt.return_txt}</Text> : null}
                  </Button>
                ))}
              </Space>
            )}
            {row.early?.ok && (
              <Text>
                已写入口令：{row.early.date} 09:50 自动抢先发「{row.early.word}」
              </Text>
            )}
            {row.early && !row.early.ok && (
              <Text type="danger">写入口令失败：{row.early.error}</Text>
            )}
            {row.answer && <Text>已作答：{row.answer}</Text>}
            {row.reply && <Text type="secondary">灵犀回复：{row.reply}</Text>}
            {row.error && <Text type="danger">错误：{row.error}</Text>}
          </Flex>
        );
      },
    },
  ];

  const claimColumns: TableColumnsType<LingxiClaimRow> = [
    {
      title: '账号',
      width: 150,
      render: (_: unknown, row) => <Text strong>{row.phone}</Text>,
    },
    {
      title: '已写入口令（提前场）',
      width: 260,
      render: (_: unknown, row) => {
        if (!row.saved?.word) return <Tag>未写入口令</Tag>;
        return (
          <Flex vertical gap={2}>
            <Space size={4}>
              <Tag color="success">已写入</Tag>
              <Text strong>{row.saved.date} 09:50</Text>
            </Space>
            <Text type="secondary">
              口令：<code>{row.saved.word}</code>
            </Text>
          </Flex>
        );
      },
    },
    {
      title: '最近观察',
      render: (_: unknown, row) => {
        const obs = row.obs || {};
        if (!obs.label && !obs.code) return <Text type="secondary">暂无查询</Text>;
        return (
          <Flex vertical gap={2}>
            <Space size={4}>
              <Tag>{obs.label || obs.code}</Tag>
              {obs.word && <Text strong>{obs.word}</Text>}
            </Space>
            <Text type="secondary">{fmtStamp(obs.queried_at)}</Text>
          </Flex>
        );
      },
    },
    {
      title: '最近记录',
      render: (_: unknown, row) => {
        const last = row.last || {};
        const auto = row.auto || {};
        if (!last.message && !last.at) return <Text type="secondary">—</Text>;
        return (
          <Text>
            {fmtStamp(last.at)} · {last.message || last.state || ''}
            {auto.complete ? `（${auto.code || 'done'}）` : ''}
          </Text>
        );
      },
    },
  ];

  const claimCfg = claim?.settings;
  const claimCfgText = claimCfg
    ? `取词 ${claimCfg.fetch_time || '09:00:00'} · 提交 ${claimCfg.submit_time || '09:50:00'} · ${claimCfg.repeat_count || 8} 次×${claimCfg.interval || 2}s`
    : '—';

  const metaText = guess
    ? `现在 ${guess.now} · ${WEEKDAYS[guess.weekday] ?? ''} · ${guess.is_run_day ? '猜口令日' : '非运行日'}${guess.is_activity_day ? ' · 活动日' : ''}`
    : '加载中…';

  return (
    <WorkspaceShell title="灵犀口令 · 猜口令 + 抢红包">
      <Flex vertical gap={16}>
        <Flex align="flex-start" justify="space-between" wrap gap={12}>
          <div>
            <Text type="secondary">长期活动 · 猜口令赢抢先 × 发口令抢红包</Text>
            <Title level={4} style={{ margin: '4px 0' }}>
              灵犀口令 · 猜口令 + 抢红包
            </Title>
            <Text type="secondary">
              周三/周五 08:05 自动发「猜口令赢先抢」拿资格；猜中后把口令自动写入发口令任务，
              下一个周二/周四 09:50 提前场自动连发抢红包，10:00 正常场补发。
            </Text>
          </div>
          <Space wrap>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
              刷新
            </Button>
            {tab === 'guess' && (
              <Button
                type="primary"
                icon={<SendOutlined />}
                loading={busy === 'run-all'}
                onClick={handleRunAll}
              >
                立即猜口令（全部）
              </Button>
            )}
          </Space>
        </Flex>

        <Alert
          type="info"
          showIcon
          message={metaText}
          description="猜口令：非周二/周四 · 每号每日 1 次 · 猜对得下一活动日 09:50 资格 ｜ 抢红包：周二/周四 09:50 提前场、10:00 正常场"
        />

        <Segmented<TabKey>
          value={tab}
          onChange={(value) => setTab(value)}
          options={[
            { label: '抢资格（猜口令）', value: 'guess' },
            { label: '领红包（发口令）', value: 'claim' },
          ]}
        />

        {tab === 'guess' && (
          <Flex gap={16} wrap align="flex-start">
            <Flex vertical gap={16} style={{ flex: '1 1 560px', minWidth: 320 }}>
              <Card
                title={
                  <Space>
                    <span>今日账号</span>
                    <Tag color="blue">
                      {qualified} / {rows.length} 已获资格
                    </Tag>
                  </Space>
                }
                extra={
                  <Text type="secondary">
                    运行日：{(guess?.settings.weekdays || []).map((d) => WEEKDAYS[d]).join('、')}{' '}
                    {guess?.settings.run_time} 自动执行
                  </Text>
                }
              >
                <Table<LingxiGuessRow>
                  rowKey="id"
                  size="small"
                  pagination={false}
                  loading={loading && !status}
                  dataSource={rows}
                  columns={guessColumns}
                  locale={{ emptyText: <Empty description="暂无账号" /> }}
                />
              </Card>

              <Card title="最近记录" extra={<Text type="secondary">近 7 天各账号的参与与资格结果</Text>}>
                {(guess?.recent || []).length === 0 ? (
                  <Text type="secondary">暂无记录</Text>
                ) : (
                  <Flex vertical gap={6}>
                    {guess!.recent.map((item, index) => (
                      <Space key={`${item.date}-${item.id}-${index}`} wrap>
                        <Text strong>{item.date}</Text>
                        <Text type="secondary">{item.phone || ''}</Text>
                        {item.qualified ? <Tag color="success">已获资格</Tag> : <Tag>{item.status || ''}</Tag>}
                        {item.error && <Text type="danger">{item.error}</Text>}
                      </Space>
                    ))}
                  </Flex>
                )}
              </Card>
            </Flex>

            <Flex vertical gap={16} style={{ flex: '0 1 340px', minWidth: 300 }}>
              <Card title="自动任务设置" extra={<Text type="secondary">应用于全部有效账号</Text>}>
                <Flex vertical gap={12}>
                  <Flex justify="space-between" align="center">
                    <div>
                      <Text strong>启用定时（周三 / 周五）</Text>
                      <Text type="secondary" style={{ display: 'block' }}>
                        到点自动参与，已完成当天不重跑
                      </Text>
                    </div>
                    <Switch
                      checked={form.enabled}
                      onChange={(checked) => {
                        formTouched.current = true;
                        setForm((prev) => ({ ...prev, enabled: checked }));
                      }}
                    />
                  </Flex>
                  <Flex justify="space-between" align="center">
                    <div>
                      <Text strong>自动选答案</Text>
                      <Text type="secondary" style={{ display: 'block' }}>
                        本地 AI 语义判断 + 重合度核对；拿不准转人工
                      </Text>
                    </div>
                    <Switch
                      checked={form.auto_answer}
                      onChange={(checked) => {
                        formTouched.current = true;
                        setForm((prev) => ({ ...prev, auto_answer: checked }));
                      }}
                    />
                  </Flex>
                  <div>
                    <Text>每日开始时间（北京时间）</Text>
                    <Input
                      type="time"
                      step={60}
                      value={form.run_time}
                      onChange={(event) => {
                        formTouched.current = true;
                        setForm((prev) => ({ ...prev, run_time: event.target.value }));
                      }}
                      style={{ marginTop: 4 }}
                    />
                  </div>
                  <Button
                    type="primary"
                    loading={busy === 'save'}
                    onClick={() => void handleSaveSettings()}
                  >
                    保存设置
                  </Button>
                </Flex>
              </Card>

              <Card title="流程说明">
                <ol style={{ paddingLeft: 18, margin: 0 }}>
                  <li>
                    <b>发关键词</b>：周三/周五向灵犀发送「猜口令赢先抢」，拿到题目
                  </li>
                  <li>
                    <b>解析选项</b>：选项藏在 Bubble 快捷气泡（barType=4）里
                  </li>
                  <li>
                    <b>AI 判题</b>：本地 deepseek-v4-pro 选答案 + 题干重合度双确认
                  </li>
                  <li>
                    <b>写入口令</b>：拿到【X月X日】09:50 资格后，口令自动写入发口令任务
                  </li>
                  <li>
                    <b>09:50 抢先</b>：周二/周四 09:50:00 用已写入口令连发 8 轮×2s
                  </li>
                </ol>
                <div style={{ marginTop: 12 }}>
                  <Text strong>执行日志</Text>
                  <div style={{ marginTop: 6, maxHeight: 160, overflow: 'auto' }}>
                    {(guess?.log || []).length === 0 ? (
                      <Text type="secondary">—</Text>
                    ) : (
                      guess!.log.map((item, index) => (
                        <div key={index}>
                          <Text type="secondary">{fmtStamp(item.at)}</Text> <Text>{item.text}</Text>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </Card>
            </Flex>
          </Flex>
        )}

        {tab === 'claim' && (
          <Card
            title={
              <Space>
                <span>发口令抢红包</span>
                <Text type="secondary">{claimCfgText}</Text>
              </Space>
            }
            extra={
              <Text type="secondary">
                周二/周四：09:50 提前场（有资格/已写入口令）→ 10:00 正常场；每次 8 轮、间隔 2 秒
              </Text>
            }
          >
            <Table<LingxiClaimRow>
              rowKey="id"
              size="small"
              pagination={false}
              loading={loading && !status}
              dataSource={claim?.rows ?? []}
              columns={claimColumns}
              locale={{ emptyText: <Empty description="暂无账号" /> }}
            />
          </Card>
        )}
      </Flex>
    </WorkspaceShell>
  );
}
