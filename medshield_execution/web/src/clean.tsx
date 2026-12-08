// Clean shell adapted from Design Sparx (Kelvin Kiprop, MIT).
// Upstream revision 8e6a4e7f9bab4b177affe9e1f32737c5a22c250b.
// Sources: src/layouts/app/{app,header-nav,side-nav}.tsx, src/theme/antd-themes.ts,
// and src/components/shared/card/card.tsx. License: web/third_party/Design-Sparx-MIT.txt.
import { Layout, theme } from 'antd';
import type { CardProps, ThemeConfig } from 'antd';
import { Card as AntdCard } from 'antd';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { Glyph } from './ui';

const PRIMARY_COLOR = '#0f6b62';

const SHAPE_MENU = {
  activeBarBorderWidth: 0,
  activeBarWidth: 0,
  itemBg: 'transparent',
  subMenuItemBg: 'transparent',
  itemBorderRadius: 6,
} as const;

export const cleanLight: ThemeConfig = {
  algorithm: theme.defaultAlgorithm,
  token: {
    colorPrimary: PRIMARY_COLOR,
    colorLink: PRIMARY_COLOR,
    colorLinkHover: PRIMARY_COLOR,
    colorLinkActive: PRIMARY_COLOR,
    borderRadius: 6,
  },
  components: {
    Layout: {
      bodyBg: '#f5f6fa',
      siderBg: '#ffffff',
      headerBg: '#ffffff',
      headerColor: 'rgba(0, 0, 0, 0.88)',
      triggerBg: '#ffffff',
      triggerColor: 'rgba(0, 0, 0, 0.45)',
    },
    Menu: SHAPE_MENU,
  },
};

type Props = { children: ReactNode } & CardProps;

export const CleanCard = ({ children, style, className = '', ...others }: Props) => {
  const { token } = theme.useToken();

  return (
    <AntdCard
      style={{ borderRadius: token.borderRadius, ...style }}
      className={'card design-style-clean panel ' + className}
      classNames={{ body: 'clean-card-body' }}
      {...others}
    >
      {children}
    </AntdCard>
  );
};

type Link = { key: string; label: string; icon: string; href: string };

export function CleanLayout({ brand, current, links, tools, children, footer }: {
  brand: ReactNode;
  current: string;
  links: Link[];
  tools: ReactNode;
  children: ReactNode;
  footer: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  return <Layout className="platform-shell" data-nav={collapsed ? 'collapsed' : 'expanded'}>
    <header className="platform-header">
      <div className="shell platform-top">{brand}{tools}</div>
      <div className="platform-navigation"><div className="shell platform-navigation-inner">
        <button type="button" className="platform-toggle" aria-expanded={!collapsed} aria-controls="platform-nav"
          aria-label={collapsed ? '展开导航' : '收起导航'} onClick={() => setCollapsed(value => !value)}>
          <Glyph name="record" size={16}/><span>工作区</span>
        </button>
        <nav aria-label="主导航" id="platform-nav" className="platform-subnav" hidden={collapsed}>
          {links.map(link => <a key={link.key} href={link.href} aria-current={current === link.key ? 'page' : undefined}>
            <Glyph name={link.icon} size={17}/>{link.label}
          </a>)}
        </nav>
      </div></div>
    </header>
    <Layout.Content className="platform-content">{children}</Layout.Content>
    <Layout.Footer className="platform-footer">{footer}</Layout.Footer>
  </Layout>;
}
