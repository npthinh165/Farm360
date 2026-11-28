(() => {
  'use strict';
  const root = document.getElementById('farm-layout'); if (!root) return;
  const cards = JSON.parse(document.getElementById('layout-cards').textContent);
  const editable = root.dataset.editable === 'true', canvas = document.getElementById('layout-canvas');
  const pins = document.getElementById('layout-pins'), status = document.getElementById('layout-status');
  const selected = document.getElementById('layout-selected'), list = document.getElementById('layout-area-list');
  const bg = document.getElementById('layout-bg'), placeholder = document.getElementById('layout-placeholder');
  const token = root.querySelector('[name=csrfmiddlewaretoken]')?.value;
  const labels = {male:'Trống',female:'Mái',mixed:'Cả trống và mái',empty:'Chuồng trống',unknown:'Chưa rõ giới tính',other:'Vật nuôi khác'};
  let chosen = null, busy = false;
  const el = (tag, cls, text) => {const n=document.createElement(tag); if(cls)n.className=cls; if(text!==undefined)n.textContent=text; return n;};
  const button = (text, cls='button button-secondary') => {const n=el('button',cls,text);n.type='button';return n;};
  const clamp = x => Math.min(1, Math.max(0,x));
  const tone = c => ['empty','other'].includes(c.status) ? c.status : (c.pin?.sex && c.pin.sex!=='auto' ? c.pin.sex : c.status);
  function setStatus(text,error=false){status.textContent=text;status.classList.toggle('layout-error',error);}
  async function request(body, json=true){
    const headers={'X-CSRFToken':token,'X-Farm-Context':root.dataset.farmId,'Accept':'application/json'};
    if(json)headers['Content-Type']='application/json';
    const res=await fetch(root.dataset.updateUrl,{method:'POST',headers,body:json?JSON.stringify(body):body,credentials:'same-origin'});
    let result;try{result=await res.json();}catch{throw new Error('Không lưu được. Kiểm tra phiên đăng nhập và kết nối.');}
    if(!res.ok||!result.ok)throw new Error(result.error||'Không lưu được thay đổi.');return result;
  }
  async function save(c, next){
    if(busy)return false;busy=true;setStatus('Đang lưu…');
    try{await request({action:'save',area:c.id,...next});c.pin=next;setStatus('Đã lưu thay đổi');return true;}
    catch(e){setStatus(e.message,true);return false;}finally{busy=false;render();}
  }
  async function remove(c){if(busy||!confirm('Bỏ ghim '+c.code+' khỏi sơ đồ? Dữ liệu khu nuôi không bị xóa.'))return;
    busy=true;setStatus('Đang lưu…');try{await request({action:'delete',area:c.id});delete c.pin;setStatus('Đã bỏ ghim');}catch(e){setStatus(e.message,true);}finally{busy=false;render();}}
  function rotate(c){if(c.pin)save(c,{...c.pin,rotation:(c.pin.rotation+90)%360});}
  function select(c){chosen=c.id;renderInspector();pins.querySelectorAll('.layout-pin').forEach(n=>n.classList.toggle('is-selected',Number(n.dataset.id)===chosen));}
  function renderInspector(){selected.replaceChildren();const c=cards.find(x=>x.id===chosen);if(!c){selected.append(el('p','muted','Chọn một ghim trên sơ đồ để xem thông tin chi tiết.'));return;}
    selected.append(el('p','eyebrow',c.code+' · '+c.kind),el('h2','',c.name),el('div','livestock-count',c.quantity+' con'));
    const d=el('dl','livestock-meta');for(const [key,value] of [['Loài',c.species||'—'],['Giống',c.breeds||'—'],['Đàn / lứa',String(c.batch_count)],['Trạng thái',!c.active?'Ngừng sử dụng':labels[tone(c)]]]){const pair=el('div');pair.append(el('dt','',key),el('dd','',value));d.append(pair);}selected.append(d);
    const link=el('a','button','Mở chi tiết khu nuôi →');link.href=c.url+'?return_to=/livestock/layout/';selected.append(link);
    if(editable&&c.pin){const controls=el('div','layout-inspector-actions');const r=button('↻ Xoay 90°'),del=button('Bỏ ghim');r.onclick=()=>rotate(c);del.onclick=()=>remove(c);controls.append(r,del);selected.append(controls);
      if(!['empty','other'].includes(c.status)){const label=el('label','muted','Màu theo giới tính (phân loại ghim)');const sel=el('select');sel.setAttribute('aria-label','Màu theo giới tính');for(const [v,t] of [['auto','Tự động theo dữ liệu đàn'],['male','Trống'],['female','Mái'],['mixed','Cả trống và mái']]){const o=el('option','',t);o.value=v;sel.append(o);}sel.value=c.pin.sex;sel.onchange=()=>save(c,{...c.pin,sex:sel.value});label.append(sel);selected.append(label);}
    }
  }
  function render(){pins.replaceChildren();list.replaceChildren();let n=0;
    for(const c of cards){if(!c.pin)continue;n++;const p=el('div','layout-pin');p.dataset.id=c.id;p.style.left=(c.pin.x*100)+'%';p.style.top=(c.pin.y*100)+'%';if(c.id===chosen)p.classList.add('is-selected');
      const body=button(c.code+' · '+c.quantity,'layout-pin-body '+tone(c));body.setAttribute('aria-label',c.name+', '+c.quantity+' con, '+labels[tone(c)]);body.title=c.name+' · '+labels[tone(c)];body.style.transform=`rotate(${c.pin.rotation}deg)`;p.append(body);body.onclick=()=>select(c);
      if(editable){const tools=el('div','layout-pin-tools');const rot=button('↻','layout-pin-tool'),del=button('×','layout-pin-tool');rot.title='Xoay 90°';del.title='Bỏ ghim';rot.setAttribute('aria-label','Xoay '+c.code);del.setAttribute('aria-label','Bỏ ghim '+c.code);rot.onclick=()=>rotate(c);del.onclick=()=>remove(c);tools.append(rot,del);p.append(tools);
        let start=null, moved=false;
        body.addEventListener('pointerdown',e=>{if(busy||e.button!==0)return;start={px:e.clientX,py:e.clientY,x:c.pin.x,y:c.pin.y,id:e.pointerId};moved=false;body.setPointerCapture(e.pointerId);});
        body.addEventListener('pointermove',e=>{if(!start||e.pointerId!==start.id)return;const rect=canvas.getBoundingClientRect();if(Math.hypot(e.clientX-start.px,e.clientY-start.py)>4)moved=true;if(!moved)return;p.classList.add('dragging');p.style.left=clamp(start.x+(e.clientX-start.px)/rect.width)*100+'%';p.style.top=clamp(start.y+(e.clientY-start.py)/rect.height)*100+'%';});
        body.addEventListener('pointerup',e=>{if(!start||e.pointerId!==start.id)return;const rect=canvas.getBoundingClientRect(), old=start;start=null;p.classList.remove('dragging');if(moved){chosen=c.id;save(c,{...c.pin,x:clamp(old.x+(e.clientX-old.px)/rect.width),y:clamp(old.y+(e.clientY-old.py)/rect.height)});}else select(c);});
        body.addEventListener('pointercancel',()=>{start=null;render();});
        body.addEventListener('keydown',e=>{const dir={ArrowLeft:[-.01,0],ArrowRight:[.01,0],ArrowUp:[0,-.01],ArrowDown:[0,.01]}[e.key];if(dir){e.preventDefault();chosen=c.id;save(c,{...c.pin,x:clamp(c.pin.x+dir[0]),y:clamp(c.pin.y+dir[1])}).then(()=>pins.querySelector(`[data-id="${c.id}"] .layout-pin-body`)?.focus());}});
      }
      pins.append(p);const row=button('','layout-area-row');row.append(el('i','pin-dot '+tone(c)),el('span','',c.code+' · '+c.name),el('strong','',c.quantity));row.onclick=()=>select(c);list.append(row);
    }if(!n)list.append(el('p','muted','Chưa có ghim trên sơ đồ.'));document.getElementById('layout-count').textContent=n+'/'+cards.length+' khu đã ghim';renderInspector();
  }
  if(editable){const dialog=document.getElementById('layout-add-dialog'),areaSelect=document.getElementById('layout-area-select'),addSubmit=document.getElementById('layout-add-submit');
    document.getElementById('layout-add').onclick=()=>{areaSelect.replaceChildren();for(const c of cards.filter(c=>!c.pin&&c.active)){const o=el('option','',c.code+' · '+c.name);o.value=c.id;areaSelect.append(o);}addSubmit.disabled=!areaSelect.options.length;if(!areaSelect.options.length){const o=el('option','','Không còn khu nuôi khả dụng');areaSelect.append(o);}dialog.showModal();};
    document.getElementById('layout-add-cancel').onclick=()=>dialog.close();document.getElementById('layout-add-form').onsubmit=e=>{e.preventDefault();const c=cards.find(x=>x.id===Number(areaSelect.value));if(!c||c.pin||busy)return;dialog.close();chosen=c.id;const n=cards.filter(x=>x.pin).length;save(c,{x:.25+(n%4)*.16,y:.25+(Math.floor(n/4)%4)*.16,rotation:0,sex:'auto'});};
    const file=document.getElementById('layout-image'),removeBg=document.getElementById('layout-remove');
    async function changeBackground(action,f){if(busy)return;busy=true;setStatus('Đang lưu ảnh…');const form=new FormData();form.append('action',action);if(f)form.append('image',f);
      try{const result=await request(form,false);canvas.style.aspectRatio=result.width+'/'+result.height;bg.hidden=!result.has_background;placeholder.hidden=result.has_background;removeBg.disabled=!result.has_background;if(result.has_background)bg.src=root.dataset.imageUrl+'?v='+Date.now();else bg.removeAttribute('src');setStatus('Đã lưu sơ đồ');}catch(e){setStatus(e.message,true);}finally{busy=false;file.value='';}}
    document.getElementById('layout-upload').onclick=()=>file.click();file.onchange=()=>{if(file.files[0])changeBackground('background',file.files[0]);};removeBg.onclick=()=>{if(confirm('Bỏ ảnh nền? Vị trí các ghim vẫn được giữ.'))changeBackground('remove_background');};
  }
  render();
})();
