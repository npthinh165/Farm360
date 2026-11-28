import test from 'node:test';
import assert from 'node:assert/strict';
import {handle} from './worker.mjs';
const secret = 'a'.repeat(64);
const env = {PUBLIC_HOST:'farm360.example.workers.dev',ORIGIN_URL:'https://farm360.pythonanywhere.com',PROXY_SECRET:secret,ASSETS:{fetch: async req => new Response(new URL(req.url).pathname)}};
const base='https://'+env.PUBLIC_HOST;
test('fails closed with missing config and unexpected hosts',async()=>{
  assert.equal((await handle(new Request(base),{})).status,503);
  assert.equal((await handle(new Request('https://other.workers.dev'),env)).status,421);
});
test('static files served from binding; no origin request',async()=>{
  const response=await handle(new Request(base+'/static/farm/app.js?v=11.1'),env,()=>assert.fail('origin called'));
  assert.equal(await response.text(),'/farm/app.js');
});
test('POST: body, query, cookies, CSRF headers and original method preserved; spoofed headers removed',async()=>{
  const body=new URLSearchParams({action:'approve_now',csrfmiddlewaretoken:'token',quantity:'5'});
  const req=new Request(base+'/operations/new/transfer/?modal=1&area=2',{method:'POST',headers:{Origin:base,Referer:base+'/record/',Cookie:'sessionid=abc; csrftoken=def','X-CSRFToken':'token','X-Requested-With':'XMLHttpRequest','X-Farm360-Proxy-Secret':'attacker','X-Forwarded-Host':'attacker','CF-Connecting-IP':'203.0.113.5'},body});
  const res=await handle(req,env,async(url,init)=>{
    assert.equal(url,env.ORIGIN_URL+'/operations/new/transfer/?modal=1&area=2');
    assert.equal(init.method,'POST');assert.equal(init.redirect,'manual');assert.equal(init.cache,'no-store');
    assert.equal(init.headers.get('origin'),base);assert.equal(init.headers.get('referer'),base+'/record/');
    assert.equal(init.headers.get('cookie'),'sessionid=abc; csrftoken=def');assert.equal(init.headers.get('x-csrftoken'),'token');
    assert.equal(init.headers.get('x-requested-with'),'XMLHttpRequest');assert.equal(init.headers.get('x-farm360-proxy-secret'),secret);
    assert.equal(init.headers.get('x-farm360-client-ip'),'203.0.113.5');assert.equal(init.headers.has('x-forwarded-host'),false);
    assert.equal(await new Response(init.body).text(),body.toString());
    return new Response(null,{status:302,headers:{Location:'/livestock/'}});
  });assert.equal(res.status,302);assert.equal(res.headers.get('location'),'/livestock/');assert.equal(res.headers.get('cache-control'),'private, no-store');
});
test('multiple cookies, origin redirect and no-store survive',async()=>{
  const headers=new Headers({Location:env.ORIGIN_URL+'/accounts/login/'});
  headers.append('Set-Cookie','sessionid=abc; Secure; HttpOnly; Path=/');headers.append('Set-Cookie','csrftoken=def; Secure; Path=/');
  const r=await handle(new Request(base),env,async()=>new Response(null,{status:302,headers}));
  assert.equal(r.headers.get('location'),base+'/accounts/login/');assert.equal(r.headers.getSetCookie().length,2);
});
test('multipart and Excel binary payload intact',async()=>{
  const form=new FormData();form.set('image',new Blob(['image bytes'],{type:'image/png'}),'test.png');
  const req=new Request(base+'/incidents/new/',{method:'POST',body:form});
  const r=await handle(req,env,async(_,init)=>{
    const parsed=await new Response(init.body,{headers:init.headers}).formData();
    assert.equal(await parsed.get('image').text(),'image bytes');
    return new Response(new Uint8Array([80,75,3,4]),{headers:{'Content-Disposition':'attachment; filename="report.xlsx"','Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}});
  });assert.deepEqual([...new Uint8Array(await r.arrayBuffer())],[80,75,3,4]);assert.match(r.headers.get('content-disposition'),/report.xlsx/);
});
test('path with double slash cannot switch upstream; external redirect not followed',async()=>{
  let calls=0;const r=await handle(new Request(base+'//evil.example/path?q=1'),env,async(url,init)=>{
    calls++;assert.equal(new URL(url).origin,env.ORIGIN_URL);assert.equal(init.redirect,'manual');return new Response(null,{status:302,headers:{Location:'https://external.example/'}});
  });assert.equal(calls,1);assert.equal(r.headers.get('location'),'https://external.example/');
});
test('failure is 502, not successful save; http redirects to https',async()=>{
  assert.equal((await handle(new Request(base),env,async()=>{throw Error('offline')})).status,502);
  assert.equal((await handle(new Request('http://'+env.PUBLIC_HOST+'/'),env)).status,308);
});
test('Vietnamese Excel filename preserved through proxy', async () => {
  const header = "attachment; filename*=utf-8''" + encodeURIComponent('Sổ thu chi - 28-11-2026.xlsx');
  const r = await handle(new Request(base+'/export/finance/'), env, async () => new Response(new Uint8Array([80,75,3,4]), {headers:{'Content-Disposition':header}}));
  assert.equal(r.headers.get('content-disposition'), header);
  assert.deepEqual([...new Uint8Array(await r.arrayBuffer())],[80,75,3,4]);
});
