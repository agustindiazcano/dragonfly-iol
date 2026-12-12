import type { Metadata } from 'next';
import { TourLanding } from '@/components/tour/TourLanding';

export const metadata: Metadata = {
  title: 'Wield · Recorrido',
  description: 'Recorrido guiado por Wiel: la app, el agente y el bot, con un robot que te muestra cómo se usa.',
};

export default function TourPage() {
  return <TourLanding />;
}
