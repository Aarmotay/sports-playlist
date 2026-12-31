'use strict';

const nativeFetch = globalThis.__PPV_NATIVE_FETCH;
const allowedHosts = new Set([
  'taifood-blog.asia',
  'embedindia.st',
  'embedindia.com',
  'streamer.st',
]);

async function safeFetch(url, options = {}) {
  if (!nativeFetch) {
    throw new Error('Native fetch preload was not initialized');
  }

  const {
    timeoutMs,
    profile,
    attempts,
    guardExternal,
    transport,
    ...requestOptions
  } = options;

  if (timeoutMs && !requestOptions.signal) {
    requestOptions.signal = AbortSignal.timeout(timeoutMs);
  }

  let nextUrl = new URL(String(url));
  let nextOptions = { ...requestOptions, redirect: 'manual' };
  for (let redirects = 0; redirects <= 3; redirects += 1) {
    if (
      !['http:', 'https:'].includes(nextUrl.protocol)
      || !allowedHosts.has(nextUrl.hostname)
      || nextUrl.username
      || nextUrl.password
    ) {
      throw new Error(`Blocked resolver request host: ${nextUrl.hostname}`);
    }

    const response = await nativeFetch(nextUrl, nextOptions);
    const location = response.headers.get('location');
    if (![301, 302, 303, 307, 308].includes(response.status) || !location) {
      return response;
    }
    if (redirects === 3) {
      await response.body?.cancel();
      throw new Error('Resolver redirect limit exceeded');
    }

    const redirectUrl = new URL(location, nextUrl);
    const method = String(nextOptions.method || 'GET').toUpperCase();
    if (response.status === 303 || ([301, 302].includes(response.status) && method === 'POST')) {
      nextOptions = { ...nextOptions, method: 'GET', body: undefined };
    }
    await response.body?.cancel();
    nextUrl = redirectUrl;
  }

  throw new Error('Resolver redirect limit exceeded');
}

module.exports = { safeFetch };
