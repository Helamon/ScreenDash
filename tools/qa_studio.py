"""ScreenDash 2.0 offline UI acceptance: headless Edge, disposable data, no USB or native bridge."""
from pathlib import Path
import sys, time, json, subprocess, tempfile, shutil, contextlib, urllib.request
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from qa_check_editor import cdp, js, shot, websocket, EDGE
from editor_server import EditorService, start_editor, PageStore, AssetStore


def run(out):
    out.mkdir(parents=True,exist_ok=True)
    base=Path(tempfile.mkdtemp(dir=out)); profile=base/'profile'
    ps=PageStore(base/'test.json'); store=AssetStore(base/'assets')
    status=dict(screens=[],running=False)
    svc=EditorService(ps,store=store,status_provider=lambda:status,screens_provider=lambda:status['screens'])
    serv,_=start_editor(svc,port=0,open_browser=False)
    url=f'http://127.0.0.1:{serv.server_port}/'
    edge=subprocess.Popen([str(EDGE),'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',f'--user-data-dir={profile}','--remote-debugging-port=0','--disable-background-networking',url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            if (profile/'DevToolsActivePort').exists():break
            time.sleep(.1)
        port=(profile/'DevToolsActivePort').read_text().splitlines()[0];dbg='http://127.0.0.1:'+port
        tabs=json.load(urllib.request.urlopen(dbg+'/json/list'));ws=websocket.create_connection(next(t for t in tabs if t.get('type')=='page' and url in t['url'])['webSocketDebuggerUrl'],timeout=10,suppress_origin=True)
        def J(s):
            x=js(ws,s)
            if isinstance(x,dict) and '__error__' in x:raise RuntimeError(str(x))
            return x
        def wait(expr):
            for _ in range(90):
                try:
                    if J(expr):return
                except RuntimeError:
                    pass  # A reload briefly replaces the JavaScript execution context.
                time.sleep(.07)
            raise AssertionError(expr+' '+str(J('document.body.innerText.slice(0,500)')))
        def size(w,h):
            cdp(ws,'Emulation.setDeviceMetricsOverride',dict(width=w,height=h,deviceScaleFactor=1,mobile=False));time.sleep(.25)
        def snap(name):
            time.sleep(.35);shot(ws,out/(name+'.png'))
        def click(sel):
            wait(f'document.querySelector({json.dumps(sel)})!=null && !document.querySelector({json.dumps(sel)}).closest("[inert]")')
            J(f'document.querySelector({json.dumps(sel)}).click()')
        def change(sel,v):J(f'((e)=>{{e.value={json.dumps(v)};e.dispatchEvent(new Event("change",{{bubbles:true}}))}})(document.querySelector({json.dumps(sel)}))')
        def key(k,mod=0):
            for typ in ['rawKeyDown','keyUp']:cdp(ws,'Input.dispatchKeyEvent',{'type':typ,'key':k,'modifiers':mod,'windowsVirtualKeyCode':ord(k.upper()) if len(k)==1 else 46})
        # CI runners can request reduced motion. Exercise the normal-motion path
        # explicitly, including the first render that chooses whether to autoplay.
        cdp(ws,'Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'no-preference'}]})
        cdp(ws,'Page.reload',{'ignoreCache':True})
        size(1500,950);wait('document.documentElement.dataset.editorReady===\'1\'');J('window.problems=[];onerror=(m)=>problems.push(m);onunhandledrejection=e=>problems.push(e.reason.message)');snap('home')
        print('videos',J('Array.from(document.querySelectorAll("video"),v=>[v.readyState,v.currentTime,v.videoWidth,v.error?.message])'),flush=True)
        before=ps.archive()
        assert J('document.querySelectorAll("[data-theme-id]").length')==13
        wait('Array.from(document.querySelectorAll(".s-tile img")).every(i=>i.naturalWidth===960)')
        click('[data-filter="像素"]');assert J('document.querySelectorAll(".s-tile").length')==3
        click('[data-act=prev]');assert J('document.querySelector(".selected [data-theme-id]").dataset.themeId')=='byte'
        click('[data-act=next]');click('[data-filter="全部"]')
        for theme in svc.bootstrap()['collection']:
            if theme=='nocturne':continue
            click(f'[data-theme-id={theme}]')
            wait('document.querySelectorAll("video").length===2 && Array.from(document.querySelectorAll("video")).every(v=>v.readyState>=2 && v.currentTime>0 && !v.error)')
        assert ps.archive()==before
        print('12 animated pairs playing in Edge, browsing did not publish')
        click('[data-theme-id=mocha]')
        for w,h in [(1920,1080),(1366,768),(1080,700)]:
            size(w,h);snap('home'+str(w));boxes=J('Array.from(document.querySelectorAll(".s-header,.s-scroll,.s-controls,.s-actions"),e=>[e.className,e.clientWidth,e.scrollWidth,e.clientHeight,e.scrollHeight])');print(w,boxes)
            assert all(e[1] >= e[2] for e in boxes), (w, boxes)
        click('[data-act=mode]');click('[data-theme-id=vermilion]');snap('light');click('[data-act=mode]')
        click('[data-theme-id=horizon]');click('.s-caption [data-fav]');click('[data-clock]');snap('clock');click('[data-act=cinema]');snap('cinema');click('[data-rotate]');snap('rotation');click('.s-cinema [data-close]')
        click('[data-act=publish]');wait('!!document.querySelector(".s-monitor")');snap('published');assert len(ps.pages)==4
        before=ps.archive();click('[data-act=color]');snap('color')
        for choice in ('vivid','original','clear'):
            click(f'[data-color={choice}]');wait(f'document.querySelector("[data-color={choice}]").ariaPressed==="true"')
            assert svc.panel_color.profile==choice and ps.archive()==before
        click('.s-color [data-close]')
        clock=ps.export()['livePages']['square']['widgets'][0]['props']
        assert clock['bind']=='time' and clock['format']=='%H:%M'
        click('[data-restore=square]');click('.s-ask button.s-primary');wait('!document.querySelector(".s-ask")&&!document.querySelector("#studio").inert');assert ps.export()['livePages']['square']['id']=='page_square'
        click('[data-nav=works]');wait('document.querySelectorAll("[data-work]").length===4 && Array.from(document.querySelectorAll("[data-work]")).every(i=>i.naturalWidth>0)');snap('works')
        click('[data-nav=explore]');click('[data-clock]');click('[data-theme-id=silk]');click('[data-target=tall]');click('[data-act=remix]');wait('!document.body.classList.contains("in-studio")');snap('editor');assert len(ps.pages)==5
        click('#open-media');snap('frame');click('[data-add]');click('[data-thermal]');J('let sl=document.querySelector("[data-key=zoom]");sl.value=1.5;sl.dispatchEvent(new Event("input"))');click('[data-done]');click('#btn-save');time.sleep(.65)
        assert ps.get_current().background['zoom']==1.5 and ps.get_current().background['reactive']=='cpu.temp' and ps.get_current().background['playlist']
        click('[data-type=text]');change('#widget-props select:has(option[value="cpu.load"])','none');J('document.querySelector("#widget-props input[type=text]").select()');cdp(ws,'Input.insertText',{'text':'深夜模式'});key('s',2);time.sleep(.6);snap('text');assert ps.get_current().widgets[-1].props['text']=='深夜模式',ps.get_current().widgets[-1]
        assert ps.export()['livePages']['tall']['id']!=ps.current_id
        # Switching bindings must also switch units and value/time formats, without changing the live page.
        binding='#widget-props select:has(option[value="cpu.load"])'
        change(binding,'time');assert J('document.querySelector("#widget-props input[type=text]").value')=='%H:%M'
        change(binding,'gpu.power');key('s',2);wait('!document.getElementById("btn-save").disabled');p=ps.get_current().widgets[-1].props
        assert p['format']=='{:.0f}' and p['unit']=='W',p
        change(binding,'none');click('[data-type=bar]');change(binding,'cpu.freq');key('s',2);wait('!document.getElementById("btn-save").disabled')
        assert ps.get_current().widgets[-1].props['max']==6500
        click('#btn-undo');click('#btn-undo')
        change('#page-props select:has(option[value="纯色"])','纯色');key('s',2);wait('!document.getElementById("btn-save").disabled')
        assert ps.get_current().background['type']=='纯色' and not ps.get_current().background['playlist']
        click('#btn-undo');key('s',2);wait('!document.getElementById("btn-save").disabled')
        assert ps.get_current().background['playlist'] and ps.get_current().widgets[-1].props['text']=='深夜模式'
        click('#open-studio');click('[data-nav=gallery]');snap('gallery');source=base/'测试.png';Image.new('RGB',(800,200),'#7529aa').save(source)
        dom=cdp(ws,'DOM.getDocument');node=cdp(ws,'DOM.querySelector',{'nodeId':dom['root']['nodeId'],'selector':'#s-files'});cdp(ws,'DOM.setFileInputFiles',{'nodeId':node['nodeId'],'files':[str(source),str(ROOT/'src/web/collection/horizon-tall.mp4')]});wait('document.querySelectorAll(".s-card").length===2');snap('uploaded')
        initial = ps.export()['livePages']
        click('[data-use$=".mp4"]');click('[data-duo]');click('.s-duo [data-clock]')
        J('let dx=document.querySelector(".s-duo [data-key=panX]");dx.value=.25;dx.dispatchEvent(new Event("input"))')
        wait('Array.from(document.querySelectorAll(".duo-shot img")).every(i=>i.naturalWidth>0)');snap('duo')
        click('.s-duo [data-save]');wait('!!document.querySelector("[data-act=mix]")');assert ps.export()['livePages']==initial
        assert len(ps.pages)==7 and ps.get_current().background['panX']==.25
        click('[data-act=mix]');snap('mix');click('.s-duo [data-publish]');wait('document.querySelectorAll("[data-live]").length===2 && Array.from(document.querySelectorAll("[data-live]")).every(i=>i.naturalWidth>0)');snap('mine')
        assert len(ps.pages)==7 and all('horizon-tall' in p['background']['path'] for p in ps.export()['livePages'].values())
        click('[data-restore=all]');click('.s-ask button.s-primary');wait('!document.querySelector(".s-ask")&&!document.querySelector("#studio").inert');assert ps.export()['livePages']==initial
        click('[data-nav=gallery]');click('[data-use]');click('[data-use-slot=square]');wait('!!document.querySelector(".s-frame")');snap('frame2');click('.s-frame [data-close]');click('#open-studio');click('[data-nav=explore]');click('[data-theme-id=nocturne]');size(1366,768);snap('nocturne');click('[data-act=settings]');snap('settings');click('#btn-settings-close')
        # Personal themes have their own snapshots. Nothing below should publish until explicit apply.
        def ready():wait('!document.querySelector("dialog[open]") && !document.querySelector("#studio").inert')
        def confirm():click('.s-ask button.s-primary');ready()
        before=ps.archive();size(1080,700);click('[data-nav=devices]');click('[data-act=new-theme]')
        change('.s-theme-form input[name=name]','深海引力');change('input[name=category]','宇宙');change('input[name=description]','水母在光环下缓慢起伏，时间落在远处。')
        wait('Array.from(document.querySelectorAll(".s-theme-form img")).every(i=>i.naturalWidth>0)');snap('create-theme')
        click('[data-save-theme]');ready();wait('document.querySelectorAll("[data-mini]").length===2 && Array.from(document.querySelectorAll("[data-mini],.s-panel img")).every(i=>i.naturalWidth>0)')
        saved=svc.themes.read()['personalThemes'][0];assert saved['name']=='深海引力' and all(saved['pages'][k]['background']==initial[k]['background'] for k in initial)
        snap('personal');click('.s-caption [data-fav]');ready();click('[data-filter="收藏"]');assert J('document.querySelectorAll(".s-tile").length')==2
        click('[data-filter="宇宙"]');click('[data-act=edit-theme]');change('.s-theme-form input[name=name]','海 <&> 星');click('[data-save-theme]');ready()
        assert J('document.querySelector(".s-caption h1").textContent')=='海 <&> 星';assert ps.archive()==before
        click('[data-act=delete-theme]');click('.s-ask [data-close]');ready();assert not svc.themes.read()['personalThemes'][0]['deleted']
        click('[data-act=delete-theme]');confirm();assert svc.themes.read()['personalThemes'][0]['deleted']
        click('[data-filter="回收站"]');click('[data-act=restore-theme]');ready();assert not svc.themes.read()['personalThemes'][0]['deleted']
        click('[data-filter="全部"]');click('[data-theme-id=tide]');click('[data-act=delete-theme]');confirm();assert J('!document.querySelector("[data-theme-id=tide]")')
        click('[data-filter="回收站"]');click('[data-act=restore-theme]');ready();assert not svc.themes.read()['hiddenThemes']
        click('[data-nav=works]');click('[data-act=mix]');click('[data-make-theme]');change('.s-theme-form input[name=name]','自由配对');click('[data-save-theme]');ready()
        assert ps.archive()==before and len(svc.themes.read()['personalThemes'])==2
        theme=svc.themes.read()['personalThemes'][0];zipfile=base/'分享.zip';zipfile.write_bytes(svc.export_theme(theme['id']))
        dom=cdp(ws,'DOM.getDocument');node=cdp(ws,'DOM.querySelector',{'nodeId':dom['root']['nodeId'],'selector':'#s-theme-file'});cdp(ws,'DOM.setFileInputFiles',{'nodeId':node['nodeId'],'files':[str(zipfile)]})
        wait('document.querySelectorAll(".s-tile").length===3');ready();assert ps.archive()==before
        click('[data-act=delete-theme]');confirm();click('[data-filter="回收站"]');click('[data-act=purge-theme]');confirm();assert len(svc.themes.read()['personalThemes'])==2
        click('[data-nav=works]');click('[data-work-action=delete]');confirm();assert len(ps.pages)==7 and ps.export()['livePages']==initial
        click('[data-filter="回收站"]');click('[data-work-action=restore-work]');ready();assert len(ps.pages)==8
        click('[data-work-action=delete]');confirm();click('[data-filter="回收站"]');click('[data-work-action=purge-work]');confirm();assert not ps.export()['deletedWorks']
        assert ps.export()['livePages']==initial and ps.revision==before['revision']
        click('[data-nav=explore]');click('[data-filter="我的主题"]');click('[data-target=all]')
        chosen=J('document.querySelector(".selected [data-theme-id]").dataset.themeId')
        expected=next(t for t in svc.themes.read()['personalThemes'] if t['id']==chosen)
        click('[data-act=publish]')
        # The DOM can be briefly ready before the POST response reaches the store.
        # Observe the durable revision itself instead of assuming click+repaint == commit.
        for _ in range(120):
            if ps.revision!=before['revision']:break
            time.sleep(.07)
        ready()
        actual=ps.export()
        assert ps.revision==before['revision']+1 and all(actual['livePages'][k]['background']==expected['pages'][k]['background'] for k in initial), (
            chosen,before['revision'],actual['revision'],
            {k:(actual['livePages'][k]['background'],expected['pages'][k]['background']) for k in initial if actual['livePages'][k]['background']!=expected['pages'][k]['background']})
        assert not J('problems'),J('problems');print('E2E PASS: theme create/edit/favorite/restore/import/purge, work delete/restore/purge, independent pair publish',len(ps.pages),'works; temp state only.')
        ws.close()
    finally:
        if edge.poll() is None:edge.terminate();edge.wait(8)
        serv.shutdown();serv.server_close();store.close()
        if base.parent.resolve()==out.resolve() and base.name.startswith('tmp'):shutil.rmtree(base,ignore_errors=True)


if __name__=='__main__':
    path=ROOT/'.tmp/v2/qa';path.mkdir(exist_ok=True,parents=True)
    try:
        with (path/'log.txt').open('w',encoding='utf8') as log,contextlib.redirect_stderr(log):run(path)
    except Exception:
        import traceback
        traceback.print_exc()
        raise
