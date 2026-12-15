import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './worker.mjs';

const env = {REVIEW_CODE:'a'.repeat(64), GROQ_API_KEY:'dummy-upstream', EXPIRES_AT:Date.now()/1000+120,
  REQUESTS:{limit:async()=>({success:true})}};
function send(model, settings = env, code = env.REVIEW_CODE) {
  return worker.fetch(new Request('https://test.invalid/v1/chat/completions',{
    method:'POST',headers:{Authorization:'Bearer '+code},
    body:JSON.stringify({model,messages:[{role:'user',content:'hi'}],max_tokens:9000,stream:true})
  }),settings);
}
test('access, expiry, model allowlist and throttling',async()=>{
  assert.equal((await send('invalid',env,'other')).status,401);
  assert.equal((await send('invalid',{...env,EXPIRES_AT:1})).status,403);
  assert.equal((await send('invalid')).status,400);
  assert.equal((await send('invalid',{...env,REQUESTS:{limit:async()=>({success:false})}})).status,429);
});
test('both models stream through the fixed endpoint and upstream errors stay private',async t=>{
  const upstream = t.mock.method(globalThis,'fetch',async(url,init)=>{
    assert.equal(url,'https://api.groq.com/openai/v1/chat/completions');
    assert.equal(init.redirect,'manual');
    assert.equal(init.headers.Authorization,'Bearer dummy-upstream');
    assert.equal(JSON.parse(init.body).max_completion_tokens,4096);
    return new Response('data: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
  });
  for(const model of ['openai/gpt-oss-20b','openai/gpt-oss-120b']) {
    const res=await send(model);
    assert.equal(await res.text(),'data: [DONE]\n\n');
  }
  upstream.mock.mockImplementation(async()=>new Response('private error',{status:429}));
  const res=await send('openai/gpt-oss-20b');
  assert.equal(res.status,429);
  assert.doesNotMatch(await res.text(),/private|dummy/);
});
