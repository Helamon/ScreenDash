// Personal diptychs. Work on copies until the user explicitly commits both panels.
import {icon,esc,slots,dialog,closeBtn,player,cinema,mediaRef,basename,reduceMotion} from './studio-media.js';

const keys=Object.keys(slots);
const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
const ranges=[['zoom','缩放',1,4],['panX','水平',-1,1],['panY','垂直',-1,1]];

export function pairStudio(state,path,withClock,submit,saveTheme){
  const pages=keys.map((slot,i)=>{
    const p=structuredClone(state.boot.themes.tide[slot]);
    p.name=`${basename(path).replace(/\.[^.]+$/,'').slice(0,28)} · ${slots[slot]}`;
    Object.assign(p.background,mediaRef(path),{zoom:i?1:1.2,panX:0,panY:0});
    p.target.rotate=state.boot.livePages[slot]?.target.rotate??p.target.rotate;
    return p;
  });
  openPair(pages,submit,null,withClock,saveTheme);
}

export function pairWorks(state,submit,saveTheme){
  const lists=keys.map((slot,i)=>[...state.pages].reverse().filter(p=>!i?(p.width===p.height):(p.width!==p.height)));
  const pages=lists.map(list=>list[0]);
  if(!pages.every(Boolean)){
    dialog('s-ask','还缺一块屏的作品',`<h2>先创建${pages[0]?'机箱屏':'冷头屏'}作品</h2><p>每种屏型至少需要一幅作品，也可以直接在素材库中选择「一图双屏」。</p><footer><button data-close>知道了</button></footer>`);
    return;
  }
  openPair(pages,submit,lists,null,saveTheme);
}

function openPair(pages,submit,lists,withClock,saveTheme){
  const title=lists?'自由配对':'一图双屏';
  const controls=i=>lists?`<select aria-label="${slots[keys[i]]}作品">${lists[i].map((p,j)=>`<option value="${j}">${esc(p.name)}</option>`).join('')}</select>`:
    ranges.map(([key,label,min,max])=>`<label>${label}<input type="range" data-key="${key}" min="${min}" max="${max}" step="0.01"><output></output></label>`).join('');
  const d=dialog('s-frame s-duo',title,`<div class="s-dialog-head"><h2>${title}</h2><span>${lists?'从作品中各挑一幅，同时应用到对应屏幕。':'同一份素材，两种取景。拖动画面调整位置，滚轮缩放。'}</span>${closeBtn}</div>
    <div class="duo-grid">${keys.map((key,i)=>`<section><div class="duo-shot"><img draggable="false" alt="${slots[key]}"></div><div class="duo-bar"><h3>${slots[key]}</h3>${lists?'':'<button data-reset>重置</button>'}</div>${controls(i)}</section>`).join('')}</div>
    <footer><span role="status">${lists?'将应用已保存的版本，含所选草稿与输出设置。':'仅保存草稿不会改变当前播放画面。'}</span>${lists?'':'<label><input type="checkbox" data-clock> 叠加时钟</label>'}<button data-view>${icon('fullscreen')} 预览</button>${lists?'':'<button data-save>存为两幅草稿</button>'}<button data-publish class="s-primary">应用到双屏 ${icon('arrow')}</button></footer>`);
  const $=sel=>d.querySelector(sel);
  const get=i=>$('[data-clock]')?.checked?withClock(structuredClone(pages[i])):pages[i];
  const imgs=[...d.querySelectorAll('img')];
  const views=imgs.map((im,i)=>player(im,()=>get(i),{loop:!reduceMotion(),delay:80}));
  d.addEventListener('close',()=>views.forEach(v=>v.kill()));
  if(!lists)$('[data-clock]').onchange=()=>views.forEach(v=>v.draw());
  imgs.forEach((img,i)=>{
    const section=img.closest('section');
    if(lists){
      section.querySelector('select').onchange=e=>{pages[i]=lists[i][+e.target.value];views[i].draw();};
      return;
    }
    img.classList.add('draggable');
    const bg=pages[i].background;
    const sliders=[...section.querySelectorAll('input')];
    function sync(){
      for(const el of sliders){el.value=bg[el.dataset.key];el.nextElementSibling.textContent=Math.round(+el.value*100)+'%';}
      views[i].draw();
    }
    sliders.forEach(el=>el.oninput=()=>{bg[el.dataset.key]=Number(el.value);sync();});
    section.querySelector('[data-reset]').onclick=()=>{Object.assign(bg,{panX:0,panY:0,zoom:1});sync();};
    let drag;
    img.onpointerdown=e=>{img.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,bg.panX,bg.panY];};
    img.onlostpointercapture=()=>{drag=null;};
    img.onpointermove=e=>{if(!drag)return;const [x,y,px,py]=drag;
      bg.panX=clamp(px-(e.clientX-x)*2/img.width,-1,1);bg.panY=clamp(py-(e.clientY-y)*2/img.height,-1,1);sync();};
    img.onwheel=e=>{e.preventDefault();bg.zoom=clamp(Math.round((bg.zoom-Math.sign(e.deltaY)*.08)*100)/100,1,4);sync();};
    sync();
  });
  $('[data-view]').onclick=()=>cinema([get(0),get(1)],title);
  const save=document.createElement('button');save.dataset.makeTheme='';save.textContent='存为主题';
  $('[data-publish]').before(save);
  save.onclick=()=>saveTheme({pair:{square:get(0),tall:get(1)},done:()=>d.close()});
  const commit=async publish=>{
    const status=$('[role=status]');status.textContent='正在核对两块屏幕的素材…';d.inert=true;d.oncancel=e=>e.preventDefault();
    try{await submit([get(0),get(1)],publish,!!lists,()=>d.close());}
    catch(e){status.textContent=e.message;status.title=e.message;}
    finally{d.inert=false;d.oncancel=null;}
  };
  $('[data-publish]').onclick=()=>commit(true);
  if(!lists)$('[data-save]').onclick=()=>commit(false);
}
