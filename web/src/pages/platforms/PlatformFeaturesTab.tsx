import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  DeleteOutlined,
  ExportOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import {
  Alert,
  Button,
  Empty,
  Flex,
  Grid,
  Input,
  Modal,
  Space,
  Spin,
  Switch,
  Table,
  Tag,
  Typography,
  theme as antdTheme,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useRef } from 'react';
import type { PlatformItem } from '../../api/platforms';
import { formatBeijingTime } from '../../core/format';
import type { PlatformsFeaturesState } from './usePlatformsFeatures';

const { Text } = Typography;

const STATE_LABELS: Record<string, { label: string; color: string }> = {
  running: { label: '运行中', color: 'success' },
  expired: { label: '已到期 · 已停止', color: 'default' },
  deleted: { label: '已移除', color: 'default' },
  pending: { label: '待重启生效', color: 'processing' },
  'load-failed': { label: '加载失败', color: 'error' },
};

export interface PlatformFeaturesTabProps {
  features: PlatformsFeaturesState;
  managePackages: boolean;
}

export function PlatformFeaturesTab({ features, managePackages }: PlatformFeaturesTabProps) {
  const { token } = antdTheme.useToken();
  const screens = Grid.useBreakpoint();
  const isCompact = screens.md === false;
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const {
    rows,
    defaultOrder,
    featuresLoading,
    featuresWorking,
    platformFeedback,
    packageFeedback,
    packageSignature,
    setPackageSignature,
    deleteTarget,
    deleteConfirmText,
    setDeleteConfirmText,
    deleteError,
    sortableIds,
    isDefaultOrder,
    handleSaveOrder,
    handleToggleFeature,
    handleImportPackage,
    handleConfirmDelete,
    openDeleteModal,
    closeDeleteModal,
  } = features;

  const renderTitle = (record: PlatformItem) => (
    <Flex vertical gap={2} style={{ minWidth: 0 }}>
      <Text strong>{record.title}</Text>
      {record.navigation === 'checkin' && (
        <Text type="secondary" style={{ fontSize: 11 }}>
          入口位于“签到有礼”内
        </Text>
      )}
      {record.version && (
        <Text type="secondary" style={{ fontSize: 11 }}>
          版本 {record.version}
        </Text>
      )}
      {record.pending_version && (
        <Text type="warning" style={{ fontSize: 11 }}>
          {record.state === 'pending'
            ? `版本 ${record.pending_version}`
            : `${record.pending_version} 待重启生效`}
        </Text>
      )}
      {record.failed_version && (
        <Text type="danger" style={{ fontSize: 11 }}>
          {record.failed_version} 加载失败，请检查活动包或导入更新版本
        </Text>
      )}
      {record.state === 'deleted' && record.deleted_at && (
        <Text type="secondary" style={{ fontSize: 11 }}>
          移除于 {formatBeijingTime(record.deleted_at, 'dateTimeSeconds')}
        </Text>
      )}
    </Flex>
  );

  const kindLabel = (record: PlatformItem) =>
    record.temporary ? '短期活动' : record.can_delete === false ? '常驻功能' : '长期活动';

  const renderState = (record: PlatformItem) => {
    const soldOut = record.state === 'expired' && record.end_reason === 'sold_out';
    if (record.removal_pending) {
      return <Tag color="warning" variant="filled">已停止 · 待清理</Tag>;
    }
    if (soldOut) {
      return <Tag variant="filled">红包已领完 · 已停止</Tag>;
    }
    if (record.state === 'running' && record.enabled === false) {
      return <Tag variant="filled">已关闭</Tag>;
    }
    const meta = STATE_LABELS[record.state] ?? { label: record.state, color: 'default' };
    return <Tag color={meta.color} variant="filled">{meta.label}</Tag>;
  };

  const renderEndAt = (record: PlatformItem) => (
    <Text type="secondary" className="tabular-nums ws-nowrap" style={{ fontSize: 12 }}>
      {formatBeijingTime(record.end_at, 'dateTimeSeconds')}
    </Text>
  );

  const renderEnabled = (record: PlatformItem) =>
    record.state === 'running' ? (
      <Switch
        size="small"
        checked={record.enabled !== false}
        disabled={featuresWorking}
        aria-label={`启用${record.title}`}
        onChange={(checked) => void handleToggleFeature(record, checked)}
      />
    ) : (
      <Text type="secondary">—</Text>
    );

  const renderOrder = (record: PlatformItem) => {
    const pos = sortableIds.indexOf(record.id);
    if (pos < 0) return <Text type="secondary">—</Text>;
    const move = (offset: number) => {
      const next = [...sortableIds];
      const target = next[pos + offset];
      const current = next[pos];
      if (!target || !current) return;
      next[pos] = target;
      next[pos + offset] = current;
      void handleSaveOrder(next);
    };
    return (
      <Space size={4}>
        <Text type="secondary" className="tabular-nums" style={{ minWidth: 18 }}>
          {pos + 1}
        </Text>
        <Button
          size="small"
          icon={<ArrowUpOutlined />}
          aria-label={`上移${record.title}`}
          disabled={featuresWorking || pos === 0}
          onClick={() => move(-1)}
        />
        <Button
          size="small"
          icon={<ArrowDownOutlined />}
          aria-label={`下移${record.title}`}
          disabled={featuresWorking || pos === sortableIds.length - 1}
          onClick={() => move(1)}
        />
      </Space>
    );
  };

  const renderActions = (record: PlatformItem) => (
    <>
      {record.active && (
        <Button size="small" type="link" href={record.home} style={{ paddingInline: 0 }}>
          打开
        </Button>
      )}
      {managePackages
        && record.state !== 'deleted'
        && (record.version || record.pending_version || record.failed_version) && (
          <Button
            size="small"
            type="link"
            icon={<ExportOutlined />}
            href={`/api/platforms/${encodeURIComponent(record.id)}/package`}
            style={{ paddingInline: 0 }}
          >
            导出
          </Button>
        )}
      {record.can_delete !== false && (record.state !== 'deleted' || record.removal_pending) && (
        <Button
          size="small"
          danger
          type="link"
          icon={<DeleteOutlined />}
          disabled={featuresWorking}
          style={{ paddingInline: 0 }}
          onClick={() => openDeleteModal(record)}
        >
          {record.removal_pending ? '继续清理' : '移除'}
        </Button>
      )}
    </>
  );

  const hasActions = (record: PlatformItem) =>
    Boolean(record.active)
    || (managePackages
      && record.state !== 'deleted'
      && Boolean(record.version || record.pending_version || record.failed_version))
    || (record.can_delete !== false && (record.state !== 'deleted' || record.removal_pending));

  const columns: TableColumnsType<PlatformItem> = [
    {
      title: '功能名称',
      key: 'title',
      render: (_, record) => renderTitle(record),
    },
    {
      title: '类型',
      key: 'kind',
      width: 96,
      render: (_, record) => kindLabel(record),
    },
    {
      title: '运行状态',
      key: 'state',
      width: 145,
      render: (_, record) => renderState(record),
    },
    {
      title: '结束时间',
      dataIndex: 'end_at',
      key: 'end_at',
      width: 165,
      render: (_, record) => renderEndAt(record),
    },
    {
      title: '启用',
      key: 'enabled',
      width: 75,
      render: (_, record) => renderEnabled(record),
    },
    {
      title: '排序',
      key: 'order',
      width: 120,
      render: (_, record) => renderOrder(record),
    },
    {
      title: '操作',
      key: 'actions',
      width: 185,
      render: (_, record) => (
        <Space size={6} wrap>
          {renderActions(record)}
        </Space>
      ),
    },
  ];

  return (
    <>
      <Flex vertical gap={12}>
        <Flex
          className="ws-platform-features-toolbar"
          align="center"
          justify="space-between"
          wrap
          gap={8}
        >
          <Text type="secondary" style={{ fontSize: 13 }}>
            关闭后停止后台任务与业务请求，配置和记录保留；重新开启立即生效。
          </Text>
          <Space className="ws-platform-features-actions" size={8} wrap>
            {managePackages && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".zip,application/zip"
                  style={{ display: 'none' }}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = '';
                    if (file) void handleImportPackage(file);
                  }}
                />
                <Button
                  icon={<UploadOutlined />}
                  disabled={featuresWorking}
                  onClick={() => fileInputRef.current?.click()}
                >
                  导入活动包
                </Button>
              </>
            )}
            <Button
              disabled={featuresWorking || isDefaultOrder}
              onClick={() => void handleSaveOrder([...defaultOrder])}
            >
              恢复默认顺序
            </Button>
          </Space>
        </Flex>

        {managePackages && (
          <Flex
            className="ws-platform-signature"
            vertical
            gap={6}
            style={{
              padding: '10px 12px',
              borderRadius: 8,
              border: `1px solid ${token.colorBorderSecondary}`,
              background: token.colorFillAlter,
            }}
          >
            <label htmlFor="platforms-package-signature">
              <Text strong style={{ fontSize: 12 }}>
                活动包 Ed25519 签名（可选，粘贴 .sig 文本）
              </Text>
            </label>
            <Input
              id="platforms-package-signature"
              size="small"
              allowClear
              disabled={featuresWorking}
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              aria-describedby="platforms-package-trust-note"
              placeholder="粘贴 .sig 文件中的 Base64/Hex 签名，随后点击“导入活动包”选择 ZIP 文件"
              value={packageSignature}
              onChange={(event) => setPackageSignature(event.target.value)}
            />
            <Text
              id="platforms-package-trust-note"
              type="secondary"
              style={{ fontSize: 12 }}
            >
              安全提示：活动包将在工具台主 Python 进程内直接加载执行（高信任边界，非沙箱隔离），请仅导入受信任来源的官方签名包；默认禁止未签名导入，且任何情况下均禁止未签名包覆盖内置活动。
            </Text>
          </Flex>
        )}

        {platformFeedback && (
          <Alert type={platformFeedback.type} showIcon title={platformFeedback.text} />
        )}
        {packageFeedback && (
          <Alert type={packageFeedback.type} showIcon title={packageFeedback.text} />
        )}

        {isCompact ? (
          featuresLoading && rows.length === 0 ? (
            <Flex justify="center" style={{ padding: '40px 20px' }}>
              <Spin description="正在读取功能状态…" />
            </Flex>
          ) : rows.length === 0 ? (
            <div style={{ padding: '32px 20px' }}>
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无数据" />
            </div>
          ) : (
            <div className="ws-mobile-card-list" role="list" aria-label="功能与活动包">
              {rows.map((record) => (
                <article
                  key={record.id}
                  className="ws-mobile-card"
                  role="listitem"
                  aria-label={record.title}
                >
                  <div className="ws-mobile-card-head">
                    {renderTitle(record)}
                    {renderState(record)}
                  </div>
                  <dl className="ws-mobile-card-meta">
                    <div className="ws-mobile-card-meta-item">
                      <dt>类型</dt>
                      <dd>{kindLabel(record)}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>结束时间</dt>
                      <dd>{renderEndAt(record)}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>启用</dt>
                      <dd>{renderEnabled(record)}</dd>
                    </div>
                    <div className="ws-mobile-card-meta-item">
                      <dt>排序</dt>
                      <dd>{renderOrder(record)}</dd>
                    </div>
                  </dl>
                  {hasActions(record) && (
                    <div className="ws-mobile-card-actions">{renderActions(record)}</div>
                  )}
                </article>
              ))}
            </div>
          )
        ) : (
          <Table
            rowKey="id"
            size="small"
            tableLayout="fixed"
            loading={featuresLoading}
            columns={columns}
            dataSource={rows}
            pagination={false}
            scroll={{ x: 860 }}
          />
        )}
      </Flex>

      <Modal
        open={deleteTarget !== null}
        title="永久移除活动"
        okText="永久移除"
        cancelText="取消"
        okButtonProps={{
          danger: true,
          loading: featuresWorking,
          disabled: !deleteTarget || deleteConfirmText !== deleteTarget.id,
        }}
        onOk={() => void handleConfirmDelete()}
        onCancel={closeDeleteModal}
      >
        {deleteTarget && (
          <Flex vertical gap={12}>
            <Text strong style={{ fontSize: 15 }}>
              {deleteTarget.title}
            </Text>
            <Alert
              type="error"
              showIcon
              title="此操作会停止该活动的全部任务，清空活动数据并移除活动模块。移除后无法恢复。共享账号及其他功能不受影响。"
            />
            <div>
              <Text style={{ display: 'block', marginBottom: 4 }}>
                请输入 <Text code>{deleteTarget.id}</Text> 确认移除
              </Text>
              <Input
                autoComplete="off"
                spellCheck={false}
                disabled={featuresWorking}
                value={deleteConfirmText}
                onChange={(event) => setDeleteConfirmText(event.target.value)}
                onPressEnter={() => void handleConfirmDelete()}
              />
            </div>
            {deleteError && <Alert type="error" showIcon title={deleteError} />}
          </Flex>
        )}
      </Modal>
    </>
  );
}
