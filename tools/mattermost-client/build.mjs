import {build} from 'esbuild';
import {readFileSync,writeFileSync} from 'node:fs';
const {outputFiles,metafile}=await build({
  stdin:{contents:'module.exports = require("@mattermost/client/lib/client4.js").default;',resolveDir:process.cwd()},
  platform:'browser',target:'es2020',format:'iife',globalName:'Client4',
  minify:true,bundle:true,write:false,metafile:true,
});
if(Object.values(metafile.outputs).some(o=>o.imports.length)) throw Error('External dependency');
console.log(Object.keys(metafile.inputs));
const notice=readFileSync('LICENSES.txt','utf8').trim().replaceAll('\r\n','\n');
writeFileSync(new URL('../../src/ghostco/browser/vendor/ghost-client.js', import.meta.url),`/*! ${notice} */
function ghostPreferencesClient(baseURL) {
  ${outputFiles[0].text}
  const client = new Client4();
  client.setUrl(baseURL);
  return client;
}
`);
