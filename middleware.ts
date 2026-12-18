import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

// Blocks AI crawlers and common scraping / site-mirroring tools by user agent.
// This stops default-configured tools; a client that spoofs a browser user agent
// is handled by the Vercel Firewall (Bot Protection, AI Bots, rate limits).
const BLOCKED_AGENTS = [
  // AI crawlers and assistants
  'gptbot', 'chatgpt-user', 'oai-searchbot', 'claudebot', 'claude-user', 'claude-searchbot',
  'anthropic-ai', 'ccbot', 'perplexitybot', 'perplexity-user', 'bytespider', 'amazonbot',
  'meta-externalagent', 'meta-externalfetcher', 'facebookbot', 'cohere-ai', 'diffbot', 'youbot',
  'timpibot', 'imagesiftbot', 'omgili', 'ai2bot', 'petalbot', 'duckassistbot', 'mistralai-user',
  // Mirroring and scraping tools
  'wget', 'httrack', 'webcopier', 'webzip', 'teleport', 'offline explorer', 'sitesucker',
  'python-requests', 'python-urllib', 'python-httpx', 'aiohttp', 'scrapy', 'go-http-client',
  'curl/', 'libwww-perl', 'java/', 'okhttp', 'node-fetch', 'undici', 'axios/',
  'headlesschrome', 'phantomjs', 'puppeteer', 'playwright', 'selenium', 'firecrawl', 'jina',
];

export function middleware(request: NextRequest) {
  const ua = (request.headers.get('user-agent') ?? '').toLowerCase();

  if (!ua || BLOCKED_AGENTS.some(agent => ua.includes(agent))) {
    return new NextResponse('Automated access is not permitted.', {
      status: 403,
      headers: { 'content-type': 'text/plain; charset=utf-8', 'x-robots-tag': 'noai, noimageai' },
    });
  }

  const response = NextResponse.next();
  response.headers.set('x-robots-tag', 'noai, noimageai');
  return response;
}

export const config = {
  // robots.txt and sitemap stay reachable so crawlers can read the policy.
  matcher: ['/((?!_next/static|_next/image|favicon|robots\\.txt|sitemap\\.xml|rss\\.xml|atom\\.xml).*)'],
};
