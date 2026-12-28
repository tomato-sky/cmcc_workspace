import { ImportOutlined, MobileOutlined } from '@ant-design/icons';
import { App, Button, Card, Flex, Input, Segmented, Space, Tabs, Typography } from 'antd';
import { useCallback, useRef, useState } from 'react';
import {
  importToolAccount,
  loginThreeNetwork,
  sendThreeNetworkSms,
} from '../../api/tools';

const { Text } = Typography;
const { TextArea } = Input;

type ImportMode = 'xk' | 'body' | 'har';

function errText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export interface AccountImportCardProps {
  onImported: () => void | Promise<void>;
  /** 页签内嵌时不套外层 Card，避免面板套面板。 */
  bare?: boolean;
}

// 导入账号：与短信登录同属账号管理原生区，导入后直接进入共享账号池。
export function AccountImportCard({ onImported, bare = false }: AccountImportCardProps) {
  const { message } = App.useApp();
  const [busy, setBusy] = useState('');
  const [importMode, setImportMode] = useState<ImportMode>('xk');
  const [importXk, setImportXk] = useState('');
  const [importBody, setImportBody] = useState('');
  const [importHar, setImportHar] = useState('');
  const [importHarName, setImportHarName] = useState('');
  const [importHarSize, setImportHarSize] = useState(0);
  // HAR 可能十几 MB：全文只放 ref，绝不放 state（受控 TextArea 渲染大字符串会卡死浏览器）
  const harTextRef = useRef('');
  const [importPhone, setImportPhone] = useState('');
  const [importProvince, setImportProvince] = useState('');
  const [importCity, setImportCity] = useState('');
  const [importName, setImportName] = useState('');
  const harFileRef = useRef<HTMLInputElement>(null);

  const [threePhone, setThreePhone] = useState('');
  const [threeCode, setThreeCode] = useState('');
  const [threeName, setThreeName] = useState('');
  const [threeSent, setThreeSent] = useState(false);

  const doImport = useCallback(async () => {
    const harValue = (harTextRef.current || importHar).trim();
    const mainValue =
      importMode === 'xk' ? importXk.trim() : importMode === 'body' ? importBody.trim() : harValue;
    if (!mainValue) {
      void message.error(
        importMode === 'xk'
          ? '请先填写 xk。'
          : importMode === 'body'
            ? '请先粘贴加密请求体。'
            : '请先选择 HAR 文件或粘贴 HAR 内容。',
      );
      return;
    }
    setBusy('import');
    try {
      const result = await importToolAccount({
        xk: importMode === 'xk' ? mainValue : '',
        body_b64: importMode === 'body' ? mainValue : '',
        har_text: importMode === 'har' ? mainValue : '',
        phone: importPhone.trim(),
        province: importProvince.trim(),
        city: importCity.trim(),
        name: importName.trim(),
      });
      if (result.ok) {
        void message.success(result.message || '账号已导入共享池。');
        setImportXk('');
        setImportBody('');
        setImportHar('');
        setImportHarName('');
        setImportHarSize(0);
        harTextRef.current = '';
        await onImported();
      } else {
        void message.error(result.message || '导入失败，请检查输入。');
      }
    } catch (err) {
      void message.error(errText(err, '导入失败，请重试。'));
    } finally {
      setBusy('');
    }
  }, [importBody, importCity, importHar, importMode, importName, importPhone, importProvince, importXk, message, onImported]);

  const doThreeSend = useCallback(async () => {
    if (!threePhone.trim()) {
      void message.error('请先填写手机号。');
      return;
    }
    setBusy('three-send');
    try {
      const result = await sendThreeNetworkSms({ phone: threePhone.trim() });
      if (result.ok) {
        setThreeSent(true);
        void message.success(result.message || '验证码已发送，请查收短信。');
      } else {
        void message.error(result.error || result.message || '发送验证码失败。');
      }
    } catch (err) {
      void message.error(errText(err, '发送验证码失败，请重试。'));
    } finally {
      setBusy('');
    }
  }, [message, threePhone]);

  const doThreeLogin = useCallback(async () => {
    if (!threePhone.trim() || !threeCode.trim()) {
      void message.error('请填写手机号和验证码。');
      return;
    }
    setBusy('three-login');
    try {
      const result = await loginThreeNetwork({
        phone: threePhone.trim(),
        code: threeCode.trim(),
        name: threeName.trim(),
      });
      if (result.ok) {
        void message.success(result.message || '三网登录成功，账号已入库。');
        setThreeCode('');
        setThreeSent(false);
        await onImported();
      } else {
        void message.error(result.error || result.message || '三网登录失败，请检查验证码。');
      }
    } catch (err) {
      void message.error(errText(err, '三网登录失败，请重试。'));
    } finally {
      setBusy('');
    }
  }, [message, onImported, threeCode, threeName, threePhone]);

  const importTab = (
    <Flex vertical gap={12}>
      <Segmented<ImportMode>
        value={importMode}
        onChange={setImportMode}
        options={[
          { label: 'xk 导入', value: 'xk' },
          { label: '加密请求体', value: 'body' },
          { label: 'HAR 文件/粘贴', value: 'har' },
        ]}
      />
      {importMode === 'xk' && (
        <Input
          value={importXk}
          onChange={(event) => setImportXk(event.target.value)}
          placeholder="粘贴完整 xk"
          aria-label="xk"
        />
      )}
      {importMode === 'body' && (
        <TextArea
          value={importBody}
          onChange={(event) => setImportBody(event.target.value)}
          rows={4}
          placeholder="粘贴加密请求体"
          aria-label="加密请求体"
        />
      )}
      {importMode === 'har' && (
        <Flex vertical gap={8}>
          <Space wrap>
            <Button onClick={() => harFileRef.current?.click()}>选择 HAR 文件</Button>
            {importHarName && <Text type="secondary">{importHarName}</Text>}
          </Space>
          <input
            ref={harFileRef}
            type="file"
            accept=".har,.json,text/plain,application/json,*/*"
            hidden
            onChange={async (event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (!file) return;
              harTextRef.current = await file.text();
              setImportHar('');
              setImportHarName(file.name);
              setImportHarSize(file.size);
            }}
          />
          <TextArea
            value={importHar}
            onChange={(event) => {
              harTextRef.current = '';
              setImportHarSize(0);
              setImportHar(event.target.value);
            }}
            rows={4}
            placeholder={
              importHarName
                ? `已选择：${importHarName}（${(importHarSize / 1048576).toFixed(1)} MB），内容已读入，不用再粘贴`
                : '或粘贴 HAR 全文'
            }
            aria-label="HAR 内容"
          />
        </Flex>
      )}
      <Flex gap={8} wrap>
        <Input
          value={importPhone}
          onChange={(event) => setImportPhone(event.target.value)}
          placeholder="手机号（可选）"
          style={{ width: 160 }}
          aria-label="手机号"
        />
        <Input
          value={importProvince}
          onChange={(event) => setImportProvince(event.target.value)}
          placeholder="省代码"
          style={{ width: 110 }}
          aria-label="省代码"
        />
        <Input
          value={importCity}
          onChange={(event) => setImportCity(event.target.value)}
          placeholder="市代码"
          style={{ width: 110 }}
          aria-label="市代码"
        />
        <Input
          value={importName}
          onChange={(event) => setImportName(event.target.value)}
          placeholder="账号备注"
          maxLength={40}
          style={{ width: 160 }}
          aria-label="账号备注"
        />
        <Button
          type="primary"
          icon={<ImportOutlined />}
          loading={busy === 'import'}
          disabled={busy !== '' && busy !== 'import'}
          onClick={() => void doImport()}
        >
          导入账号
        </Button>
      </Flex>
      <Text type="secondary" style={{ fontSize: 12 }}>
        导入在本机解析，账号直接进入上方共享账号池，与短信登录的账号同等使用。
      </Text>
    </Flex>
  );

  const threeTab = (
    <Flex vertical gap={12}>
      <Flex gap={8} wrap>
        <Input
          value={threePhone}
          onChange={(event) => setThreePhone(event.target.value)}
          placeholder="手机号"
          maxLength={11}
          style={{ width: 180 }}
          aria-label="三网登录手机号"
        />
        <Button loading={busy === 'three-send'} disabled={busy !== '' && busy !== 'three-send'} onClick={() => void doThreeSend()}>
          发送验证码
        </Button>
        <Input
          value={threeCode}
          onChange={(event) => setThreeCode(event.target.value)}
          placeholder="6 位验证码"
          maxLength={6}
          style={{ width: 140 }}
          aria-label="三网登录验证码"
        />
        <Input
          value={threeName}
          onChange={(event) => setThreeName(event.target.value)}
          placeholder="账号备注（可选）"
          maxLength={40}
          style={{ width: 180 }}
          aria-label="三网登录备注"
        />
        <Button
          type="primary"
          icon={<MobileOutlined />}
          loading={busy === 'three-login'}
          disabled={(busy !== '' && busy !== 'three-login') || !threeSent}
          onClick={() => void doThreeLogin()}
        >
          登录并入库
        </Button>
      </Flex>
      <Text type="secondary" style={{ fontSize: 12 }}>
        三网登录成功后账号进入共享账号池。
      </Text>
    </Flex>
  );

  const tabs = (
    <Tabs
      items={[
        { key: 'import', label: '粘贴导入', children: importTab },
        { key: 'three', label: '三网登录', children: threeTab },
      ]}
    />
  );
  return bare ? tabs : (
    <Card size="small" title="导入账号">
      {tabs}
    </Card>
  );
}
