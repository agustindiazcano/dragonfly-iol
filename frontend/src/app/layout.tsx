import type { Metadata } from 'next';
import { Providers } from '@/components/terminal/Providers';
import './globals.css';

export const metadata: Metadata = {
  title: 'Wield · Terminal',
  description: 'Terminal financiero multi-activo con datos del MCP de IOL y Trading System',
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="es" className="dark">
      <body className="min-h-screen bg-[#090e17] text-[#eef3fc] antialiased tabular-nums">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
