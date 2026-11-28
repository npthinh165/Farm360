// Only a fixed, operator-configured HTTPS origin; no URL from the browser may set it.
function message(text, status) {
  return new Response(text, {status, headers: {'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
}
export async function handle(request, env, fetchOrigin = fetch) {
  const publicUrl = new URL(request.url);
  let origin;
  try { origin = new URL(env.ORIGIN_URL); } catch { return message('Farm360 chưa cấu hình máy chủ.', 503); }
  if (origin.protocol !== 'https:' || origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash || origin.port || !env.PUBLIC_HOST || origin.host === env.PUBLIC_HOST || !env.PROXY_SECRET || env.PROXY_SECRET.length < 40) return message('Farm360 chưa cấu hình máy chủ.', 503);
  if (publicUrl.host !== env.PUBLIC_HOST) return message('Địa chỉ website không hợp lệ.', 421);
  if (publicUrl.protocol !== 'https:') {
    publicUrl.protocol = 'https:';
    return Response.redirect(publicUrl.toString(), 308);
  }
  if (['GET','HEAD'].includes(request.method) && publicUrl.pathname.startsWith('/static/')) {
    // Public static files only; no database, media or private files in the asset directory.
    const asset = new URL(publicUrl);
    asset.pathname = asset.pathname.slice('/static'.length);
    return env.ASSETS.fetch(new Request(asset, {method:request.method, headers:request.headers}));
  }
  const target = new URL(origin);
  target.pathname = publicUrl.pathname;
  target.search = publicUrl.search;
  const headers = new Headers(request.headers);
  for (const key of [...headers.keys()]) {
    if (key === 'host' || key === 'forwarded' || key.startsWith('x-forwarded-') || key.startsWith('x-farm360-') || ['connection','proxy-connection','keep-alive','transfer-encoding','upgrade','te','trailer','proxy-authorization','proxy-authenticate','content-length'].includes(key)) headers.delete(key);
  }
  headers.set('X-Farm360-Proxy-Secret', env.PROXY_SECRET);
  const ip = request.headers.get('CF-Connecting-IP');
  if (ip) headers.set('X-Farm360-Client-IP', ip);
  // Do not rewrite Origin or Referer: Django must validate the actual browser origin.
  const init = {method:request.method, headers, redirect:'manual', cache:'no-store'};
  if (!['GET','HEAD'].includes(request.method)) { init.body = request.body; init.duplex = 'half'; }
  try {
    const result = await fetchOrigin(target.toString(), init);
    const response = new Response(result.body, result);
    const location = response.headers.get('Location');
    if (location) {
      try {
        const redirect = new URL(location, target);
        if (redirect.origin === origin.origin && /^[a-z][a-z0-9+.-]*:|^\/\//i.test(location)) {
          redirect.protocol = 'https:'; redirect.host = publicUrl.host;
          response.headers.set('Location', redirect.toString());
        }
      } catch { /* keep relative redirects; never follow them with the shared secret */ }
    }
    response.headers.set('Cache-Control','private, no-store');
    return response;
  } catch { return message('Farm360: không kết nối được máy chủ Django. Hãy kiểm tra trạng thái Web app.', 502); }
}
export default {fetch: (request, env) => handle(request, env)};
