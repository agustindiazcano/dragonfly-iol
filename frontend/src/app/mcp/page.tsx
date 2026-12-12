import type { Metadata } from 'next';
import { McpLanding } from '@/components/mcp/McpLanding';

export const metadata: Metadata = {
  title: 'Wiel · Conectar MCP',
  description:
    'Conectá el servidor MCP cuantitativo de Wiel en 1 comando con Claude, ChatGPT, Gemini y Antigravity.',
};

export default function McpPage() {
  return <McpLanding />;
}
