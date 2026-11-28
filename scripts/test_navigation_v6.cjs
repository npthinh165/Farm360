// Run with: node scripts/test_navigation_v6.cjs
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname,'../static/farm/navigation.js'),'utf8');
const origin = 'https://farm360.test';
function test({path='/batches/1/', entries, ref='', oldState=null, length=2, fallback='/batches/', label='← Quay lại', iframe=false, authenticated=true, modifiers={}}) {
 const url = new URL(path, origin); let handler; const actions=[];
 const history={state:oldState,length,replaceState(s){this.state=s},back(){actions.push('history.back')}};
 const window={};window.top=iframe?{}:window;window.self=window;
 if(entries){const list=entries.map((path,i)=>({key:String(i),url:new URL(path,origin).href}));window.navigation={currentEntry:{index:list.length-1},entries:()=>list,traverseTo:key=>{actions.push('traverse:'+key);return {finished:Promise.resolve()}}};}
 const location={href:url.href,origin:url.origin,pathname:url.pathname,search:url.search,replace:u=>actions.push('replace:'+u)};
 const document={referrer:ref,body:{classList:{contains:()=>authenticated}},addEventListener:(n,h)=>{handler=h}};
 vm.runInNewContext(source,{window,document,history,location,URL});
 const link={href:new URL(fallback,origin).href,target:'',textContent:label};
 let prevented=false;
 handler?.({target:{closest:()=>link},button:0,preventDefault(){prevented=true},...modifiers});
 return {actions,prevented,state:history.state};
}
const cases=[
 ['filtered list -> detail',{entries:['/batches/?q=Ga&page=2','/batches/1/']},['traverse:0']],
 ['layout -> area detail',{path:'/livestock/areas/1/',entries:['/livestock/','/livestock/layout/','/livestock/areas/1/']},['traverse:1']],
 ['detail -> edit after reload',{path:'/batches/1/edit/',entries:['/batches/','/batches/1/','/batches/1/edit/'],oldState:{farm360PageBack:origin+'/batches/1/'}},['traverse:1']],
 ['ignore fragment-only entry',{entries:['/batches/?q=Ga','/batches/1/#top','/batches/1/']},['traverse:0']],
 ['direct entry fallback',{entries:['/batches/1/']},['replace:'+origin+'/batches/']],
 ['external previous not followed',{entries:['https://outside.test/','/batches/1/']},['replace:'+origin+'/batches/']],
 ['login previous not followed',{entries:['/accounts/login/','/batches/1/']},['replace:'+origin+'/batches/']],
 ['old browser same-origin referrer',{ref:origin+'/batches/?q=Ga'},['history.back']],
 ['old browser refresh retains source',{oldState:{farm360PageBack:origin+'/batches/?q=Ga'}},['history.back']],
 ['old browser direct entry',{length:1},['replace:'+origin+'/batches/']],
 ['modal retains normal href',{iframe:true},[]],
 ['cancel retains normal href',{label:'Hủy'},[]],
 ['new tab shortcut',{modifiers:{ctrlKey:true}},[]],
 ['external fallback not intercepted',{entries:['/batches/1/'],fallback:'https://outside.test/'},[]],
];
for(const [name,params,expected] of cases){assert.deepEqual(test(params).actions,expected,name);console.log('PASS',name)}
console.log(`${cases.length}/${cases.length} navigation logic tests passed (mock browser API).`);
