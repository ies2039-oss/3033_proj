// Only the owner deploys this service. No upstream credentials or error bodies
// cross the boundary to the reviewer's RAGFlow instance.
const models = ['openai/gpt-oss-20b', 'openai/gpt-oss-120b'];
const fail = (status, message) => Response.json({error: {message}}, {status});

async function readChat(request) {
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let text = '', bytes = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    bytes += value.length;
    if (bytes > 65536) throw Error();
    text += decoder.decode(value, {stream: true});
  }
  const body = JSON.parse(text + decoder.decode());
  if (!models.includes(body.model) || !Array.isArray(body.messages) || !body.messages.length) throw Error();
  const allowed = ['model','messages','stream','stream_options','temperature','top_p','stop',
    'tools','tool_choice','parallel_tool_calls','reasoning_effort','include_reasoning',
    'frequency_penalty','presence_penalty','response_format','seed'];
  const chat = Object.fromEntries(allowed.filter(k => k in body).map(k => [k, body[k]]));
  if (chat.tools && chat.tools.some(t => t.type !== 'function')) throw Error();
  const max = body.max_completion_tokens ?? body.max_tokens ?? 4096;
  if (!Number.isSafeInteger(max) || max < 1) throw Error();
  chat.max_completion_tokens = Math.min(max, 4096);
  return chat;
}

export default {
  async fetch(request, env) {
    if (!env.GROQ_API_KEY || !/^[a-f0-9]{64}$/.test(env.REVIEW_CODE) ||
        !(Number(env.EXPIRES_AT) > Date.now()/1000)) return fail(403, 'Review access inactive');
    if (request.headers.get('Authorization') !== 'Bearer ' + env.REVIEW_CODE)
      return fail(401, 'Invalid review code');
    const path = new URL(request.url).pathname;
    if (request.method === 'GET' && path === '/v1/models')
      return Response.json({object:'list',data:models.map(id=>({id,object:'model'}))});
    if (request.method !== 'POST' || path !== '/v1/chat/completions') return fail(404,'Unknown route');
    if (!(await env.REQUESTS.limit({key:'orchard'})).success) return fail(429,'Wait one minute and retry');
    let body;
    try { body = await readChat(request); }
    catch { return fail(400,'Check model, messages, tools and 64 KiB request limit'); }
    try {
      const res = await fetch('https://api.groq.com/openai/v1/chat/completions', {
        method:'POST', redirect:'manual', headers: {
          'Content-Type':'application/json', Authorization:'Bearer '+env.GROQ_API_KEY
        }, body:JSON.stringify(body)
      });
      if (res.status >= 300 && res.status < 400) return fail(502,'Unexpected Groq redirect');
      if (!res.ok) return fail(res.status, res.status===429?'Groq rate limit reached':'Groq rejected the request');
      return new Response(res.body, {headers:{
        'Content-Type':res.headers.get('Content-Type') || 'application/json', 'Cache-Control':'no-store'
      }});
    } catch { return fail(502,'Groq unavailable'); }
  }
};
