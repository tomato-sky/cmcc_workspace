import { cleanup, render, screen, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { WorkspaceProviders } from '../core/providers';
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
});
