import { useState } from 'react';
import Sidebar from '../components/Sidebar';
import Header from '../components/Header';

/**
 * Shared layout shell wrapping Dashboard, Chat, Documents, and Settings.
 */
export default function MainLayout({ title, headerActions = null, children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);

  return (
    <div className="app-shell">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="app-main">
        <Header
          title={title}
          onMenuClick={() => setSidebarOpen(true)}
          actions={headerActions}
        />
        <main style={{ flex: 1, minWidth: 0 }}>{children}</main>
      </div>
    </div>
  );
}
