import type { Metadata } from 'next';
import { McpLanding } from '@/components/mcp/McpLanding';

export const metadata: Metadata = {
  title: 'Wield · Conectar MCP',
  description:
    'Conectá el servidor MCP cuantitativo de Wield en 1 comando con Claude, ChatGPT, Gemini y Antigravity.',
};

export default function McpPage() {
  return <McpLanding />;
}
