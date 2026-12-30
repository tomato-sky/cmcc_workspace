import { cleanup, render, screen, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { WorkspaceProviders } from '../core/providers';
import { PlatformFeaturesTab } from '../pages/platforms/PlatformFeaturesTab';
import { PlatformLedgerTab } from '../pages/platforms/PlatformLedgerTab';
import type { PlatformsFeaturesState } from '../pages/platforms/usePlatformsFeatures';
import { WorkspaceShell, mobileTabForPath } from '../shell/WorkspaceShell';

afterEach(() => {
  cleanup();
  window.history.replaceState(null, '', '/');
  vi.restoreAllMocks();
});

function mockShellFetch() {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
    new Response(JSON.stringify({ features: [], counts: {} }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }),
  );
}

function mockViewport(desktop: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation((query: string) => ({
    matches: desktop ? query.includes('min-width') : false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }));
}

describe('mobile bottom tab bar', () => {
  it('maps management pages to their mobile-home tab', () => {
    expect(mobileTabForPath('/accounts')).toBe('numbers');
    expect(mobileTabForPath('/platforms')).toBe('rights');
    expect(mobileTabForPath('/coupons')).toBe('quota');
    expect(mobileTabForPath('/information')).toBe('quota');
    expect(mobileTabForPath('/checkin')).toBe('overview');
  });

  it('keeps the /mobile tab bar on phone width with the owning tab active', () => {
    mockShellFetch();
    mockViewport(false);
    window.history.replaceState(null, '', '/accounts');
    render(
      <WorkspaceProviders>
        <WorkspaceShell title="账号管理">
          <div>账号列表</div>
        </WorkspaceShell>
      </WorkspaceProviders>,
    );
    const tabbar = screen.getByRole('navigation', { name: '移动端底栏' });
    const links = within(tabbar).getAllByRole('link');
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      '/mobile#mh-overview',
      '/mobile#mh-numbers',
      '/mobile#mh-rights',
      '/mobile#mh-quota',
      '/mobile#mh-account',
    ]);
    expect(within(tabbar).getByRole('link', { name: /号码/ })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });

  it('does not render the tab bar on desktop width', () => {
    mockShellFetch();
    mockViewport(true);
    window.history.replaceState(null, '', '/platforms');
    render(
      <WorkspaceProviders>
        <WorkspaceShell title="平台管理">
          <div>平台列表</div>
        </WorkspaceShell>
      </WorkspaceProviders>,
    );
    expect(screen.queryByRole('navigation', { name: '移动端底栏' })).toBeNull();
  });
});


describe('platform tables become cards on phone width', () => {
  function featuresStub() {
    const handleToggleFeature = vi.fn(async () => {});
    const handleSaveOrder = vi.fn(async () => {});
    const openDeleteModal = vi.fn();
    const stub = {
      rows: [
        {
          id: 'feat-a', title: '功能甲', home: '/a', state: 'running', active: true,
          enabled: true, version: '1.0.0', end_at: null, can_delete: true,
        },
        {
          id: 'feat-b', title: '功能乙', home: '/b', state: 'running', active: true,
          enabled: false, end_at: null, can_delete: true,
        },
      ],
      defaultOrder: ['feat-a', 'feat-b'],
      featuresLoading: false,
      featuresWorking: false,
      platformFeedback: null,
      packageFeedback: null,
      packageSignature: '',
      setPackageSignature: vi.fn(),
      deleteTarget: null,
      deleteConfirmText: '',
      setDeleteConfirmText: vi.fn(),
      deleteError: '',
      sortableIds: ['feat-a', 'feat-b'],
      isDefaultOrder: true,
      handleSaveOrder,
      handleToggleFeature,
      handleImportPackage: vi.fn(async () => {}),
      handleConfirmDelete: vi.fn(async () => {}),
      openDeleteModal,
      closeDeleteModal: vi.fn(),
    } as unknown as PlatformsFeaturesState;
    return { stub, handleToggleFeature, handleSaveOrder, openDeleteModal };
  }

  it('renders feature cards (no table) with switch, order and actions on phone', () => {
    mockViewport(false);
    const { stub, handleToggleFeature, handleSaveOrder } = featuresStub();
    const { container } = render(
      <WorkspaceProviders motion={false}>
        <PlatformFeaturesTab features={stub} managePackages />
      </WorkspaceProviders>,
    );
    expect(container.querySelector('.ant-table')).toBeNull();
    const list = screen.getByRole('list', { name: '功能与活动包' });
    const cards = within(list).getAllByRole('listitem');
    expect(cards).toHaveLength(2);
    expect(within(cards[0]!).getByText('功能甲')).toBeInTheDocument();
    expect(within(cards[0]!).getByText('运行中')).toBeInTheDocument();
    expect(within(cards[1]!).getByText('已关闭')).toBeInTheDocument();
    // 开关/排序在卡片里仍可操作
    screen.getByLabelText('启用功能甲').click();
    expect(handleToggleFeature).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'feat-a' }),
      false,
    );
    screen.getByLabelText('下移功能甲').click();
    expect(handleSaveOrder).toHaveBeenCalledWith(['feat-b', 'feat-a']);
    expect(within(cards[0]!).getByRole('link', { name: /打\s*开/ })).toBeInTheDocument();
  });

  it('keeps the feature table on desktop width', () => {
    mockViewport(true);
    const { stub } = featuresStub();
    const { container } = render(
      <WorkspaceProviders motion={false}>
        <PlatformFeaturesTab features={stub} managePackages />
      </WorkspaceProviders>,
    );
    expect(container.querySelector('.ant-table')).not.toBeNull();
    expect(screen.queryByRole('list', { name: '功能与活动包' })).toBeNull();
    expect(screen.getAllByText('功能名称').length).toBeGreaterThan(0);
  });

  it('renders ledger entries as cards on phone width', async () => {
    mockViewport(false);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      new Response(
        JSON.stringify({
          month: '2026-12',
          count: 1,
          by_category: {},
          by_account: {},
          entries: [
            {
              at: '2026-12-30T09:00:00', account: '138****0001', source: '签到有礼',
              name: '话费券', amount: '5', unit: '元', category: 'coupon', counted: true,
            },
          ],
          note: '测试',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    const { container } = render(
      <WorkspaceProviders motion={false}>
        <PlatformLedgerTab />
      </WorkspaceProviders>,
    );
    expect(await screen.findByText('话费券')).toBeInTheDocument();
    expect(container.querySelector('.ant-table')).toBeNull();
    const list = screen.getByRole('list', { name: '到账台账' });
    expect(within(list).getByText('5元')).toBeInTheDocument();
    expect(within(list).getByText('138****0001')).toBeInTheDocument();
  });
});

describe('mobile responsive stylesheet contract', () => {
  const css = readFileSync(resolve(__dirname, '../core/styles/mobile.css'), 'utf8');

  it('scopes every rule to phone width so desktop layout is untouched', () => {
    expect(css).toContain('@media (max-width: 767.98px)');
    const outsideMedia = css.replace(/@media \(max-width: 767\.98px\) \{[\s\S]*\}\s*$/, '');
    expect(outsideMedia).not.toMatch(/\.ant-btn\s*\{/);
  });

  it('lays out account management for phone width without horizontal overflow', () => {
    // 页头操作与账号卡底部操作等分整行，搜索独占一行
    expect(css).toMatch(/\.ws-acct-page-actions \.ant-space-item \{[^}]*flex: 1 1 0/);
    expect(css).toMatch(/\.ws-acct-pool-search \{[^}]*flex: 1 1 100%/);
    expect(css).toMatch(/\.ws-acct-pool-filter \.ant-segmented-item \{[^}]*flex: 1 1 0/);
    expect(css).toMatch(/\.ws-acct-item-actions \{[^}]*flex-wrap: nowrap;[^}]*width: 100%/);
    expect(css).toMatch(/\.ws-acct-item \{[^}]*border-radius: 16px/);
    expect(css).toMatch(/\.ws-acct-stat-card \{[^}]*min-block-size: 96px/);
    // 深浅色走 --ws-* 变量，不写死浅色底
    expect(css).toMatch(/\.ant-btn-dangerous\.ant-btn-text \{[^}]*background: var\(--ws-danger-bg\)/);
  });

  it('gives touch targets at least 44px and 16px input text', () => {
    expect(css).toMatch(/\.ant-btn \{[^}]*min-block-size: 44px/);
    expect(css).toMatch(/\.ant-btn-sm \{[^}]*min-block-size: 44px/);
    expect(css).toMatch(/\.ant-switch \{[^}]*height: 31px;[^}]*min-width: 51px/);
    expect(css).toMatch(/font-size: 16px/);
    expect(css).toMatch(/\.ws-mobile-tabbar \{[^}]*position: fixed/);
  });

  it('styles table-to-card lists with theme variables and 44px actions', () => {
    expect(css).toMatch(/\.ws-mobile-card \{[^}]*border-radius: 16px;[^}]*background: var\(--ws-paper\)/);
    expect(css).toMatch(/\.ws-mobile-card-meta \{[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
    expect(css).toMatch(/\.ws-mobile-card-actions \.ant-btn \{[^}]*flex: 1 1 0;[^}]*min-block-size: 44px/);
    expect(css).toMatch(/\.ws-platform-features-actions \.ant-space-item \{[^}]*flex: 1 1 0/);
    expect(css).toMatch(/\.ws-ledger-month \{[^}]*width: 100%/);
    expect(css).toMatch(/\.ws-notify-actions \.ant-btn \{[^}]*width: 100%/);
  });
});
