import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Button, Flex, Typography } from 'antd';
import { deviceAction, fetchDevicePool } from '../../api/accounts';
import type { DevicePool } from '../../api/accounts';
import { probeDevicePool } from '../../api/tools';

const { Text } = Typography;

// 账号管理「设备身份」页签：查看当前身份/配额、轮换、自造、HAR 导入、删除。
// 只展示脱敏 xk，完整身份不离开本机。
export function DeviceIdentityPanel() {
  const [data, setData] = useState<DevicePool | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      setData(await fetchDevicePool());
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取设备身份失败');
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const act = useCallback(async (fn: () => Promise<DevicePool>) => {
    setBusy(true);
    try {
      const result = await fn();
      setData(result);
      setNotice(result.message || '已完成。');
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失败，请重试。');
    } finally {
      setBusy(false);
    }
  }, []);

  const probe = useCallback(async () => {
    setBusy(true);
    try {
      const result = await probeDevicePool();
      if (Array.isArray(result.pool) && result.current && typeof result.current === 'object') {
        setData(result as unknown as DevicePool);
      } else {
        await refresh();
      }
      const probeInfo = (result.probe ?? {}) as Record<string, unknown>;
      const detail = [result.message, probeInfo.detail, probeInfo.verdict, result.detail]
        .filter((value) => typeof value === 'string' && value)
        .join(' · ');
      if (result.ok === false) {
        setError(detail || String(result.error || '探测未通过，请稍后重试。'));
        setNotice('');
      } else {
        setNotice(detail || '探测完成，设备身份可用。');
        setError('');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '探测失败，请重试。');
    } finally {
      setBusy(false);
    }
  }, [refresh]);

  const current = data?.current ?? {};
  const quota = current.quota ?? {};
  return (
      <Flex vertical gap={10}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          设备身份决定短信登录配额（按 xk 计算，24 小时约 5 个号码）。
          身份文件保存在本机数据目录，不回显完整 xk。
        </Text>
        <Text style={{ fontSize: 13 }}>
          当前身份：{String(current.label || current.pool_key || '—')} · {String(current.model || '')}
          {' '}· xk {String(current.xk_mask || '—')} · xc {String(current.xc || '—')}
          {' '}· 配额已用 {quota.used ?? 0}/{quota.limit ?? 5}
          {quota.blocked ? '（已达上限）' : ''}
        </Text>
        {(data?.pool ?? []).map((item) => (
          <Flex key={String(item.key)} align="center" gap={8} wrap>
            <Text style={{ fontSize: 12.5 }}>
              {String(item.label || item.key)} · xk {String(item.xk_mask || '—')}
              {' '}· 配额 {String(item.quota_used ?? 0)}/{String(item.quota_limit ?? 5)}
              {item.quota_blocked ? '（已达上限）' : ''} · {String(item.source || '')}
            </Text>
            <Button size="small" disabled={busy}
              onClick={() => void act(() => deviceAction('rotate', { kind: item.key }))}>
              切换到此身份
            </Button>
            {item.deletable ? (
              <Button size="small" danger disabled={busy}
                onClick={() => void act(() => deviceAction('delete', { key: item.key }))}>
                删除
              </Button>
            ) : null}
          </Flex>
        ))}
        <Flex gap={8} wrap>
          <Button disabled={busy} onClick={() => void probe()}>
            探测
          </Button>
          <Button disabled={busy}
            onClick={() => void act(() => deviceAction('rotate', { kind: 'rotate' }))}>
            轮换身份
          </Button>
          <Button disabled={busy}
            onClick={() => void act(() => deviceAction('synth', {}))}>
            自造身份
          </Button>
          <Button disabled={busy} onClick={() => fileRef.current?.click()}>
            导入 HAR 身份
          </Button>
          <input ref={fileRef} type="file" accept=".har,.json,text/plain,application/json,*/*" hidden
            onChange={async (event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (!file) return;
              const text = await file.text();
              void act(() => deviceAction('import', { har_text: text, activate: true }));
            }} />
        </Flex>
        {notice && <Alert type="success" showIcon title={notice} />}
        {error && <Alert type="error" showIcon title={error} />}
        <Flex>
          <Button size="small" loading={busy} onClick={() => void refresh()}>刷新身份</Button>
        </Flex>
      </Flex>
  );
}
