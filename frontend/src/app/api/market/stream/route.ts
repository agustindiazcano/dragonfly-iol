import { getLiveMarketSnapshot } from '@/lib/marketFeed';

export const dynamic = 'force-dynamic';

export async function GET(request: Request) {
  const encoder = new TextEncoder();
  let intervalId: ReturnType<typeof setInterval> | null = null;

  const stream = new ReadableStream({
    async start(controller) {
      const sendSnapshot = async () => {
        try {
          const snapshot = await getLiveMarketSnapshot();
          const payload = `data: ${JSON.stringify(snapshot)}\n\n`;
          controller.enqueue(encoder.encode(payload));
        } catch {
          // Ignore transient errors during stream cycle
        }
      };

      await sendSnapshot();
      intervalId = setInterval(sendSnapshot, 5000);

      request.signal.addEventListener('abort', () => {
        if (intervalId) clearInterval(intervalId);
        try {
          controller.close();
        } catch {
          // Already closed
        }
      });
    },
    cancel() {
      if (intervalId) clearInterval(intervalId);
    },
  });

  return new Response(stream, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      Connection: 'keep-alive',
    },
  });
}
