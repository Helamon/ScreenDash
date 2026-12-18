import {icon,ib,esc,slots,kind,basename,poster,mediaURL,reduceMotion,dialog,closeBtn,player,cinema,upload,accept,mediaRef,frameMedia} from './studio-media.js';
import {pairStudio, pairWorks} from './studio-pair.js';
import {themeForm,moving,importTheme,exportTheme} from './studio-themes.js';

const titles={explore:'主题探索',devices:'我的双屏',works:'我的作品',gallery:'素材库'};
const pumpModes={original:'原色',clear:'去灰',vivid:'浓郁'};
const keys=Object.keys(slots);
const logo='<img src="./screendash.svg" width="36" height="36" alt="" draggable="false">';
const light=()=>document.documentElement.dataset.theme==='light';
const slotOf=p=>p.width===p.height?'square':'tall';
const ask=(title,text,cta)=>new Promise(resolve=>{
  const d=dialog('s-ask',title,`<h2>${esc(title)}</h2><p>${esc(text)}</p><footer><button data-close>取消</button><button class="s-primary">${esc(cta)}</button></footer>`);
  d.querySelector('.s-primary').onclick=()=>d.close('yes');d.addEventListener('close',()=>resolve(d.returnValue==='yes'));
});
const cover=(id,slot)=>`/${id==='tide'?'abyss':id==='nocturne'?'nocturne':'collection'}/${id}-${slot}.jpg`;
const fav=(key,on)=>`<button data-fav="${esc(key)}" class="s-iconbtn s-fav" aria-pressed="${on}" aria-label="${on?'取消收藏':'收藏'}" title="${on?'取消收藏':'收藏'}">${icon('heart')}</button>`;
function withClock(p){
  const square=slotOf(p)==='square';
  p.name+=' · 时刻';p.background.dim=36;
  p.widgets=[{id:'time',type:'text',x:24,y:square?391:254,w:310,h:74,z:1,props:{bind:'time',format:'%H:%M',font_family:'Arial',font_size:64,bold:true,color:'#FFFFFF'}}];
  if(!square)p.widgets.push({id:'date',type:'text',x:705,y:277,w:220,h:45,z:2,props:{bind:'date',format:'%m/%d',align:'right',font_family:'Arial',font_size:32,color:'#FFFFFF'}});
  return p;
}
function matchScreen(dev,slot,page){
  if(!dev?.connected)return false;
  const [w,h]=dev.panel||[];
  const type=dev.model==='VMAXB01'?'square':dev.model==='MCVKC03'?'tall':w&&h?(w===h?'square':'tall'):null;
  const binding=page?.target.serial;
  return type===slot && (!binding||(binding.startsWith('model:')?binding===`model:${dev.model}`:binding===dev.serial));
}
export function playbackStatus(status,slot,page,revision){
  const devices=status?.pusher?.screens;
  if(!devices)return '连接状态未知';
  const screen=devices.find(item=>matchScreen(item,slot,page));
  if(!screen)return devices.some(item=>matchScreen(item,slot))?'绑定未匹配':'离线';
  if(screen.paused)return '暂停中';
  if(!page)return '在线 · 待机';
  if(screen.error)return '发送异常';
  if(screen.delivered?.[0]===page.id&&screen.delivered[1]===revision&&(!screen.lastSentAt||Date.now()/1000-screen.lastSentAt<5))return 'USB 已发送';
  return '等待发送确认';
}

export function mountStudio(ctx){
  const {state,toast,postJson}=ctx;
  if(document.querySelector('#studio'))return;
  const host=document.createElement('main'); host.id='studio';document.body.append(host);
  const $=s=>host.querySelector(s);
  const builtins=state.boot.collection||{tide:['潮汐之下','Pelagia','深海微光','','自然']};
  let themes,personal,deleted;
  function indexThemes(){
    themes={...builtins};personal=new Map();deleted=new Set(state.boot.hiddenThemes||[]);
    for(const t of state.boot.personalThemes||[]){
      themes[t.id]=[t.name,'我的主题',t.category,t.description,t.category];personal.set(t.id,t);
      if(t.deleted)deleted.add(t.id);
    }
  }
  indexThemes();
  let tab='explore',selected=null,target='all',overlay=false,filter='全部',busy=false,paused=reduceMotion();
  let players=[],observer,activeVideo=0;
  const isHome=()=>document.body.classList.contains('in-studio');
  window.addEventListener('screen-status',status);
  const isFav=item=>state.boot.library.favorites.includes(item);
  const dynamicTheme=k=>personal.has(k)?Object.values(personal.get(k).pages).some(moving):k!=='nocturne';
  const visibleThemes=()=>Object.keys(themes).filter(k=>{
    if(filter==='回收站')return deleted.has(k);
    if(deleted.has(k))return false;
    if(filter==='我的主题')return personal.has(k);
    if(filter==='收藏')return isFav(k);
    if(filter==='动态')return dynamicTheme(k);
    return filter==='全部'||themes[k][4]===filter;
  });
  const go=dest=>{tab=dest;filter='全部';render();};
  const switchView=home=>{
    document.body.classList.toggle('in-studio',home);host.hidden=!home;
    document.querySelectorAll('.topbar,.workspace').forEach(node=>node.inert=home);
    ctx.closeFloatingUi();
  };
  function stop(){
    activeVideo++;observer?.disconnect();players.forEach(p=>p.kill());players=[];
    host.querySelectorAll('video').forEach(v=>{v.pause();v.removeAttribute('src');v.load();});
  }
  function edit(id,frame=false){
    stop();host.replaceChildren();switchView(false);
    ctx.setCurrentFromId(id||state.page.id);ctx.refreshScale();ctx.renderAll();ctx.startPreview();
    if(frame)frameMedia(ctx);
  }
  async function home(){
    if(state.working||state.saving||busy)return;
    document.activeElement?.blur();
    if(state.dirty){if(!await ctx.savePage('save')||state.dirty)return;}
    switchView(true);go('works');ctx.refreshStatus();
  }
  document.getElementById('open-studio').onclick=home;
  document.getElementById('open-media').onclick=()=>{if(!state.working&&!state.saving)frameMedia(ctx);};
  document.getElementById('open-cinema').onclick=()=>cinema([structuredClone(state.page)],state.page.name);
  function status(){
    if(!isHome())return;
    const list=state.status?.pusher?.screens;
    const count=list?.filter(d=>d.connected).length;
    const node=$('.s-connection');
    if(node){node.classList.toggle('online',!!count);node.lastElementChild.textContent=count?`${count} 屏在线`:state.status?.pusher?.scan?.error?'扫描异常':list?'设备离线':'检查连接';}
    const label=k=>playbackStatus(state.status,k,state.boot.livePages[k],state.boot.revision);
    host.querySelectorAll('[data-health]').forEach(el=>{
      const k=el.dataset.health, value=label(k), p=state.boot.livePages[k];
      const screen=list?.find(s=>matchScreen(s,k,p));
      el.textContent=value+(value==='USB 已发送'&&screen.fps?` · ${Number(screen.fps).toFixed(1)} fps`:'');
      el.title=screen?.error||screen?.serial||'';el.classList.toggle('online',value==='USB 已发送');
    });
    const info=$('.s-deviceinfo');
    if(info){const scan=state.status?.pusher?.scan;info.textContent=scan?.error?`扫描异常：${scan.error}`:count?'发送记录来自 USB 写入，不代表面板已亮起。':'离线也能创作。接好 USB 后，屏幕会读取已设置的画面。';}
  }
  function previewPair(){
    const pair=structuredClone(personal.get(selected)?.pages||state.boot.themes[selected]);
    for(const k of keys){const live=state.boot.livePages[k];if(live)pair[k].target.rotate=live.target.rotate;
      if(overlay&&!personal.has(selected)&&selected!=='nocturne')withClock(pair[k]);}
    return pair;
  }
  const chosen=()=>target==='all'?keys:[target];
  const current=()=>chosen().map(k=>previewPair()[k]);
  function animate(){
    const videos=[...host.querySelectorAll('.s-panel video')];
    if(!videos.length)return;
    const token=activeVideo;
    const toggle=()=>{
      if(token!==activeVideo)return;
      if(document.hidden||paused||document.querySelector('dialog[open]'))videos.forEach(v=>v.pause());
      else for(const v of videos)v.play().catch(()=>{if(token!==activeVideo&& !v.isConnected)v.pause();});
    };
    const sync=()=>{if(token!==activeVideo)return;
      const [a,b]=videos;if(a.readyState>=2&&b.readyState>=2&&!a.paused&&!b.paused&&Math.abs(a.currentTime-b.currentTime)>.12)b.currentTime=a.currentTime;};
    videos[0].ontimeupdate=sync;
    videos.forEach((v,i)=>{v.muted=true;v.onerror=()=>{
      if(!v.isConnected||token!==activeVideo)return;
      const img=document.createElement('img');img.alt=slots[keys[i]];v.replaceWith(img);
      players.push(player(img,()=>state.boot.themes[selected][keys[i]],{loop:!paused}));
    };});
    const watch=new MutationObserver(toggle);watch.observe(document.body,{subtree:true,attributes:true,attributeFilter:['open']});
    document.addEventListener('visibilitychange',toggle);players.push({kill(){watch.disconnect();document.removeEventListener('visibilitychange',toggle);},play:toggle});toggle();
  }
  function filters(options){return `<div class="s-filters">${options.map(f=>`<button data-filter="${esc(f)}" aria-pressed="${f===filter}">${esc(f)}</button>`).join('')}</div>`;}
  const empty=text=>`<div class="s-empty">${esc(text)}</div>`;
  const createButton=`<button data-act="new-theme">${icon('plus')} 创建主题</button>`;
  function explore(){
    const ids=visibleThemes();
    if(!ids.includes(selected))selected=ids[0];
    const bin=filter==='回收站';
    const genres=new Set(Object.keys(themes).filter(k=>!deleted.has(k)).map(k=>themes[k][4]));
    const bar=`<div class="s-section"><h2>主题收藏馆 <small>${String(ids.length).padStart(2,'0')}</small></h2>
      <div class="s-actions">${filters(['我的主题','回收站'])}<button data-act="import-theme">${icon('upload')} 导入主题</button>${createButton}</div>
      <input type="file" hidden id="s-theme-file" accept=".zip"></div>
      ${filters([...new Set(['全部','收藏','动态',...genres])].filter(g=>g!=='我的主题'&&g!=='回收站'))}`;
    if(!ids.length)return bar+empty(bin?'回收站是空的。':filter==='我的主题'?'点击「创建主题」，将两块屏幕的画面保存为一套主题。':filter==='收藏'?'点亮主题右上角的爱心，在这里快速找到它。':'暂无主题。可创建主题、导入主题，或从回收站恢复。');
    const own=personal.has(selected),dynamic=dynamicTheme(selected);
    const [name,english,tag,desc]=themes[selected];
    const pair=previewPair();
    const tile=k=>personal.has(k)?`<div class="s-mini-pair">${keys.map(s=>`<img alt="" data-mini="${s}">`).join('')}</div>`:`<img src="${cover(k,'tall')}" alt="">`;
    return `<div class="s-hero" style="--art:${own?'radial-gradient(ellipse at 30% 50%,#267980,#1e274b)':`url('${cover(selected,'tall')}')`}">
      <div class="s-visual"><div class="s-pair">${keys.map(k=>`<figure class="s-unit ${!bin&&target!=='all'&&target!==k?'is-muted':''}"><div class="s-panel" data-unit="${k}">${own?`<img alt="${slots[k]}">`:!dynamic||overlay?`<img src="${cover(selected,k)}" alt="${slots[k]}">`:`<video loop muted playsinline poster="${cover(selected,k)}" src="${mediaURL(pair[k].background.path)}"></video>`}</div><figcaption>${slots[k]} <span>${pair[k].width} × ${pair[k].height}</span></figcaption></figure>`).join('')}</div>
        ${ids.length>1?`<div class="s-switch">${ib('prev','prev','上一套')}<span>${ids.indexOf(selected)+1} / ${ids.length}</span>${ib('next','next','下一套')}</div>`:''}
        <div class="s-veils">${dynamic?ib('play',paused?'play':'pause',paused?'播放':'暂停'):''}${ib('cinema','fullscreen','沉浸预览')}</div></div>
      <div class="s-caption"><div class="s-kicker">${esc(english)}<i></i>${esc(tag)}</div><h1>${esc(name)}${bin?'':fav(selected,isFav(selected))}</h1><p>${esc(desc||'冷头屏与机箱屏的专属搭配。')}</p>
      ${bin?`<div class="s-actions s-bin"><button class="s-primary" data-act="restore-theme">恢复主题</button>${own?'<button class="s-danger" data-act="purge-theme">永久删除</button>':''}</div>`:`<div class="s-controls"><div class="s-target">${['all',...keys].map(k=>`<button data-target="${k}" aria-pressed="${k===target}">${slots[k]||'双屏'}</button>`).join('')}</div>
      ${own?'':dynamic?`<label class="s-clock"><input type="checkbox" data-clock ${overlay?'checked':''}>叠加时钟</label>`:'<span>数据随传感器变化</span>'}</div>
      <div class="s-actions"><button class="s-primary" data-act="publish">应用到${slots[target]||'双屏'}${icon('arrow')}</button><button data-act="remix">${icon('edit')} 再创作</button></div>
      <div class="s-theme-tools">${own?'<button data-act="edit-theme">编辑主题</button><button data-act="export-theme">导出主题</button>':''}<button class="s-danger" data-act="delete-theme">删除主题</button></div>`}
      </div></div>
      ${bar}<div class="s-shelf">${ids.map(k=>`<article class="s-tile ${k===selected?'selected':''}"><button data-theme-id="${esc(k)}" aria-pressed="${k===selected}"><div>${tile(k)}${k===selected?`<i>${icon('check')}</i>`:''}</div><strong>${esc(themes[k][0])}</strong><small>${personal.has(k)?'我的主题 · ':''}${esc(themes[k][2])}</small></button>${bin?'':fav(k,isFav(k))}</article>`).join('')}</div>`;
  }
  function devices(){
    const live=state.boot.livePages,prev=state.boot.previousPages;
    return `<div class="s-pagehead"><h1>我的双屏</h1><div class="s-actions"><button data-act="color">${icon('sun')} 冷头屏色彩 · ${pumpModes[state.boot.pumpColor]||'去灰'}</button><button data-act="settings">${icon('gear')} 连接与自检</button></div></div><div class="s-monitors">${keys.map(k=>{
      const p=live[k],id=p?.id,draft=state.boot.draftIds.includes(id),editId=state.pages.some(q=>q.id===id);
      return `<article><div class="s-row"><h2>${icon(k)} ${slots[k]}</h2><span data-health="${k}"></span></div>
      <div class="s-monitor">${p?`<img data-live="${k}" alt="${esc(p.name)}">`:'暂无播放作品'}</div>
      <div class="s-row"><div><small>播放设置 ${draft?'· 有独立草稿':''}</small><h3>${esc(p?.name||'未设置')}</h3></div>${p?ib('live:'+k,'fullscreen','预览播放版本'):''}</div>
      <p>${p?`${p.width} × ${p.height}　·　输出 ${Number(p.target.rotate)}°　·　${esc(p.target.serial||'按屏型匹配')}`:'选择主题或创建自己的作品'}</p>
      <div class="s-actions"><button data-nav="explore">更换主题</button>${editId?`<button data-edit="${esc(id)}">${draft?'编辑草稿':'编辑作品'}</button>`:''}${prev[k]?`<button data-restore="${k}">${icon('redo')} 恢复上一版</button>`:''}</div></article>`;
    }).join('')}</div><div class="s-devicebar"><span class="s-deviceinfo"></span>${keys.every(k=>prev[k])?'<button data-restore="all">分别恢复两屏上一版</button>':''}${keys.every(k=>live[k])?'<button data-act="new-theme">存为主题</button>':''}<button data-act="pair">预览双屏</button></div>`;
  }
  function works(){
    const bin=filter==='回收站';
    const pages=bin?Object.entries(state.boot.deletedWorks||{}).reverse():[...state.pages].reverse().filter(p=>filter==='全部'||(filter==='草稿'?state.boot.draftIds.includes(p.id):slots[slotOf(p)]===filter)).map(p=>[p.id,p]);
    return `<div class="s-pagehead"><h1>我的作品</h1><div class="s-actions"><button data-act="blank:square">${icon('plus')} 冷头屏</button><button data-act="blank:tall">${icon('plus')} 机箱屏</button>${createButton}<button data-act="mix" class="s-primary">${icon('explore')} 自由配对</button></div></div>
    ${filters(['全部','冷头屏','机箱屏','草稿','回收站'])}<div class="s-grid">${pages.map(([id,p])=>{
      const k=slotOf(p),draft=state.boot.draftIds.includes(p.id),live=state.boot.livePages[k]?.id===p.id;
      const actions=bin?`<button data-work-action="restore-work">恢复作品</button><button class="s-danger" data-work-action="purge-work">永久删除</button>`:
        `<button data-edit="${esc(id)}">${icon('edit')} 编辑</button>${ib('work:'+id,'fullscreen','预览作品')}<button class="s-danger" data-work-action="delete">删除</button>`;
      return `<article class="s-card"><button ${bin?'data-act="deleted:'+esc(id)+'"':'data-edit="'+esc(id)+'"'}><div class="s-thumbnail"><img data-work="${esc(id)}" alt="${esc(p.name)}"></div><h3>${esc(p.name)}</h3><p>${slots[k]} · ${p.width} × ${p.height} ${bin?' · 已删除':draft?' · 草稿未应用':live?' · 已设为播放版本':''}</p></button><div class="s-row" data-work-key="${esc(id)}">${actions}</div></article>`;
    }).join('')||empty(bin?'回收站是空的。':'还没有符合条件的作品。')}</div>`;
  }
  function gallery(){
    const items=state.boot.assets.filter(path=>state.boot.library.hidden.includes(path)===(filter==='已隐藏')&&(filter==='收藏'?isFav(path):['视频','图片','动图'].includes(filter)?kind(path)===filter:true));
    return `<div class="s-pagehead"><h1>素材库</h1><button class="s-primary" data-act="import">${icon('upload')} 导入素材</button></div>
    <input type="file" multiple hidden accept="${accept}" id="s-files"><div class="s-drop" data-drop>拖入图片、GIF 或视频　·　单个文件 ≤ 64 MB，视频 ≤ 180 秒</div>
    ${filters(['全部','图片','动图','视频','收藏','已隐藏'])}<div class="s-grid">${items.map(path=>`<article class="s-card"><button data-use="${esc(path)}"><div class="s-thumbnail"><img src="${poster(path)}" loading="lazy" alt="${esc(basename(path))}"></div><h3>${esc(basename(path))}</h3><p>${kind(path)}</p></button>${fav(path,isFav(path))}<div class="s-row"><button data-use="${esc(path)}">用作背景</button><button data-hide="${esc(path)}">${filter==='已隐藏'?'取消隐藏':'隐藏'}</button></div></article>`).join('')||empty(filter==='全部'?'把你喜欢的画面放进机箱。先导入素材，再选目标屏幕。':'没有匹配的素材。')}</div>`;
  }
  function render(preserve=false){
    stop();const scroll=preserve?$('.s-scroll')?.scrollTop||0:0;
    host.innerHTML=`<header class="s-header"><div class="s-brand">${logo}ScreenDash<small>${esc(state.boot.version?.split('.').slice(0,2).join('.')||'2.2')}</small></div>
      <nav>${Object.entries(titles).map(([k,t])=>`<button data-nav="${k}" ${tab===k?'aria-current="page"':''}>${t}</button>`).join('')}</nav>
      <div class="s-right"><button class="s-connection" data-nav="devices"><i></i><span>检查连接</span></button>${ib('mode',light()?'moon':'sun','切换明暗外观')}${ib('settings','gear','设置')}<button class="s-create" data-act="open-editor">${icon('edit')} 创作工坊</button></div></header>
      <div class="s-scroll"><section class="s-body s-${tab}">${({explore,devices,works,gallery})[tab]()}</section></div>`;
    $('.s-scroll').scrollTop=scroll;status();
    if(tab==='explore'){
      $('#s-theme-file').onchange=e=>{
        const file=e.target.files[0];e.target.value='';
        if(file)run(async()=>{toast('正在核对主题包…');savedTheme(await importTheme(file));});
      };
      if(!selected)return;
      if(personal.has(selected)){
        const pair=previewPair();keys.forEach(k=>players.push(player($(`[data-unit="${k}"] img`),()=>pair[k],{loop:!paused&&!!moving(pair[k])})));
      }else if(overlay&&selected!=='nocturne'){
        const pair=previewPair();keys.forEach(k=>players.push(player($(`[data-unit="${k}"] img`),()=>pair[k],{loop:!paused})));}
      else if(selected!=='nocturne')animate();
      else keys.forEach(k=>players.push(player($(`[data-unit="${k}"] img`),()=>state.boot.themes.nocturne[k],{loop:true,delay:1100})));
      if($('.s-mini-pair')){
        observer=new IntersectionObserver((entries,watch)=>{
          for(const e of entries)if(e.isIntersecting&&e.target.isConnected){
            const btn=e.target;watch.unobserve(btn);
            const pair=personal.get(btn.dataset.themeId).pages;
            const views=[...btn.querySelectorAll('[data-mini]')].map(im=>player(im,()=>pair[im.dataset.mini],{delay:145}));
            btn.onpointerenter=btn.onfocus=()=>{if(!paused)views.forEach((v,i)=>v.play(!!moving(pair[keys[i]])));};
            btn.onpointerleave=btn.onblur=()=>views.forEach(v=>v.play(false));
            players.push({kill:()=>views.forEach(v=>v.kill()),play:on=>{if(!on)btn.onblur();}});
          }
        },{root:$('.s-scroll'),rootMargin:'120px'});
        host.querySelectorAll('.s-mini-pair').forEach(div=>observer.observe(div.closest('button')));
      }
    }else if(tab==='devices'){
      host.querySelectorAll('[data-live]').forEach(img=>players.push(player(img,()=>state.boot.livePages[img.dataset.live],{loop:!reduceMotion(),delay:110})));
    }else if(tab==='works'){
      observer=new IntersectionObserver((entries,watch)=>{
        for(const e of entries)if(e.isIntersecting&&e.target.isConnected){
          const img=e.target;watch.unobserve(img);
          const page=filter==='回收站'?state.boot.deletedWorks[img.dataset.work]:state.pages.find(p=>p.id===img.dataset.work);
          if(page)players.push(player(img,()=>page));
        }
      },{root:$('.s-scroll'),rootMargin:'240px'});
      host.querySelectorAll('[data-work]').forEach(img=>observer.observe(img));
    }else if(tab==='gallery'){
      host.querySelectorAll('[data-use] .s-thumbnail').forEach(thumb=>{
        const path=thumb.closest('[data-use]').dataset.use;
        if(kind(path)==='图片'||reduceMotion())return;
        const button=thumb.closest('button');
        let timer,view;
        const stopHover=()=>{clearTimeout(timer);view?.kill();view=null;thumb.querySelector('.s-hover')?.remove();};
        const startHover=()=>{
          stopHover();timer=setTimeout(()=>{
            if(!thumb.isConnected)return;
            const page=structuredClone(state.boot.themes.tide.tall);
            Object.assign(page.background,mediaRef(path),{fit:'contain'});
            const img=new Image();img.className='s-hover';img.alt='';thumb.append(img);
            view=player(img,()=>page,{loop:true,delay:100});
          },220);
        };
        button.onpointerenter=button.onfocus=startHover;
        button.onpointerleave=button.onblur=stopHover;
        players.push({kill:stopHover});
      });
      $('#s-files').onchange=e=>importFiles([...e.target.files]);
      $('.s-scroll').ondragover=e=>{e.preventDefault();$('.s-drop').classList.add('over');};
      $('.s-scroll').ondragleave=e=>{if(!e.currentTarget.contains(e.relatedTarget))$('.s-drop').classList.remove('over');};
      $('.s-scroll').ondrop=e=>{e.preventDefault();$('.s-drop').classList.remove('over');importFiles([...e.dataTransfer.files]);};
    }
  }
  async function importFiles(files){
    if(busy||!files.length)return;busy=true;host.inert=true;
    const errors=[];let n=0;
    try{for(const file of files){$('.s-drop').textContent=`正在导入 ${++n} / ${files.length}　${file.name}`;
      try{const path=await upload(file);if(!state.boot.assets.includes(path))state.boot.assets.unshift(path);
        if(state.boot.library.hidden.includes(path))state.boot.library=await postJson('/api/library',{item:path,key:'hidden',on:false});}
      catch(e){errors.push(`${file.name}：${e.message}`);}}
      if(errors.length)toast(`导入 ${n-errors.length} 个，失败 ${errors.length} 个。${errors[0]}`,'error');else toast(`已导入 ${n} 个文件`,'ok');go('gallery');
    }finally{host.inert=false;busy=false;}
  }
  function use(path){
    const d=dialog('s-ask','用作背景',`<div class="s-row"><h2>用作背景</h2>${closeBtn}</div><p>${esc(basename(path))} · 选一块屏幕创建草稿，或为两块屏幕分别取景。</p><footer>${keys.map(k=>`<button data-use-slot="${k}">${icon(k)} ${slots[k]}</button>`).join('')}<button data-duo class="s-primary">${icon('explore')} 一图双屏</button></footer>`);
    d.querySelector('[data-duo]').onclick=()=>{d.close();pairStudio(state,path,withClock,submitPair,makeTheme);};
    d.querySelectorAll('[data-use-slot]').forEach(b=>b.onclick=()=>{
      const k=b.dataset.useSlot,p=structuredClone(state.boot.themes.tide[k]);p.name=basename(path).slice(0,32)+' · '+slots[k];p.background={...p.background,...mediaRef(path)};
      d.close();run(()=>submit({action:'compose',pages:[p],publish:false},true,true));});
  }
  async function submitPair(pages,publish,existing,close){
    const result=await postJson('/api/pages',existing?{action:'pair-works',pages}:{action:'compose',pages,publish});
    close();
    Object.assign(state.boot,result);ctx.updatePageList(result.pages,result.currentId);
    if(!publish){go('works');toast('两幅草稿已保存，未改变播放画面。');return;}
    go('devices');ctx.refreshStatus();toast('双屏播放设置已保存，发送状态请看各屏指示。');
  }
  async function submit(body,open=false,frame=false){
    const result=await postJson('/api/pages',body);Object.assign(state.boot,result);
    ctx.updatePageList(result.pages,result.currentId);
    if(open){edit(result.currentId,frame);return;}
    go('devices');await ctx.refreshStatus();status();
    const affected=body.action==='restore'?(body.slot==='all'?keys:[body.slot]):Object.keys(result.created);
    toast('播放设置已保存。'+affected.map(k=>slots[k]+'：'+playbackStatus(state.status,k,result.livePages[k],result.revision)).join('；'));
  }
  async function run(work){
    if(busy||state.saving||state.working)return;
    busy=true;host.inert=true;
    try{await work();}catch(e){toast(e.message||'操作未完成','error');}
    finally{host.inert=false;busy=false;}
  }
  function updateThemes({personalThemes,hiddenThemes,assets}){
    Object.assign(state.boot,{personalThemes,hiddenThemes,assets});indexThemes();
  }
  function savedTheme(result){
    updateThemes(result);tab='explore';filter='我的主题';selected=result.id;target='all';overlay=false;render();
    toast('已保存到「我的主题」，播放画面未改变。','ok');
  }
  function makeTheme(options){themeForm(ctx,savedTheme,options);}
  async function changeTheme(act){
    const id=selected,action=act.split('-')[0],own=personal.has(id);
    if(action!=='restore'){
      const purge=action==='purge';
      const note=purge?'永久删除后无法恢复。':own?'可以在主题回收站恢复。':'内置主题将从列表移除，可在回收站恢复。';
      if(!await ask(`${purge?'永久删除':'删除'}主题「${themes[id][0]}」？`,note+'不会删除作品、素材或中断播放。',purge?'永久删除':'移至回收站'))return;
    }
    updateThemes(await postJson('/api/themes',{action,id}));
    if(action==='restore'){filter=own?'我的主题':'全部';selected=id;}
    else if(!visibleThemes().length&&filter!=='回收站'&&filter!=='我的主题')filter='全部';
    target='all';overlay=false;render();toast(action==='restore'?'已恢复主题':action==='purge'?'已永久删除主题':'主题已移至回收站');
  }
  async function changeWork(action,id){
    if(action==='delete'&&state.pages.length===1){toast('至少保留一幅作品。请先新建一幅，再删除这幅。');return;}
    if(action!=='restore-work'){
      const purge=action==='purge-work',p=purge?state.boot.deletedWorks[id]:state.pages.find(v=>v.id===id);
      if(!await ask(`${purge?'永久删除':'删除'}作品「${p.name}」？`,(purge?'此操作无法撤销。':'可以在作品回收站恢复。')+'不影响已保存的主题、素材和当前播放。',purge?'永久删除':'移至回收站'))return;
    }
    const result=await postJson('/api/pages',{action,id});
    Object.assign(state.boot,result);ctx.updatePageList(result.pages,result.currentId);
    if(action==='restore-work')filter='全部';
    render(action!=='restore-work');toast(action==='restore-work'?'已恢复作品':action==='delete'?'作品已移至回收站':'已永久删除作品');
  }
  function pumpSettings(){
    const d=dialog('s-ask s-color','冷头屏色彩',`<div class="s-row"><h2>冷头屏色彩</h2>${closeBtn}</div>
      <p>请看着冷头屏切换。只调整 VMAXB01 的输出，不改变电脑预览、作品或机箱屏。</p>
      <div class="s-target">${Object.entries(pumpModes).map(([key,label])=>`<button data-color="${key}" aria-pressed="${state.boot.pumpColor===key}">${label}</button>`).join('')}</div>
      <p>原色保留原始画面。去灰加深暗部、略微提色。若仍显得偏灰，可试试浓郁；暗部细节不足时请退回前一档。</p>
      <small role="status">选择后立即保存，离线时下次连接生效。</small>`);
    const buttons=[...d.querySelectorAll('[data-color]')];
    for(const button of buttons)button.onclick=async()=>{
      const msg=d.querySelector('small');msg.textContent='正在保存…';
      buttons.forEach(b=>b.disabled=true);d.oncancel=e=>e.preventDefault();d.querySelector('[data-close]').disabled=true;
      try{
        const {profile}=await postJson('/api/pump-color',{profile:button.dataset.color});
        state.boot.pumpColor=profile;buttons.forEach(b=>b.setAttribute('aria-pressed',b.dataset.color===profile));
        $('[data-act=color]').innerHTML=icon('sun')+' 冷头屏色彩 · '+pumpModes[profile];
        msg.textContent=`已保存「${pumpModes[profile]}」${state.status?.pusher?.screens?.some(s=>s.connected&&s.model==='VMAXB01')?'，从下一帧起使用。':'，连接冷头屏后生效。'}`;
      }catch(e){msg.textContent=e.message;}finally{buttons.forEach(b=>b.disabled=false);d.oncancel=null;d.querySelector('[data-close]').disabled=false;}
    };
  }
  host.onchange=e=>{if(e.target.hasAttribute('data-clock')){overlay=e.target.checked;render(true);}};
  host.onclick=e=>{
    const b=e.target.closest('button');if(!b||busy)return;
    const {nav,act,themeId,filter:f,target:t,fav:item,edit:id,restore,hide,use:path}=b.dataset;
    if(nav){if(nav==='explore'&&b.textContent==='更换主题')target=keys[[...host.querySelectorAll('.s-monitors article')].indexOf(b.closest('article'))]||'all';go(nav);return;}
    if(themeId){selected=themeId;render();return;}
    if(t){target=t;render(true);return;}
    if(f){filter=f;if(tab==='explore'&&['我的主题','回收站'].includes(f)){target='all';overlay=false;}render(tab!=='explore');return;}
    if(act==='prev'||act==='next'){
      const ids=visibleThemes();selected=ids[(ids.indexOf(selected)+(act==='prev'?-1:1)+ids.length)%ids.length];render();
      $(`[data-act="${act}"]`)?.focus({preventScroll:true});return;
    }
    if(act==='color'){pumpSettings();return;}
    if(id){edit(id);return;}
    if(path){use(path);return;}
    if(act==='settings'){ctx.openSettings();return;}
    if(act==='mode'){document.getElementById('btn-theme').click();render(true);return;}
    if(act==='open-editor'){edit();return;}
    if(act==='mix'){pairWorks(state,submitPair,makeTheme);return;}
    if(act==='new-theme'){makeTheme({fromWorks:tab==='works'});return;}
    if(act==='edit-theme'){makeTheme({theme:personal.get(selected)});return;}
    if(act==='import-theme'){$('#s-theme-file').click();return;}
    if(act==='export-theme'){run(()=>exportTheme(personal.get(selected),toast));return;}
    if(['delete-theme','restore-theme','purge-theme'].includes(act)){run(()=>changeTheme(act));return;}
    if(b.dataset.workAction){run(()=>changeWork(b.dataset.workAction,b.parentElement.dataset.workKey));return;}
    if(act?.startsWith('deleted:')){const page=state.boot.deletedWorks[act.slice(8)];cinema([page],page.name);return;}
    if(act==='import'){$('#s-files').click();return;}
    if(act==='play'){paused=!paused;players.forEach(p=>p.play(paused===false));b.innerHTML=icon(paused?'play':'pause');b.title=paused?'播放':'暂停';b.setAttribute('aria-label',b.title);return;}
    if(act==='cinema'){cinema(current(),themes[selected][0]);return;}
    if(act==='pair'){const pair=keys.map(k=>state.boot.livePages[k]).filter(Boolean);if(pair.length)cinema(pair,'播放版本');else toast('还没有播放作品');return;}
    if(act?.startsWith('live:')||act?.startsWith('work:')){const p=act.startsWith('live:')?state.boot.livePages[act.slice(5)]:state.pages.find(q=>q.id===act.slice(5));cinema([p],p.name);return;}
    run(async()=>{
      if(item||hide){
        const key=hide?'hidden':'favorites',name=item||hide;
        state.boot.library=await postJson('/api/library',{key,item:name,on:!state.boot.library[key].includes(name)});
        if(tab==='explore'&&filter==='收藏'&&!isFav(selected))selected=visibleThemes()[0]||selected;
        if(hide)toast('已更新素材可见性，原文件和引用不变。');render(true);
      }else if(act==='publish'||act==='remix'){
        await submit({action:'compose',pages:current(),publish:act==='publish'},act==='remix');
        if(act==='remix')toast(target==='all'?'已创建两个草稿，可在顶部切换作品。':'已创建独立草稿。');
      }else if(act?.startsWith('blank:')){
        const k=act.slice(6);await submit({action:'create',template:k==='square'?'blank':'blank-wide',name:slots[k]+' · 新作品'},true);
      }else if(restore){
        const text=(restore==='all'?keys:[restore]).map(k=>`${slots[k]}：${state.boot.previousPages[k]?.name}`).join('　');
        if(await ask('恢复上次播放版本？',text+'。不覆盖作品和草稿，离线时将在下次连接后发送。','恢复播放设置'))await submit({action:'restore',slot:restore});
      }
    });
  };
  window.setInterval(status,1000);
  if(state.dirty){switchView(false);ctx.refreshScale();ctx.renderAll();ctx.startPreview();}
  else{switchView(true);render();}
}
