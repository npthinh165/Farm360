(() => {
"use strict";
const root = document.body, sidebar = document.getElementById("app-sidebar"), menuToggle = document.getElementById("menu-toggle"), collapseToggle = document.getElementById("sidebar-toggle");
const mobile = matchMedia("(max-width: 767px)"), backdrop = document.querySelector(".sidebar-backdrop");
let previousFocus, dirty = false;
const controls = () => sidebar ? [...sidebar.querySelectorAll("a[href],button,select,summary")].filter(el => el.getClientRects().length) : [];
function collapse(value, persist = true) {
  root.classList.toggle("sidebar-collapsed", value && !mobile.matches);
  if(collapseToggle){collapseToggle.setAttribute("aria-expanded", String(!value));collapseToggle.setAttribute("aria-label", value ? "Mở rộng menu" : "Thu gọn menu");collapseToggle.title = value ? "Mở rộng menu" : "Thu gọn menu";}
  if(persist && root.dataset.sidebarKey)try{localStorage.setItem(root.dataset.sidebarKey, value ? "collapsed" : "expanded");}catch{}
}
function closeMenu(restore = true){if(!sidebar)return;sidebar.classList.remove("is-open");root.classList.remove("menu-open");sidebar.inert=mobile.matches;if(backdrop)backdrop.hidden=true;menuToggle?.setAttribute("aria-expanded","false");if(restore)previousFocus?.focus();}
function openMenu(){if(!sidebar)return;previousFocus=document.activeElement;sidebar.inert=false;sidebar.classList.add("is-open");root.classList.add("menu-open");if(backdrop)backdrop.hidden=false;menuToggle?.setAttribute("aria-expanded","true");controls()[0]?.focus();}
function syncShell(){let choice;try{choice=localStorage.getItem(root.dataset.sidebarKey);}catch{}collapse(choice ? choice==="collapsed" : innerWidth<1100,false);closeMenu(false);}
if(sidebar){syncShell();mobile.addEventListener("change",syncShell);menuToggle?.addEventListener("click",()=>sidebar.classList.contains("is-open")?closeMenu():openMenu());collapseToggle?.addEventListener("click",()=>collapse(!root.classList.contains("sidebar-collapsed")));document.querySelectorAll("[data-open-menu]").forEach(el=>el.addEventListener("click",openMenu));document.querySelectorAll("[data-close-menu]").forEach(el=>el.addEventListener("click",()=>closeMenu()));sidebar.querySelectorAll("summary").forEach(el=>el.addEventListener("click",()=>{if(root.classList.contains("sidebar-collapsed"))collapse(false);}));document.addEventListener("keydown",e=>{if(!mobile.matches||!sidebar.classList.contains("is-open"))return;if(e.key==="Escape"){e.preventDefault();closeMenu();}if(e.key==="Tab"){const items=controls(),first=items[0],last=items[items.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}});}
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
function confirmation(text){const dialog=document.getElementById("confirm-dialog");if(!dialog)return Promise.resolve(confirm(text));dialog.querySelector("#confirm-text").textContent=text;dialog.returnValue="cancel";return new Promise(resolve=>{dialog.addEventListener("close",()=>resolve(dialog.returnValue==="confirm"),{once:true});dialog.showModal();});}
function annotate(scope){
 scope.querySelectorAll(".form-field").forEach(group=>{const field=group.querySelector("input:not([type=hidden]),select,textarea");if(!field)return;const ids=[field.getAttribute("aria-describedby")||""];for(const cls of [".field-help",".field-errors"]){const msg=group.querySelector(cls);if(msg?.id)ids.push(msg.id);}field.setAttribute("aria-describedby",ids.filter(Boolean).join(" "));if(group.classList.contains("has-error"))field.setAttribute("aria-invalid","true");});
 const error=scope.querySelector(".form-errors");if(error){const details=error.closest("details");if(details)details.open=true;error.focus();} 
}
function resetForm(form){delete form.dataset.submitting;form.removeAttribute("aria-busy");form.querySelectorAll("[data-original-label]").forEach(b=>{b.disabled=false;b.innerHTML=b.dataset.originalLabel;});}
function wireForms(scope){
 scope.querySelectorAll("form[data-submit-form]").forEach(form=>{
 if(form.dataset.wired)return;form.dataset.wired="true";form.addEventListener("invalid",e=>{const details=e.target.closest("details");if(details)details.open=true;},true);
 if(form.hasAttribute("data-dirty-form")){form.addEventListener("input",()=>{dirty=true;});form.addEventListener("change",()=>{dirty=true;});}
 form.addEventListener("submit",async e=>{
  if(form.dataset.submitting==="true"){e.preventDefault();return;}
  const button=e.submitter, note=form.querySelector('[name="note"]');
  if(note&&button&&["reject","needs_info","correct"].includes(button.value)&&!note.value.trim()){e.preventDefault();note.setCustomValidity("Hãy nhập lý do hoặc nội dung cần bổ sung.");note.reportValidity();note.addEventListener("input",()=>note.setCustomValidity(""),{once:true});return;}
  if(!form.reportValidity()){e.preventDefault();return;}
  const isWorkflow=form.hasAttribute("data-workflow-form");
  if(button?.dataset.confirm){e.preventDefault();if(!await confirmation(button.dataset.confirm))return;form.dataset.confirmed="true";button.removeAttribute("data-confirm");form.requestSubmit(button);return;}
  if(isWorkflow)e.preventDefault();
  form.dataset.submitting="true";form.setAttribute("aria-busy","true");
  const payload=new FormData(form);if(button?.name)payload.set(button.name,button.value);
  if(isWorkflow)form.querySelectorAll('button[type="submit"]').forEach(b=>{b.dataset.originalLabel=b.innerHTML;b.disabled=true;if(b===button)b.textContent=b.dataset.pendingLabel||"Đang xử lý…";});
  const status=form.querySelector(".form-progress");if(status)status.textContent="Đang xử lý, vui lòng chờ…";
  if(!isWorkflow){dirty=false;return;}
  try{
   // A button named "action" shadows the HTMLFormElement.action property.
   // Read attributes, never named DOM properties, and keep modal/query context.
   const actionAttr=button?.getAttribute("formaction")||form.getAttribute("action");
   const endpoint=actionAttr?new URL(actionAttr,document.baseURI):new URL(location.href);
   const response=await fetch(endpoint.href,{method:"POST",body:payload,credentials:"same-origin",headers:{"X-Requested-With":"XMLHttpRequest"}});
   const finalURL=new URL(response.url||endpoint.href,endpoint.href);
   if(response.redirected&&["/accounts/login/","/accounts/password/"].includes(finalURL.pathname)){
    resetForm(form);if(status)status.textContent="Phiên đăng nhập đã hết hạn hoặc cần đổi mật khẩu. Dữ liệu vẫn được giữ. Hãy đăng nhập lại trong tab khác, rồi mở lại biểu mẫu trước khi gửi.";return;
   }
   if(response.status===403||response.status===404){
    resetForm(form);let message=response.status===404?"Không tìm thấy đường dẫn hoặc bản ghi trong phạm vi được phép.":"Máy chủ từ chối thao tác. Kiểm tra quyền và trang trại hiện hành.";
    try{if((response.headers.get("Content-Type")||"").includes("application/json")){const error=await response.json();if(typeof error.message==="string"&&error.message)message=error.message;}}catch{}
    if(status)status.textContent=(response.redirected?"Yêu cầu đã chuyển hướng nhưng không mở được trang kết quả. Hãy kiểm tra lịch sử trước khi thử lại. ":"")+message+" Dữ liệu đang nhập vẫn được giữ.";return;
   }
   if(response.redirected&&response.ok){dirty=false;if(window.parent!==window && new URL(location.href).searchParams.get("modal")==="1"){window.parent.postMessage({type:"farm360-quick-saved",url:response.url},location.origin);return;}location.assign(response.url);return;}
   if(response.status>=500)throw new Error("server");
   const html=await response.text(), doc=new DOMParser().parseFromString(html,"text/html"), main=doc.querySelector("#main-content");
   if(!main)throw new Error("response");
   document.querySelector("#main-content").innerHTML=main.innerHTML;
   initialize(document.querySelector("#main-content"));
   const first=document.querySelector(".form-errors,[aria-invalid=true],.messages");first?.scrollIntoView({block:"center"});first?.focus();
  }catch{
   resetForm(form);if(status)status.textContent="Chưa xác nhận gửi thành công. Dữ liệu vẫn ở đây; kiểm tra kết nối rồi bấm gửi lại. Mã phiếu được giữ để tránh tạo trùng.";
  }
 });
 });
}
function filters(scope){
 scope.querySelectorAll('.filter-bar').forEach(bar=>{
  const primary=bar.querySelector('[data-primary-filter]'),panel=bar.querySelector('.advanced-filters'),main=bar.querySelector('.filter-main');
  if(primary&&panel&&main){const place=()=>{if(mobile.matches)panel.prepend(primary);else main.insertBefore(primary,main.querySelector('[data-toggle-filters]'));};place();mobile.addEventListener('change',place);}
  const all=new Map();bar.querySelectorAll('select').forEach(s=>all.set(s.name,[...s.options].map(o=>o.cloneNode(true))));
  const update=()=>{const species=bar.querySelector('[name=species]')?.value,area=bar.querySelector('[name=area]')?.value;for(const name of ['breed','batch']){const s=bar.querySelector('[name='+name+']');if(!s)continue;const value=s.value;s.replaceChildren(...all.get(name).filter(o=>!o.value||((!species||!o.dataset.species||o.dataset.species===species)&&(!area||name!=='batch'||o.dataset.area===area))).map(o=>o.cloneNode(true)));if([...s.options].some(o=>o.value===value))s.value=value;else s.value='';}};
  bar.querySelector('[name=species]')?.addEventListener('change',update);bar.querySelector('[name=area]')?.addEventListener('change',update);update();
 });
 scope.querySelectorAll("[data-toggle-filters]").forEach(button=>button.addEventListener("click",()=>{const panel=document.getElementById(button.getAttribute("aria-controls"));panel.hidden=!panel.hidden;button.setAttribute("aria-expanded",String(!panel.hidden));if(!panel.hidden)panel.querySelector("select,input")?.focus();}));
}
function loginControls(scope){
 scope.querySelectorAll("[data-toggle-password]").forEach(button=>button.addEventListener("click",()=>{const field=document.getElementById(button.dataset.togglePassword);const show=field.type==="password";field.type=show?"text":"password";button.textContent=show?"Ẩn":"Hiện";button.setAttribute("aria-label",show?"Ẩn mật khẩu":"Hiện mật khẩu");button.setAttribute("aria-pressed",String(show));}));
 const identifier=scope.querySelector("#id_username"), label=scope.querySelector("#identifier-label"), help=scope.querySelector("#identifier-help");
 const methods={account:["Email / Tên tài khoản","Dùng tên tài khoản được cấp hoặc email đã liên kết.","text"],phone:["Số điện thoại","Số đã được liên kết và đối chiếu với tài khoản.","tel"],employee:["Mã nhân viên","Dùng tên tài khoản duy nhất được cấp làm mã nhân viên.","text"]};
 function update(){const method=scope.querySelector('[name="login_method"]:checked')?.value||"account",spec=methods[method];if(!identifier||!label||!help)return;label.textContent=spec[0];help.textContent=spec[1];identifier.inputMode=spec[2];identifier.autocomplete="username";identifier.setAttribute("aria-describedby","identifier-help");}
 scope.querySelectorAll('[name="login_method"]').forEach(r=>r.addEventListener("change",update));update();
}
const fmt=n=>new Intl.NumberFormat("vi-VN",{maximumFractionDigits:3}).format(n);
function decimalProduct(quantity,price){
 const parse=(text)=>{if(!/^\d+(\.\d+)?$/.test(text))return null;const [whole,fraction=""]=text.split(".");return {n:BigInt(whole+fraction),scale:fraction.length};};
 const q=parse(quantity),p=parse(price);if(!q||!p)return null;const n=q.n*p.n,scale=q.scale+p.scale;
 let cents;if(scale<=2)cents=n*10n**BigInt(2-scale);else{const divider=10n**BigInt(scale-2);cents=(n+divider/2n)/divider;}
 return (cents/100n).toString()+"."+(cents%100n).toString().padStart(2,"0");
}
function workflow(scope){
 const form=scope.querySelector("[data-workflow-form]");if(!form)return;
 const meta=JSON.parse(scope.querySelector("#form-metadata")?.textContent||"{}"),kind=form.dataset.kind;
 const get=name=>form.querySelector('[name="'+name+'"]'), batch=get("batch"), item=get("item"), quantity=get("quantity"), preview=scope.querySelector("[data-preview-balance]"),current=scope.querySelector("[data-current-balance]");
 const allOptions=new Map();for(const name of ["breed","batch","animal","target_batch"]){const select=get(name);if(select)allOptions.set(name,[...select.options].map(o=>o.cloneNode(true)));}
 function constrain(name,allowed){const select=get(name);if(!select)return;const old=select.value;select.replaceChildren(...(allOptions.get(name)||[]).filter(o=>!o.value||allowed.has(Number(o.value))).map(o=>o.cloneNode(true)));if([...select.options].some(o=>o.value===old))select.value=old;else select.value="";}
 function depend(){
  const b=(meta.batches||[]).find(b=>String(b.id)===batch?.value),species=get("species")?.value,area=get("area")?.value;
  if(batch){let summary=form.querySelector('[data-selection-summary]');if(!summary){summary=document.createElement('p');summary.className='field-help';summary.dataset.selectionSummary='true';batch.after(summary);}summary.textContent=b?b.area_label+' · '+b.species_label+' · Có thể đổi đàn trong danh sách trên.':'Chọn đàn trong phạm vi được giao.';}
  if(get("species"))constrain("breed",new Set((meta.breeds||[]).filter(x=>species&&String(x.species)===species).map(x=>x.id)));
  if(b&&get('area'))get('area').value=String(b.area);
  if(!b&&area&&!['income','expense'].includes(kind))constrain("batch",new Set((meta.batches||[]).filter(x=>String(x.area)===area).map(x=>x.id)));
  if(get('target_area')&&b){const dest=get('target_area');for(const opt of dest.options)opt.disabled=opt.value===String(b.area);if(dest.value===String(b.area))dest.value='';}
  const eligibleAnimals=(meta.animals||[]).filter(x=>b&&x.batch===b.id&&x.status==="active");constrain("animal",new Set(eligibleAnimals.map(x=>x.id)));if(get("animal")){get("animal").closest(".form-field").hidden=!eligibleAnimals.length;}
  if(b)constrain("target_batch",new Set((meta.batches||[]).filter(x=>x.id!==b.id&&x.species===b.species&&x.breed===b.breed&&(!get('target_area')?.value||String(x.area)===get('target_area').value)&&(!get("animal")?.value||x.mode!=="herd")).map(x=>x.id)));
  if(form.dataset.customTarget==='care'){
   const uses=['feeding','medicine'].includes(get('kind')?.value), linked=Boolean(get('stock_issue')?.value);
   if(item){item.required=uses&&!linked;item.closest('.form-field').hidden=!uses;}const panel=form.querySelector('[data-balance-panel]');if(panel)panel.hidden=!uses||linked;
   if(quantity){quantity.required=uses;quantity.closest('.form-field').hidden=!uses;const stock=(meta.items||[]).find(x=>String(x.id)===item?.value);if(stock&&!linked)quantity.max=stock.quantity;else quantity.removeAttribute('max');}
  }
  if(get('whole_batch')&&quantity){quantity.readOnly=get('whole_batch').checked;if(get('whole_batch').checked&&b)quantity.value=b.quantity;}
  if(get("animal")?.value&&quantity){quantity.value="1";quantity.readOnly=true;}else if(quantity&&!get('whole_batch')?.checked)quantity.readOnly=false;
 }
 function balance(){
  if(!current)return;
  const object=(kind.startsWith("stock_")||form.dataset.customTarget==='care')?(meta.items||[]).find(i=>String(i.id)===item?.value):(meta.batches||[]).find(b=>String(b.id)===batch?.value);
  const amount=Number(quantity?.value),value=object?Number(object.quantity):null;
  current.textContent=object?fmt(value):"—";scope.querySelectorAll("[data-balance-unit]").forEach(el=>el.textContent=object?.unit||"con");
  let error="";if(quantity){quantity.setCustomValidity("");if(object&&quantity.value!==""&&((kind==="loss"&&(!Number.isInteger(amount)||amount<1))||(["loss","stock_out","animal_out","transfer"].includes(kind)&&amount>value)))error="Số lượng không hợp lệ hoặc vượt số hiện tại.";quantity.setCustomValidity(error);}
  const after=value===null||quantity?.value===""?null:kind==="stock_count"?amount:kind==="stock_in"?value+amount:value-amount;
  preview.textContent=error||after===null?"—":fmt(after);const warning=scope.querySelector("[data-preview-error]");if(warning)warning.textContent=error;
 }
 let historyRequest=0;
 async function history(){
  const container=scope.querySelector("[data-history-content]");if(!container)return;
  const seq=++historyRequest, status=scope.querySelector("[data-history-error]");container.replaceChildren();if(!batch?.value){container.textContent="Chọn đàn để xem lịch sử hao hụt.";return;}
  status.textContent="Đang tải lịch sử…";
  try{const response=await fetch("/ui/loss-history/?batch="+encodeURIComponent(batch.value),{credentials:"same-origin"});if(!response.ok||response.redirected)throw new Error();const data=await response.json();if(seq!==historyRequest)return;status.textContent="";
   if(!data.history.length){container.textContent="Chưa có phiếu hao hụt trong lứa được chọn.";return;}
   data.history.forEach(entry=>{const row=document.createElement("div");row.className="history-item";const body=document.createElement("div"),link=document.createElement("a"),small=document.createElement("small"),badge=document.createElement("span");link.href=entry.url;link.textContent=entry.date+" · "+entry.quantity+" con";small.textContent=entry.description;badge.className="badge badge-"+entry.status;badge.textContent=entry.status_label;body.append(link,small);row.append(body,badge);container.append(row);});
  }catch{if(seq===historyRequest)status.textContent="Chưa tải được lịch sử. Chọn lại đàn hoặc tải lại để thử lại.";}
 }
 function amount(){const q=get('quantity')?.value||'',p=get('unit_price')?.value||'';if(!(Number(q)>0&&Number(p)>0))return;const result=decimalProduct(q,p);if(result&&get("amount")){get("amount").value=result;const msg=scope.querySelector("[data-amount-message]");const parts=result.split('.'),formatted=parts[0].replace(/\B(?=(\d{3})+(?!\d))/g,'.')+(parts[1]!=='00'?','+parts[1]:'');if(msg)msg.textContent="Tổng tiền: "+formatted+" ₫. Hệ thống sẽ kiểm tra lại.";}}
 scope.querySelector("[data-calculate-amount]")?.addEventListener("click",amount);
 if(["income","expense"].includes(kind))for(const name of ["quantity","unit_price"])get(name)?.addEventListener("input",amount);
 if(kind==='animal_out'){
  const sale=()=>{depend();const fixed=form.querySelector('[name="sale_method"]:checked')?.value==='fixed';const unit=get('unit')?.value.trim()||'con';const bill=get('billing_quantity');const price=get('unit_price');const total=get('amount');
   for(const name of ['unit','billing_quantity','unit_price','amount']){const el=get(name);if(!el)continue;const visible=name==='amount'?fixed:!fixed;el.closest('.form-field').hidden=!visible;el.disabled=!visible;el.required=visible&&name!=='unit'&&(name!=='billing_quantity'||unit!=='con');}
   const result=fixed?total?.value:decimalProduct(bill?.value||(unit==='con'?get('quantity')?.value||'':''),price?.value||'');let hint=form.querySelector('[data-sale-preview]');if(!hint){hint=document.createElement('p');hint.dataset.salePreview='1';hint.className='field-help';price?.closest('.form-field')?.after(hint);}hint.textContent=result&&Number(result)>0?'Tổng tiền bán: '+fmt(Number(result))+' đ':'';};
  for(const name of ['quantity','unit','billing_quantity','unit_price','whole_batch','batch','amount']){get(name)?.addEventListener('input',sale);get(name)?.addEventListener('change',sale);}form.querySelectorAll('[name="sale_method"]').forEach(el=>el.addEventListener('change',sale));sale();}

 for(const name of ["batch","item","animal","area","species","quantity","kind","stock_issue","whole_batch","target_area"]){get(name)?.addEventListener(name==="quantity"?"input":"change",()=>{depend();balance();if(name==="batch")history();});}
 scope.querySelectorAll("[data-quick-date]").forEach(button=>button.addEventListener("click",async()=>{try{const r=await fetch("/ui/local-dates/",{credentials:"same-origin"});if(!r.ok||r.redirected)throw new Error();const dates=await r.json();scope.querySelectorAll("[data-quick-date]").forEach(b=>b.dataset.date=dates[b.dataset.quickDate]);get("date").value=dates[button.dataset.quickDate];get("date").dispatchEvent(new Event("change",{bubbles:true}));dirty=true;}catch{const p=form.querySelector(".form-progress");p.textContent="Chưa lấy được ngày hiện tại. Hãy chọn ngày bằng lịch.";}}));
 function selectedDate(){scope.querySelectorAll("[data-quick-date]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.date===get("date")?.value)));const display=scope.querySelector('[data-date-display]');if(display){const value=get('date')?.value;display.textContent=value?'Ngày đã chọn: '+value.split('-').reverse().join('/'):'Chọn ngày phát sinh thực tế.';}}
 get("date")?.addEventListener("change",selectedDate);
 let customRequest=0;
 async function customFields(changed){
  if(!form.dataset.customTarget)return;const value=get(changed)?.value;if(!value)return;const seq=++customRequest,url=new URL(location.href);url.searchParams.set(changed,value);if(form.dataset.customTarget==='stock_care'){url.searchParams.set('care','1');url.searchParams.set('care_kind',get('care_kind')?.value||'feeding');}
  try{const response=await fetch(url,{credentials:'same-origin'});if(!response.ok||response.redirected)throw new Error();const doc=new DOMParser().parseFromString(await response.text(),'text/html');if(seq!==customRequest)return;
   const values=new Map([...form.querySelectorAll('[name^=custom_]')].map(el=>[el.name,el.value]));form.querySelectorAll('[data-field^=custom_]').forEach(el=>el.remove());const group=form.querySelector('.form-fields');doc.querySelectorAll('[data-field^=custom_]').forEach(el=>{const field=el.querySelector('input,select,textarea');if(field&&values.has(field.name))field.value=values.get(field.name);group.append(el);});annotate(form);
  }catch{const status=form.querySelector('.form-progress');if(status)status.textContent='Chưa tải được biểu mẫu theo đối tượng. Chọn lại đối tượng hoặc tải lại trang để thử lại.';}
 }
 for(const name of ['batch','species'])get(name)?.addEventListener('change',()=>customFields(name));
 if(kind==='stock_out')get('care_kind')?.addEventListener('change',()=>{const care=get('care_kind').value;if(care){form.dataset.customTarget='stock_care';customFields('batch');}else{form.querySelectorAll('[data-field^=custom_]').forEach(el=>el.remove());form.dataset.customTarget='';}});
 const reason=()=>{const selected=form.querySelector('[name="loss_reason"]:checked')?.value;const description=get("description");if(kind==="loss"&&description){description.required=false;}};
 form.querySelectorAll('[name="loss_reason"]').forEach(r=>r.addEventListener("change",reason));
 const historyCard=scope.querySelector("[data-loss-history]");if(historyCard){const originalParent=historyCard.parentElement;const placeHistory=()=>{if(mobile.matches){form.insertBefore(historyCard,form.querySelector(".form-actions"));historyCard.open=false;}else{originalParent.append(historyCard);historyCard.open=true;}};placeHistory();mobile.addEventListener("change",placeHistory);}
 depend();balance();selectedDate();reason();
}
function initialize(scope){annotate(scope);wireForms(scope);filters(scope);loginControls(scope);workflow(scope);}
initialize(document);
window.addEventListener("pageshow",()=>{document.querySelectorAll("form[data-submit-form]").forEach(form=>{resetForm(form);form.querySelectorAll("[data-submit-proxy]").forEach(el=>el.remove());});});
})();
