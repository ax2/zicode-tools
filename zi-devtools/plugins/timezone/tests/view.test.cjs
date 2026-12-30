const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(path.join(root,'views/main.html'),'utf8'),script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const fixtures=JSON.parse(fs.readFileSync(path.join(root,'fixtures.json'),'utf8')).cases,fixture=id=>fixtures.find(c=>c.id===id);
assert.doesNotMatch(script,/innerHTML|\bfetch\s*\(|XMLHttpRequest|WebSocket|localStorage|sessionStorage|x-zicode-desktop-token|grantId/);
class Element{
 constructor(tag,id,doc){this.tagName=tag;this.id=id;this.doc=doc;this.value='';this.dataset={};this.hidden=false;this.disabled=false;this.children=[];this.listeners={};this.attributes={};this._text=''}
 set textContent(value){this._text=String(value);this.children=[]}get textContent(){return this._text+this.children.map(c=>c.textContent).join('')}
 append(...children){for(const c of children){if(c.tagName==='fragment')this.children.push(...c.children);else this.children.push(c)}}
 replaceChildren(...children){this._text='';this.children=[];this.append(...children)}setAttribute(k,v){this.attributes[k]=v}
 addEventListener(k,f){this.listeners[k]=f}async emit(k,event={}){return this.listeners[k]?.(event)}focus(){this.doc.activeElement=this}showModal(){this.open=true}close(){this.open=false}
}
async function harness(invoke){
 const elements=new Map(),doc={listeners:{},getElementById(id){return elements.get(id)},createElement(tag){return new Element(tag,'',this)},createDocumentFragment(){return new Element('fragment','',this)},addEventListener(k,f){this.listeners[k]=f},createRange(){return{selectNodeContents(){}}}};
 for(const m of html.matchAll(/\bid="([^"]+)"/g))elements.set(m[1],new Element('div',m[1],doc));
 doc.getElementById('source-zone').value='Asia/Shanghai';doc.getElementById('result-content').hidden=true;
 const calls=[],dirty=[],callbacks={},events={};let contextGets=0;
 const sdk={ready:async()=>{},context:{get:async()=>{contextGets++;return{}}},setDirty:v=>dirty.push(v),capabilities:{invoke:async(cap,input)=>{calls.push({cap,input});return invoke?.(cap,input)}},navigation:{onOpenTool:f=>callbacks.tool=f,onOpenViewOperation:f=>callbacks.view=f}};
 const window={zicode:sdk,addEventListener:(k,f)=>events[k]=f,getSelection:()=>({removeAllRanges(){},addRange(){}})};
 vm.runInNewContext(script,{window,document:doc,TextEncoder,setTimeout,clearTimeout,console});await new Promise(setImmediate);
 const h={get:id=>doc.getElementById(id),calls,dirty,callbacks,events,contextGets,click:id=>doc.getElementById(id).emit('click')};
 h.fill=async(id,value)=>{h.get(id).value=value;await h.get(id).emit('input')};h.source=async(local,zone)=>{await h.fill('local-time',local);await h.fill('source-zone',zone)};
 h.targets=async zones=>{while(h.get('targets').children.length)await h.get('targets').children[0].children[1].emit('click');for(const zone of zones){await h.fill('target-zone',zone);await h.click('add')}};
 return h;
}
async function main(){let checks=0;
 const mapInvoke=(cap,input)=>{
  if(cap==='devtools.timezone.check'&&input.localTime==='1900-01-01 00:00'&&input.sourceZone==='UTC')return {contractVersion:'1.0.0-rc.1',ok:true,error:null,data:{text:JSON.stringify({sourceZone:'UTC',localTime:'1900-01-01 00:00:00',result:{status:'unique',candidate:{utc:'1900-01-01T00:00:00Z',offset:'+00:00',abbreviation:'UTC'}}})}};
  const found=fixtures.find(c=>c.capabilityId===cap&&JSON.stringify(c.input)===JSON.stringify(input));assert.ok(found,'Known wire fixture '+JSON.stringify({cap,input}));return found.nativeExpected
 };
 let h=await harness(mapInvoke);assert.equal(h.calls.length,0);assert.equal(h.callbacks.tool({capabilityId:'unknown'}),'not_found');assert.equal(h.callbacks.view({operationId:'unknown'}),'not_found');assert.equal(h.callbacks.tool({capabilityId:'devtools.timezone.convert'}),'opened');assert.equal(h.callbacks.view({operationId:'devtools.timezone.workbench'}),'opened');assert.equal(h.calls.length,0);checks++;
 await h.source('2026-11-01 01:30','America/New_York');await h.click('check');assert.equal(h.calls.length,1);assert.equal(h.get('choices').children.length,2);assert.match(h.get('choices').textContent,/-04:00.*-05:00/);checks++;
 await h.targets(['UTC','Asia/Shanghai']);await h.click('convert');assert.equal(h.calls.length,1);assert.match(h.get('status').textContent,/先选择/);checks++;
 for(const [index,id]of [[0,'fold-earlier'],[1,'fold-later']]){const radio=h.get('choices').children[index].children[0];radio.checked=true;await radio.emit('change');await h.click('convert');assert.equal(h.get('result-rows').children.length,2);assert.equal(h.get('raw').value,fixture(id).nativeExpected.data.text)}checks++;
 await h.source('2011-12-30 12:00','Pacific/Apia');await h.click('check');assert.match(h.get('gap-hint').textContent,/2011-12-29 23:59:00.*2011-12-31 00:00:00/);const before=h.calls.length;await h.click('convert');assert.equal(h.calls.length,before);assert.equal(h.get('local-time').value,'2011-12-30 12:00');checks++;
 h=await harness(mapInvoke);await h.source('1900-01-01 00:00','UTC');await h.targets(['Europe/Paris']);await h.click('convert');assert.equal(h.calls.length,2);assert.match(h.get('result-rows').textContent,/\+00:09:21/);await h.fill('local-time','1900-01-02 00:00');assert.equal(h.get('result-content').hidden,true);assert.equal(h.get('raw').value,'');checks++;
 h=await harness(()=>{throw Error('Should not call')});await h.source('2026-01-01 09:00','UTC');await h.targets(['UTC']);await h.fill('target-zone','UTC');await h.click('add');assert.match(h.get('status').textContent,/已在列表/);assert.equal(h.get('targets').children.length,1);await h.click('convert');assert.match(h.get('status').textContent,/尚未添加/);assert.equal(h.calls.length,0);checks++;
 await h.targets(['UTC','Asia/Shanghai','Europe/London','Europe/Paris','Asia/Tokyo','Pacific/Apia','Asia/Kathmandu','America/New_York']);assert.equal(h.get('add').disabled,true);await h.fill('target-zone','Europe/Berlin');await h.click('add');assert.equal(h.get('targets').children.length,8);checks++;
 await h.source('x'.repeat(65),'UTC');await h.fill('target-zone','');await h.click('check');assert.match(h.get('status').textContent,/64/);assert.equal(h.calls.length,0);checks++;
 h=await harness(()=>{throw Error('Should not call')});await h.fill('local-time','draft');await h.click('clear');assert.equal(h.get('clear-dialog').open,true);await h.click('clear-cancel');assert.equal(h.get('local-time').value,'draft');await h.click('clear');await h.click('clear-confirm');assert.equal(h.get('local-time').value,'');assert.equal(h.dirty.at(-1),false);checks++;
 let release;h=await harness(()=>new Promise(r=>release=r));await h.source('2026-11-01 01:30','America/New_York');const pending=h.click('check');await new Promise(setImmediate);await h.fill('local-time','2026-11-02 01:30');release(fixture('new-york-fold').nativeExpected);await pending;assert.equal(h.get('choices').children.length,0);assert.match(h.get('status').textContent,/忽略旧结果/);assert.equal(h.get('local-time').value,'2026-11-02 01:30');checks++;
 h=await harness(()=>({contractVersion:'1.0.0-rc.1',ok:true,error:null,data:{text:'{}'}}));await h.source('2026-01-01 09:00','UTC');await h.click('check');assert.match(h.get('status').textContent,/结果无效/);assert.equal(h.get('result-content').hidden,true);checks++;
 h=await harness(()=>({contractVersion:'1.0.0-rc.1',ok:false,data:null,error:{code:'INVALID_INPUT',message:'<img src=x onerror=alert(1)>'}}));await h.source('2026-01-01 09:00','UTC');await h.click('check');assert.equal(h.get('status').textContent,'<img src=x onerror=alert(1)>');assert.equal(h.get('status').children.length,0);checks++;
 h=await harness(()=>{throw Error('Disconnected')});await h.source('2026-01-01 09:00','UTC');await h.click('check');assert.equal(h.get('local-time').value,'2026-01-01 09:00');assert.equal(h.get('check').disabled,false);checks++;
 console.log(JSON.stringify({passed:true,checks,scope:'Isolated provider View behavior; real Host acceptance is separate'}));
}
main().catch(e=>{console.error(e);process.exitCode=1});
