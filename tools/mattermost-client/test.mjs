import vm from 'node:vm';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const js=readFileSync(new URL('../../src/ghostco/browser/vendor/ghost-client.js', import.meta.url),'utf8');
const id='mockuser', prefs=[{user_id:id,category:'ghost',name:'calendar',value:'[]'}];
const calls=[];
const ctx={document:{cookie:'MMCSRF=mock-test'},FormData,Headers,URL,URLSearchParams,
  fetch:async(url,opts)=>{
    calls.push({url,...opts});
    return Response.json(opts.method==='get'?prefs:{status:'OK'});
  }};
const keys=Object.keys(ctx);
const factory=vm.runInNewContext('(function(){"use strict";\n'+js+'\nreturn ghostPreferencesClient;})();',ctx,{timeout:1000});
const base='https://mock.invalid/subpath';
const client=factory(base);
assert.equal(client.getUrl(),base);
assert.deepEqual(await client.getUserPreferences(id),prefs);
assert.deepEqual(await client.savePreferences(id,prefs),{status:'OK'});
assert.deepEqual(Object.keys(ctx),keys);
assert.deepEqual(calls.map(r=>r.method),['get','put']);
for(const r of calls){
  assert.equal(r.url,base+'/api/v4/users/'+id+'/preferences');
  assert.equal(r.credentials,'include');
  const h=new Headers(r.headers);
  assert.equal(h.get('Authorization'),null);
  assert.equal(h.get('Cookie'),null);
  assert.equal(h.get('X-CSRF-Token'),r.method==='get'?null:'mock-test');
  assert.equal(r.body,r.method==='get'?undefined:JSON.stringify(prefs));
  if(r.method==='put') assert.match(h.get('content-type'),/^application\/json/);
  console.log(r.method,r.url,r.credentials,h.get('X-Requested-With'),r.body);
}
console.log(Buffer.byteLength(js),createHash('sha256').update(js).digest('hex'));
