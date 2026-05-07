'use client';

import { SandboxProvider } from '@/components/pipeline-canvas/sandbox/SandboxProvider';

export default function CanvasLabPage() {
  return (
    <div style={{ width: '100%', height: '100vh', overflow: 'hidden', background: 'var(--bg)' }}>
      <SandboxProvider />
    </div>
  );
}
