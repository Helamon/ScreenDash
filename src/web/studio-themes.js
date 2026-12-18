import {esc, slots, closeBtn, dialog, player, cinema, reduceMotion} from './studio-media.js';

const keys=Object.keys(slots);
const valid=(p,k)=>p && (k==='square'?p.width===480&&p.height===480:p.width===960&&p.height===360);
export function moving(p){
  const bg=p.background;
  return ['视频','动图'].includes(bg.type)||bg.playlist?.length||bg.reactive||
    p.widgets.some(w=>w.props?.bind && w.props.bind!=='none'||w.type==='gif');
}

// Keep the source of each option explicit: a saved theme can outlive the work it came from.
export function themeForm(ctx, saved, {theme, pair, fromWorks=false, done}={}){
  const {state,postJson}=ctx;
  const title=theme?'编辑主题':'创建主题';
  const options=keys.map(k=>{
    const list=[];
    const add=(page,source)=>{if(valid(page,k))list.push({page,label:source+' · '+page.name});};
    add(theme?.pages[k],'主题原版');add(pair?.[k],'已选画面');
    const works=[...state.pages].reverse().filter(p=>valid(p,k));
    const addWorks=()=>works.forEach((p,i)=>add(p,(state.boot.draftIds.includes(p.id)?'草稿 ':'作品 ')+(i+1)));
    if(fromWorks)addWorks();
    add(state.boot.livePages[k],'当前播放');
    if(!fromWorks)addWorks();
    for(const other of state.boot.personalThemes||[]){
      if(!other.deleted&&other.id!==theme?.id)add(other.pages[k],`主题「${other.name}」`);
    }
    for(const [id,pages] of Object.entries(state.boot.themes)){
      if(!state.boot.hiddenThemes?.includes(id))add(pages[k],'内置');
    }
    if(!list.length){
      const blank=structuredClone(state.boot.themes.tide[k]);
      blank.name=slots[k];blank.background={type:'渐变'};add(blank,'空白');
    }
    return list;
  });
  const pages=options.map(l=>l[0].page);
  const categories=[...new Set(['自定义',...Object.values(state.boot.collection||{}).map(v=>v[4]),...(state.boot.personalThemes||[]).filter(t=>!t.deleted).map(t=>t.category)])];
  const d=dialog('s-frame s-theme-form',title,`<div class="s-dialog-head"><h2>${title}</h2><span>选择两幅画面，保存至「主题探索 → 我的主题」</span>${closeBtn}</div>
    <form><div class="duo-grid">${keys.map((k,i)=>`<section><div class="duo-shot"><img alt="${slots[k]}"></div>
      <label class="duo-bar" for="source-${k}">${slots[k]}</label><select id="source-${k}">${options[i].map((item,j)=>`<option value="${j}">${esc(item.label)}</option>`).join('')}</select></section>`).join('')}</div>
    <div class="s-theme-fields"><label>主题名称<input name="name" required maxlength="32" placeholder="给这对画面起个名字" value="${esc(theme?.name)}"></label>
    <label>分类<input name="category" maxlength="12" list="theme-categories" placeholder="自定义" value="${esc(theme?.category)}"></label>
    <datalist id="theme-categories">${categories.map(c=>`<option value="${esc(c)}"></option>`).join('')}</datalist>
    <label>描述<input name="description" maxlength="120" placeholder="选填 · 介绍一下你的主题" value="${esc(theme?.description)}"></label></div>
    <footer><span role="status">保存独立副本，不会改变当前播放或原作品。</span><button type="button" data-view>双屏预览</button><button type="submit" class="s-primary" data-save-theme>${theme?'保存修改':'保存主题'}</button></footer></form>`);
  const views=[...d.querySelectorAll('section')].map((el,i)=>{
    const v=player(el.querySelector('img'),()=>pages[i],{loop:!reduceMotion(),delay:95});
    el.querySelector('select').onchange=e=>{pages[i]=options[i][Number(e.target.value)].page;v.draw();};
    return v;
  });
  d.addEventListener('close',()=>views.forEach(v=>v.kill()));
  const form=d.querySelector('form'),msg=d.querySelector('[role=status]');
  form.elements.namedItem('name').focus();
  d.querySelector('[data-view]').onclick=()=>cinema(pages,title);
  form.onsubmit=async e=>{
    e.preventDefault();if(d.inert)return;
    const value=key=>form.elements.namedItem(key).value.trim();
    if(!value('name')){msg.textContent='请输入主题名称';return;}
    d.inert=true;d.oncancel=ev=>ev.preventDefault();msg.textContent='正在核对两块屏幕的素材…';
    try{
      const result=await postJson('/api/themes',{action:theme?'update':'create',id:theme?.id,name:value('name'),
        category:value('category')||'自定义',description:value('description'),pages:{square:pages[0],tall:pages[1]}});
      d.close();done?.();saved(result);
    }catch(error){msg.textContent=error.message;msg.title=error.message;}
    finally{d.inert=false;d.oncancel=null;}
  };
}

async function transfer(url, options={}){
  const res=await fetch('/api/themes/'+url,{...options,headers:{'X-ScreenDash':'1'}});
  if(!res.ok)throw new Error((await res.json().catch(()=>({}))).error||'主题包传输失败');
  return res;
}
export async function importTheme(file){
  if(!file.size||file.size>200*1024*1024)throw new Error('请选择不超过 200 MB 的主题 ZIP 包');
  return (await transfer('import',{method:'POST',body:file})).json();
}
export async function exportTheme(theme,toast){
  if(typeof window.pywebview?.api?.save_theme==='function'){
    const result=await window.pywebview.api.save_theme(theme.id);
    if(result?.cancelled)return;
    if(!result?.ok)throw new Error(result?.error||'导出失败');
    toast('主题已保存：'+result.name,'ok');return;
  }
  const res=await transfer('export?id='+encodeURIComponent(theme.id));
  const a=document.createElement('a');a.href=URL.createObjectURL(await res.blob());
  a.download=`ScreenDash-${theme.name.replace(/[\\/:*?"<>|]/g,'_')}.zip`;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);toast('主题包已生成，请在下载位置确认文件');
}
