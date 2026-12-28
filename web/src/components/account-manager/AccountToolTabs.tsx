import {
  ApiOutlined,
  CopyOutlined,
  DownloadOutlined,
  FileSearchOutlined,
  KeyOutlined,
  PlayCircleOutlined,
  SafetyCertificateOutlined,
  ToolOutlined,
} from '@ant-design/icons';
import { Alert, App, Button, Card, Empty, Flex, Input, Select, Space, Tabs, Typography } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  downloadAppTokenFile,
  decryptToolBody,
  fetchToolDiag,
  fetchToolSession,
  runToolAccount,
} from '../../api/tools';
import type { ToolDecryptField, ToolDiagCheck, ToolSessionAction } from '../../api/tools';
import type { AccountPublic } from '../../api/types';
import { copyToClipboard } from '../../core/http';
import { AccountImportCard } from './AccountImportCard';
import { DeviceIdentityPanel } from './DeviceIdentityPanel';

const { Text } = Typography;
const { TextArea } = Input;

const DEFAULT_ACT_URL = 'https://wx.10086.cn/qwhdhub/qwhdmark/1021122301';

export type AccountTabKey = 'import' | 'run' | 'session' | 'device' | 'tools';

const TAB_KEYS: readonly string[] = ['import', 'run', 'session', 'device', 'tools'];

function initialTab(): AccountTabKey {
  const tab = new URLSearchParams(window.location.search).get('tab') ?? '';
  return TAB_KEYS.includes(tab) ? (tab as AccountTabKey) : 'import';
}

function pretty(value: unknown): string {
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}

function errText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

const resultStyle: React.CSSProperties = {
  margin: 0,
  padding: 12,
  maxHeight: 420,
  overflow: 'auto',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-all',
  fontSize: 12.5,
  lineHeight: 1.6,
  border: '1px solid var(--ws-line, rgba(128, 128, 128, 0.25))',
  borderRadius: 8,
};

export interface AccountToolTabsProps {
  accounts: AccountPublic[];
  /** 与上方共享账号池共用的选中账号。 */
  selectedId: string;
  onSelect: (id: string) => void;
  onImported: () => void | Promise<void>;
}

// 账号管理页下半区：一张页签卡收齐导入、执行调用、会话信息、
// 设备身份与工具，不再单独占导航入口。账号选择与上方共享池共用。
export function AccountToolTabs({ accounts, selectedId, onSelect, onImported }: AccountToolTabsProps) {
  const { message } = App.useApp();
  const [activeTab, setActiveTab] = useState<AccountTabKey>(initialTab);
  const [busy, setBusy] = useState('');
  const [actUrl, setActUrl] = useState(DEFAULT_ACT_URL);
  const [runResult, setRunResult] = useState('');
  const [sessionResult, setSessionResult] = useState('');
  const [decryptBody, setDecryptBody] = useState('');
  const [decryptFields, setDecryptFields] = useState<ToolDecryptField[] | null>(null);
  const [diagChecks, setDiagChecks] = useState<ToolDiagCheck[] | null>(null);
  const [diagOk, setDiagOk] = useState<boolean | null>(null);

  const loginId = accounts.some((item) => item.id === selectedId)
    ? selectedId
    : (accounts[0]?.id ?? '');

  useEffect(() => {
    if (loginId && loginId !== selectedId) onSelect(loginId);
  }, [loginId, selectedId, onSelect]);

  const accountOptions = useMemo(
    () =>
      accounts.map((account) => ({
        value: account.id,
        label: account.name ? `${account.name} · ${account.phone_masked}` : account.phone_masked,
      })),
    [accounts],
  );

  const copyText = useCallback(
    async (text: string, label: string) => {
      if (await copyToClipboard(text)) {
        void message.success(`已复制${label}。`);
      } else {
        void message.error('复制失败，请手动选中文本复制。');
      }
    },
    [message],
  );

  const doRun = useCallback(async () => {
    if (!loginId) return;
    setBusy('run');
    try {
      const result = await runToolAccount({ id: loginId, act_url: actUrl.trim() });
      setRunResult(pretty(result.result ?? result));
      if (result.ok) {
        void message.success('执行完成。');
      } else {
        void message.error(result.error || '执行调用未成功。');
      }
    } catch (err) {
      void message.error(errText(err, '执行调用失败，请稍后重试。'));
    } finally {
      setBusy('');
    }
  }, [actUrl, loginId, message]);

  const doSession = useCallback(
    async (action: ToolSessionAction, label: string) => {
      if (!loginId) return;
      setBusy(`session-${action}`);
      try {
        const result = await fetchToolSession({ id: loginId, action, act_url: actUrl.trim() });
        setSessionResult(pretty(result.result ?? result));
        if (result.ok) {
          void message.success(`${label}已获取。`);
        } else {
          void message.error(`${label}未获取成功，请查看结果。`);
        }
      } catch (err) {
        void message.error(errText(err, `${label}获取失败，请稍后重试。`));
      } finally {
        setBusy('');
      }
    },
    [actUrl, loginId, message],
  );

  const doDecrypt = useCallback(async () => {
    setBusy('decrypt');
    try {
      const result = await decryptToolBody({ body_b64: decryptBody.trim() });
      setDecryptFields(result.fields ?? []);
      void message.success('解密完成，敏感字段已脱敏。');
    } catch (err) {
      void message.error(errText(err, '解密失败，请核对加密请求体。'));
    } finally {
      setBusy('');
    }
  }, [decryptBody, message]);

  const doDiag = useCallback(async () => {
    setBusy('diag');
    try {
      const result = await fetchToolDiag();
      setDiagChecks(result.checks ?? []);
      setDiagOk(Boolean(result.ok));
    } catch (err) {
      void message.error(errText(err, '诊断失败，请稍后重试。'));
    } finally {
      setBusy('');
    }
  }, [message]);

  const accountSelect = (
    <Select
      value={loginId || undefined}
      onChange={onSelect}
      options={accountOptions}
      placeholder="选择共享账号"
      style={{ width: 260, maxWidth: '100%' }}
      aria-label="选择共享账号"
    />
  );

  const noAccount = accounts.length === 0;

  const runTab = noAccount ? (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="共享账号池还是空的，请先在上方登录或导入账号" />
  ) : (
    <Flex vertical gap={12}>
      <Text type="secondary" style={{ fontSize: 13 }}>
        使用所选共享账号的会话请求活动地址（仅限 10086.cn 域），返回内容脱敏展示。
      </Text>
      <Flex gap={8} wrap>
        {accountSelect}
        <Input
          value={actUrl}
          onChange={(event) => setActUrl(event.target.value)}
          placeholder="https://wx.10086.cn/qwhdhub/…"
          style={{ flex: 1, minWidth: 280 }}
          aria-label="活动 URL"
        />
        <Button
          type="primary"
          icon={<PlayCircleOutlined />}
          disabled={!loginId || !actUrl.trim()}
          loading={busy === 'run'}
          onClick={() => void doRun()}
        >
          执行调用
        </Button>
        {runResult && (
          <>
            <Button icon={<CopyOutlined />} onClick={() => void copyText(runResult, '执行结果')}>
              复制结果
            </Button>
            <Button onClick={() => setRunResult('')}>清空</Button>
          </>
        )}
      </Flex>
      {runResult ? (
        <pre style={resultStyle}>{runResult}</pre>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="执行后结果显示在这里" />
      )}
    </Flex>
  );

  const sessionTab = noAccount ? (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="共享账号池还是空的，请先在上方登录或导入账号" />
  ) : (
    <Flex vertical gap={12}>
      <Text type="secondary" style={{ fontSize: 13 }}>
        按所选账号获取活动会话信息，完整凭据不回显。活动地址沿用「执行调用」页签的填写。
      </Text>
      <Space wrap>
        {accountSelect}
        <Button
          icon={<KeyOutlined />}
          disabled={!loginId}
          loading={busy === 'session-sid'}
          onClick={() => void doSession('sid', 'sid')}
        >
          获取 sid
        </Button>
        <Button
          icon={<SafetyCertificateOutlined />}
          disabled={!loginId}
          loading={busy === 'session-h5'}
          onClick={() => void doSession('h5', 'H5 会话')}
        >
          H5 会话
        </Button>
        <Button
          icon={<FileSearchOutlined />}
          disabled={!loginId}
          loading={busy === 'session-userinfo'}
          onClick={() => void doSession('userinfo', '用户信息')}
        >
          用户信息
        </Button>
        {sessionResult && (
          <Button icon={<CopyOutlined />} onClick={() => void copyText(sessionResult, '结果')}>
            复制结果
          </Button>
        )}
      </Space>
      {sessionResult ? (
        <pre style={resultStyle}>{sessionResult}</pre>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="获取后结果显示在这里" />
      )}
    </Flex>
  );

  const toolsTab = (
    <Flex vertical gap={16}>
      <Flex vertical gap={12}>
        <Text strong style={{ fontSize: 13 }}>解密工具</Text>
        <Text type="secondary" style={{ fontSize: 13 }}>
          粘贴加密请求体在本机解密核对字段，敏感值脱敏显示。
        </Text>
        <TextArea
          value={decryptBody}
          onChange={(event) => setDecryptBody(event.target.value)}
          rows={4}
          placeholder="粘贴加密请求体"
          aria-label="加密请求体"
        />
        <Space wrap>
          <Button
            type="primary"
            icon={<ToolOutlined />}
            disabled={!decryptBody.trim()}
            loading={busy === 'decrypt'}
            onClick={() => void doDecrypt()}
          >
            解密
          </Button>
          {decryptFields && (
            <Button
              icon={<CopyOutlined />}
              onClick={() =>
                void copyText(
                  decryptFields.map((field) => `${field.k}: ${pretty(field.v)}`).join('\n'),
                  '解密字段',
                )
              }
            >
              复制字段
            </Button>
          )}
        </Space>
        {decryptFields && (
          <pre style={resultStyle}>
            {decryptFields.map((field) => `${field.k}: ${pretty(field.v)}`).join('\n')}
          </pre>
        )}
      </Flex>

      <Flex vertical gap={12}>
        <Text strong style={{ fontSize: 13 }}>诊断与文档</Text>
        <Space wrap>
          <Button
            icon={<ApiOutlined />}
            loading={busy === 'diag'}
            onClick={() => void doDiag()}
          >
            运行诊断
          </Button>
          <Button href="/tools/docs" target="_blank">
            API 文档
          </Button>
          <Button href="/api/tools/openapi.json" target="_blank">
            OpenAPI JSON
          </Button>
          <Button icon={<DownloadOutlined />} onClick={() => void downloadAppTokenFile()} disabled={noAccount}>
            导出全部票据
          </Button>
          <Button
            icon={<DownloadOutlined />}
            onClick={() => loginId && void downloadAppTokenFile(loginId)}
            disabled={!loginId}
          >
            导出所选账号票据
          </Button>
        </Space>
        {diagChecks && (
          <>
            <Alert
              type={diagOk ? 'success' : 'warning'}
              showIcon
              title={diagOk ? '诊断全部通过' : '诊断存在未通过项'}
            />
            <pre style={resultStyle}>
              {diagChecks
                .map((check) => `${check.ok ? '✓' : '✗'} ${check.name}：${check.detail ?? ''}`)
                .join('\n')}
            </pre>
          </>
        )}
        <Text type="secondary" style={{ fontSize: 12 }}>
          导出的票据文件即凭据本身，妥善保管，不要外传。
        </Text>
      </Flex>
    </Flex>
  );

  return (
    <Card size="small">
      <Tabs
        activeKey={activeTab}
        onChange={(key) => setActiveTab(key as AccountTabKey)}
        items={[
          {
            key: 'import',
            label: '导入账号',
            children: <AccountImportCard bare onImported={onImported} />,
          },
          { key: 'run', label: '执行调用', children: runTab },
          { key: 'session', label: '会话信息', children: sessionTab },
          { key: 'device', label: '设备身份', children: <DeviceIdentityPanel /> },
          { key: 'tools', label: '工具', children: toolsTab },
        ]}
      />
    </Card>
  );
}
