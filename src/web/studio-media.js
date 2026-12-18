// All previews of a composed page use the very same renderer as USB, including crop and sensors.
const icons = {
  explore:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  gallery:'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM3 17l6-6 4 4 3-3 5 5M16 7h.01',
  works:'M3 7h7l2-3h8a1 1 0 0 1 1 1v14H3zM3 10h18',
  devices:'M3 4h18v13H3zM8 21h8m-4-4v4',
  gear:'M4 6h8m4 0h4M4 12h2m4 0h10M4 18h10m4 0h2M12 4h4v4h-4zM6 10h4v4H6zM14 16h4v4h-4z',
  heart:'M20.5 5.5a5.3 5.3 0 0 0-7.5 0L12 6.6l-1.1-1.1a5.3 5.3 0 0 0-7.5 7.6L12 21l8.5-7.9a5.4 5.4 0 0 0 0-7.6z',
  play:'M7 4v16l13-8Z',pause:'M8 5v14m8-14v14', check:'M5 12l5 5 9-10',
  edit:'M15 5l4 4m-2-6 4 4L8 20l-5 1 1-5z', plus:'M12 5v14M5 12h14',
  fullscreen:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6', close:'M6 6l12 12M6 18 18 6',
  back:'M9 5l-7 7 7 7M2 12h20',redo:'M5 9a8 8 0 1 1 0 7M4 4v6h6',
  upload:'M12 16V3M7 8l5-5 5 5M4 15v6h16v-6',
  next:'M9 5l7 7-7 7',prev:'M15 5l-7 7 7 7',sun:'M12 3V1M3 12H1M23 12h-2M12 23v-2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z',
  moon:'M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z',
  square:'M4 4h16v16H4Z',tall:'M2 7h20v10H2Z', arrow:'M4 12h16m-6-6 6 6-6 6',
  rotate:'M3 9V3m0 6h6M3 9a9 9 0 1 1 1 8',
};
export const icon = name => `<svg class="s-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
export const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const slots = {square:'冷头屏', tall:'机箱屏'};
export const kind = path => /\.(mp4|webm|mov|m4v|mkv)$/i.test(path)?'视频':/\.gif$/i.test(path)?'动图':'图片';
export const basename = path => String(path||'').split(/[\\/]/).pop().replace(/-\d{8}-[a-f0-9]{8}(?=\.)/i,'');
export const mediaURL = path => '/' + path.split('/').map(encodeURIComponent).join('/');
export const poster = path => `/api/poster?path=${encodeURIComponent(path)}`;
export const reduceMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
export function dialog(css, label, html) {
  const d = document.createElement('dialog'); d.className=`s-dialog ${css}`; d.setAttribute('aria-label',label);
  d.innerHTML = html; document.body.append(d);
  d.querySelector('[data-close]')?.addEventListener('click',()=>d.close());
  d.onclose=()=>{d.querySelectorAll('video').forEach(v=>v.pause());d.remove();};
  d.showModal(); return d;
}
export const ib = (act,name,label) => `<button class="s-iconbtn" data-act="${esc(act)}" aria-label="${esc(label)}" title="${esc(label)}">${icon(name)}</button>`;
export const closeBtn = `<button class="s-iconbtn" data-close aria-label="关闭" title="关闭 (Esc)">${icon('close')}</button>`;

// One in-flight request and one coalesced update per visible preview, never an unbounded queue.
export function player(img,getPage,{loop=false,rotate=()=>0,delay=85}={}) {
  let running=false,again=false,timer=0,disposed=false,url='',live=loop;
  const controller=new AbortController();
  async function draw(){
    clearTimeout(timer);
    if (disposed || !img.isConnected) return;
    if (running){again=true;return;}
    const modal=Array.from(document.querySelectorAll('dialog[open]')).at(-1);
    if (document.hidden || (modal && !modal.contains(img))) {timer=setTimeout(draw,500);return;}
    running=true;
    try {
      const response=await fetch('/api/preview',{method:'POST',headers:{'X-ScreenDash':'1','Content-Type':'application/json'},
        signal:controller.signal,body:JSON.stringify({page:getPage(),motion:true,rotate:rotate()})});
      if (!response.ok) throw new Error('预览不可用');
      const blob=await response.blob();
      if (disposed || !img.isConnected) return;
      const old=url;url=URL.createObjectURL(blob);img.src=url;if(old)URL.revokeObjectURL(old);
      img.removeAttribute('data-failed');
    }catch(e){if(!disposed){img.alt='预览不可用';img.dataset.failed='true';}}
    finally {running=false;if(!disposed && img.isConnected && (again||live))timer=setTimeout(draw,again?0:delay);again=false;}
  }
  const kill=()=>{disposed=true;clearTimeout(timer);controller.abort();if(url)URL.revokeObjectURL(url);};
  draw();return {draw,kill,play(value){live=value;if(value)draw();else clearTimeout(timer);}};
}

export function cinema(pages, title){
  const d=dialog('s-cinema',title,`<div class="s-cine-top"><b>${esc(title)}</b><span>Esc 退出</span>${closeBtn}</div>
    <div class="s-projection ${pages.length===2?'is-pair':''}">${pages.map(p=>`<img alt="${esc(p.name)}">`).join('')}</div>
    <div class="s-cine-bar"><button data-play>${icon('pause')} 暂停</button><button data-rotate>${icon('rotate')} 模拟输出方向</button></div>`);
  let simulate=false,playing=true,timer;
  const imgs=[...d.querySelectorAll('img')];
  const players=imgs.map((im,i)=>player(im,()=>pages[i],{loop:true,rotate:()=>simulate?pages[i].target.rotate:0,delay:42}));
  d.querySelector('[data-play]').onclick=e=>{playing=!playing;players.forEach(p=>p.play(playing));e.currentTarget.innerHTML=playing?`${icon('pause')} 暂停`:`${icon('play')} 播放`;};
  d.querySelector('[data-rotate]').onclick=e=>{simulate=!simulate;players.forEach(p=>p.draw());e.currentTarget.innerHTML=icon('rotate')+(simulate?' 返回设计方向':' 模拟输出方向');};
  function hud(){d.classList.remove('s-quiet');clearTimeout(timer);timer=setTimeout(()=>{if(playing)d.classList.add('s-quiet');},2400);}
  d.onpointermove=d.onkeydown=hud;hud();d.addEventListener('close',()=>{clearTimeout(timer);players.forEach(p=>p.kill());});
}

export async function upload(file){
  if (!file || !file.size || file.size>64*1024*1024) throw new Error('请选择不超过 64 MB 的非空文件');
  const res=await fetch('/api/upload',{method:'POST',body:file,headers:{'X-ScreenDash':'1','X-Filename':encodeURIComponent(file.name)}});
  const data=await res.json(); if(!res.ok)throw new Error(data.error || '导入失败');return data.path;
}
export const accept='.jpg,.jpeg,.png,.bmp,.gif,.webp,.mp4,.m4v,.webm,.mov,.mkv';
export const mediaRef=path=>({type:kind(path),path});
const clamp=(n,a,b)=>Math.min(b,Math.max(a,n));
const sliders=[['zoom','缩放',1,4,.01,1],['panX','水平位置',-1,1,.01,0],['panY','垂直位置',-1,1,.01,0],['brightness','亮度',0,200,1,100],['contrast','对比度',0,200,1,100],['saturation','饱和度',0,200,1,100]];
const labelValue=(key,v)=>Math.round(v*(['zoom','panX','panY'].includes(key)?100:1))+'%';
export function frameMedia(ctx){
  const {state}=ctx, original=state.page;
  const page=structuredClone(original), bg=page.background;
  const names=new Map(Object.values(state.boot.themes).flatMap(pair=>Object.values(pair).filter(p=>p.background.path).map(p=>[p.background.path,p.name])));
  const titleOf=path=>names.get(path)||basename(path);
  const choices=new Set([...state.boot.assets||[],...names.keys()]);
  let queue=[...(bg.path && ['图片','视频','动图'].includes(bg.type)?[bg.path]:[]),...(bg.playlist||[]).map(x=>x.path)];
  queue.forEach(x=>choices.add(x));
  let selected=0;
  const d=dialog('s-frame','背景与调色',`<div class="s-dialog-head"><h2>背景与调色</h2><span>${esc(page.name)}　${page.width} × ${page.height}</span>${closeBtn}</div>
    <div class="s-frame-grid"><section class="s-frame-left"><div class="s-frame-stage"><img alt="背景预览" draggable="false"></div>
    <div class="s-frame-tips"><span>拖动画面调整位置 · 滚轮缩放</span><span data-current></span></div>
    <div class="s-queue-tools"><b>播放列表</b><label>每 <input type="number" value="${Number(bg.interval)||30}" min="5" max="3600" step="1" data-interval> 秒切换</label><label><input type="checkbox" data-shuffle ${bg.shuffle?'checked':''}> 随机</label></div>
    <div class="s-queue"></div><div class="s-picker"><select aria-label="选择素材"></select><button data-replace>替换</button><button data-add>追加</button><button data-upload>${icon('upload')} 导入</button><input hidden type="file" accept="${accept}"></div></section>
    <section class="s-grade"><h3>构图 <button data-reset>全部重置</button></h3><div class="s-fit">${['cover','contain','stretch','tile'].map((f,i)=>`<button data-fit="${f}">${['铺满','完整','拉伸','平铺'][i]}</button>`).join('')}</div>
    ${sliders.map(([key,label,min,max,step],i)=>`${i===3?'<h3>调色</h3>':''}<label>${label}<input type="range" data-key="${key}" min="${min}" max="${max}" step="${step}"><output></output></label>`).join('')}
    <label class="s-thermal"><input type="checkbox" data-thermal ${bg.reactive?'checked':''}> 温度感应</label><p>以 CPU 温度驱动画面冷暖变化，读不到温度时保留原色。</p></section></div>
    <footer><span data-error role="status">只修改当前作品，不会立即上屏。</span><button data-preview>预览轮播</button><button class="s-primary" data-done>完成</button></footer>`);
  const $=s=>d.querySelector(s), img=$('.s-frame-stage img'), picker=$('select'), msg=$('[data-error]');
  const preview=player(img,()=>queue.length?{...page,background:{...bg,...mediaRef(queue[selected]),playlist:[]}}:page,{loop:true,delay:115});
  d.addEventListener('close',()=>preview.kill());
  function list(){
    picker.replaceChildren(...[...choices].map(path=>new Option(titleOf(path),path)));
    if(queue.length)picker.value=queue[selected];else picker.insertBefore(new Option('选择已有素材…','',true,true),picker.firstChild);
    $('.s-queue').innerHTML=queue.map((path,i)=>`<div class="s-queue-item ${i===selected?'picked':''}"><button data-pick="${i}" title="${esc(basename(path))}"><img src="${poster(path)}" alt="${i+1}"></button>${queue.length>1?`<button data-remove="${i}" aria-label="移出播放列表">×</button>`:''}</div>`).join('')||'<span>选择素材后替换背景，或导入本地文件</span>';
    $('[data-current]').textContent=queue.length?`${selected+1} / ${queue.length}　${titleOf(queue[selected])}`:'';
    $('[data-shuffle]').disabled=$('[data-interval]').disabled=queue.length<2;
    $('[data-add]').disabled=queue.length>=13;
    preview.draw();
  }
  function sync(){
    if(queue.length) Object.assign(bg, mediaRef(queue[0]),{playlist:queue.slice(1).map(mediaRef)});
    bg.shuffle=$('[data-shuffle]').checked;bg.interval=clamp(Math.round(Number($('[data-interval]').value)||30),5,3600);
    return page;
  }
  function choose(path,append=false){
    if(!path){msg.textContent='请先选择或导入素材。';return;}
    if(append&&queue.length>=13){msg.textContent='单幅作品最多轮播 13 份素材。';return;}
    if(append)selected=queue.length;
    queue[selected]=path;choices.add(path);list();msg.textContent='只修改当前作品，不会立即上屏。';
  }
  $('.s-queue').onclick=e=>{const b=e.target.closest('button');if(!b)return;
    if(b.hasAttribute('data-remove')){const i=+b.dataset.remove;queue.splice(i,1);selected=clamp(selected-(i<selected?1:0),0,queue.length-1);}
    else selected=+b.dataset.pick;list();};
  $('[data-add]').onclick=()=>choose(picker.value,true);$('[data-replace]').onclick=()=>choose(picker.value);
  const input=$('input[type="file"]');$('[data-upload]').onclick=()=>input.click();
  input.onchange=async()=>{if(!input.files.length)return;msg.textContent='正在导入…';$('[data-done]').disabled=true;
    try{const path=await upload(input.files[0]);if(!state.boot.assets.includes(path)) state.boot.assets.unshift(path);choose(path,queue.length>0);}
    catch(e){msg.textContent=e.message;}finally{input.value='';$('[data-done]').disabled=false;}};
  function syncUI(){
    d.querySelectorAll('[data-fit]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.fit===bg.fit));
    for(const [key,,,,,def] of sliders){const el=$(`[data-key="${key}"]`);el.value=bg[key]??def;el.nextElementSibling.textContent=labelValue(key,el.value);}
    preview.draw();
  }
  d.querySelectorAll('[data-fit]').forEach(b=>b.onclick=()=>{bg.fit=b.dataset.fit;syncUI();});
  d.querySelectorAll('[data-key]').forEach(el=>el.oninput=()=>{bg[el.dataset.key]=+el.value;el.nextElementSibling.textContent=labelValue(el.dataset.key,el.value);preview.draw();});
  $('[data-thermal]').onchange=e=>{bg.reactive=e.target.checked?'cpu.temp':'';preview.draw();};
  $('[data-reset]').onclick=()=>{for(const [key,,,,,v] of sliders)bg[key]=v;bg.fit='cover';bg.reactive='';$('[data-thermal]').checked=false;syncUI();};
  let drag;
  img.onpointerdown=e=>{img.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,bg.panX||0,bg.panY||0];};
  img.onlostpointercapture=()=>{drag=null;};
  img.onpointermove=e=>{if(!drag)return;const [x,y,px,py]=drag;bg.panX=clamp(px-(e.clientX-x)*2/img.width,-1,1);bg.panY=clamp(py-(e.clientY-y)*2/img.height,-1,1);syncUI();};
  img.onwheel=e=>{e.preventDefault();bg.zoom=clamp(Math.round(((bg.zoom||1)-Math.sign(e.deltaY)*.08)*100)/100,1,4);syncUI();};
  $('[data-preview]').onclick=()=>cinema([sync()],page.name);
  $('[data-done]').onclick=()=>{if(state.page!==original){msg.textContent='当前作品已改变，请重新打开。';return;}sync();d.close();ctx.mutatePage(()=>{original.background=bg;});};
  list();syncUI();
}
