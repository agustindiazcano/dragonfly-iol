import type { Metadata } from 'next';
import { Barlow_Condensed, Share_Tech_Mono } from 'next/font/google';
import { Providers } from '@/components/terminal/Providers';
import { TourProvider } from '@/components/tour/TourProvider';
import './globals.css';

const barlowCondensed = Barlow_Condensed({
  subsets: ['latin'],
  weight: ['500', '600', '700'],
  variable: '--font-eva-telop',
});

const shareTechMono = Share_Tech_Mono({
  subsets: ['latin'],
  weight: '400',
  variable: '--font-eva-mono',
});

export const metadata: Metadata = {
  title: 'Wiel · Terminal',
  description: 'Terminal financiero multi-activo con datos del MCP de IOL y Trading System',
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="es" className={`dark ${barlowCondensed.variable} ${shareTechMono.variable}`}>
      <body className="min-h-screen bg-[#070b14] text-[#eef3fc] antialiased tabular-nums">
        <TourProvider>
          <Providers>{children}</Providers>
        </TourProvider>
      </body>
    </html>
  );
}
