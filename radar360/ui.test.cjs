const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const script=fs.readFileSync(__dirname+'/index.html','utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
class E{
 constructor(){this.children=[];this.textContent='';this.value='';this.checked=false;this.attrs={}}
 append(...args){this.children.push(...args)}
 replaceChildren(...args){this.children=args}
 setAttribute(k,v){this.attrs[k]=v}
 addEventListener(k,v){this[k]=v}
}
const flush=()=>new Promise(r=>setImmediate(r));
function setup(){
 const elements=new Map(),fetches=[];
 const doc={getElementById(id){if(!elements.has(id))elements.set(id,new E());return elements.get(id)},createElement(){return new E()}};
 const ctx=vm.createContext({document:doc,URL,URLSearchParams,AbortController,Date,setTimeout,clearTimeout,fetch:(url,opts)=>new Promise((resolve,reject)=>fetches.push({url,signal:opts.signal,resolve,reject}))});
 vm.runInContext(script,ctx);
 const get=id=>doc.getElementById(id);
 return {ctx,fetches,get,search(term,live=false){vm.runInContext(`search(${JSON.stringify(term)},'all',${live})`,ctx)},async reply(i,items=[],sources=[]){fetches[i].resolve({ok:true,json:async()=>({items,sources,last_cycle:'2026-12-30T00:00:00Z'})});await flush()},async error(i){fetches[i].reject(new Error('Error de red'));await flush()}}
}
function row(title){return{title,url:'https://example.test/'+encodeURIComponent(title),source:'Prueba',type:'NOTICIAS',language:'es',time:'2026-12-30T00:00:00Z'}}
function titles(h){return h.get('results').children.flatMap(a=>a.children?.slice(1).map(z=>z.textContent)||[])}
test('respuestas de Ferrol no contaminan Heilbronn; señales abortadas',async()=>{
 const h=setup();await h.reply(0);
 h.search('Ferrol',true);h.search('Heilbronn',true);
 assert.equal(h.fetches[1].signal.aborted,true);assert.equal(h.fetches[2].signal.aborted,true);
 await h.reply(3,[row('Heilbronn')]);await h.reply(4,[]);
 assert.deepEqual(titles(h),['Heilbronn']);
 await h.reply(1,[row('Ferrol obsoleto')]);await h.error(2);
 assert.deepEqual(titles(h),['Heilbronn']);assert.match(h.get('status').textContent,/Heilbronn/)
});
test('fallo parcial conserva resultados y no confirma vacío',async()=>{
 const h=setup();await h.reply(0);h.search('Ferrol',true);
 await h.reply(1,[row('Ferrol')]);await h.error(2);
 assert.deepEqual(titles(h),['Ferrol']);assert.match(h.get('status').textContent,/Cobertura incompleta/);
 h.search('Desconocido',true);await h.reply(3,[]);await h.error(4);
 assert.match(h.get('results').children[0].textContent,/cobertura no confirmada/)
});
