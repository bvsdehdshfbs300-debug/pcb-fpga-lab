"""Run after starting lab.py. Optional UI QA dependency: pip install playwright."""
import argparse
import json
import math
import os
import platform
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(url, dest, channel):
    dest.mkdir(parents=True, exist_ok=True)
    report = {"environment": platform.platform(), "url": url, "tests": [], "page_errors": []}
    sessions = set()
    with sync_playwright() as pw:
        options = {"headless": True, "args": ["--enable-unsafe-swiftshader"]}
        if channel:
            options["channel"] = channel
        browser = pw.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            def track(response):
                if response.url.rstrip('/').endswith('/api/sessions') and response.request.method=='POST' and response.ok:
                    sessions.add(response.json()['id'])
            page.on('response',track)
            errors = report["page_errors"]
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(12000)
            start = perf_counter()
            page.goto(url)
            wait = page.wait_for_function
            wait("document.querySelector('#live').textContent==='运行中'", timeout=120000)
            report["page_to_running_ms"] = round((perf_counter() - start) * 1000, 1)
            wait("document.querySelector('#viewmode').textContent==='俯视'")
            report["initial_glb_ready_ms"] = round(page.evaluate("performance.getEntriesByName('pcb-model-ready')[0].startTime"),1)
            page.locator("#play").click()
            page.locator("#reset").click()
            wait("document.querySelector('#stage-time').textContent==='t = 0 tick'")
            assert page.locator("#about").inner_text().split() == ["嘉立创", "×", "地瓜丸"]
            assert page.locator("#about img").evaluate_all("imgs => imgs.every(i => i.complete && i.naturalWidth > 0)")
            page.locator("#about").click()
            assert page.locator("dialog a.about-link").get_attribute("href") == "https://dgwfpga.cn/"
            page.locator("dialog .modal-head button").click()
            page.locator("#archive-open").click()
            assert page.locator("dialog input[type=file]").get_attribute("accept") == ".zip"
            page.locator("dialog .modal-head button").click()
            page.locator("#revision-diff").click()
            uploads = page.locator("dialog .revision-file input")
            board_dir = ROOT / "examples/boards"
            uploads.nth(0).set_input_files(board_dir / "A.board.zip")
            uploads.nth(1).set_input_files(board_dir / "B.board.zip")
            page.get_by_text("2 个网络发生变化", exact=True).wait_for()
            diff = page.locator("dialog details").filter(has_text="LED_OUT")
            diff.locator("summary").click()
            assert "移出 R1.1" in diff.inner_text() and "接入 R2.1" in diff.inner_text()
            wait("Array.from(document.querySelectorAll('.revision-diff pre')).length===2 && Array.from(document.querySelectorAll('.revision-diff pre')).every(e=>e.textContent.includes('*SIGNAL* LED_OUT'))")
            assert 'R1.1' in diff.locator("pre").first.inner_text() and 'R2.1' in diff.locator("pre").last.inner_text()
            page.screenshot(path=dest/'revision-diff.png')
            uploads.nth(1).set_input_files(board_dir / "A.board.zip")
            page.get_by_text("两版网络与引脚连接相同", exact=True).wait_for()
            uploads.nth(1).set_input_files(board_dir / "errors/missing-network.board.zip")
            wait("document.querySelectorAll('.revision-file small')[1].textContent.includes('LED_OUT_MISSING')")
            assert page.locator("dialog .revision-diff details").count() == 0
            page.locator("dialog .modal-head button").click()
            report["tests"].append("双品牌图标、存档入口、用户板卡修订对比、原始引脚定位、相同版本与坏包校验通过")
            page.evaluate("""() => {
              window.timing = []; let started, goal;
              const d=document.querySelector('.hotspot[title="D1"]');
              function begin(e){if(e.target.closest('.hotspot')?.title==='SW1'){started=performance.now();goal=e.type==='pointerdown'?'1':'0'}}
              document.addEventListener('pointerdown',begin,true);
              document.addEventListener('pointerup',begin,true);
              new MutationObserver(()=>{if(started!=null && d.dataset.level===goal){
                const from=started;started=null;requestAnimationFrame(()=>requestAnimationFrame(()=>window.timing.push(performance.now()-from)));
              }}).observe(d,{attributes:true,attributeFilter:['data-level']});
            }""")
            sw = page.locator('.hotspot[title="SW1"]').bounding_box()
            page.mouse.move(sw["x"] + sw["width"]/2, sw["y"] + sw["height"]/2)
            # 30 input transitions following two warm-up transitions. Time includes a paint opportunity.
            for i in range(32):
                if i % 2 == 0:
                    page.mouse.down()
                else:
                    page.mouse.up()
                wait("i=>window.timing.length>i", arg=i)
            times = page.evaluate("window.timing.slice(2)")
            ordered = sorted(times)
            report.update(browser=browser.version, input_samples_ms=[round(t,1) for t in times],
                          input_p50_ms=round(median(ordered),1), input_p95_ms=round(ordered[math.ceil(.95*len(ordered))-1],1),
                          latency_method="真实板上 SW1 pointerdown/up 至 D1 由 RTL 采样更新且经过两次 requestAnimationFrame；本地 Chrome headless")
            page.mouse.down()
            wait("document.querySelector('.hotspot[title=D1]').dataset.level==='1'")
            page.screenshot(path=dest/"workbench.png")
            page.mouse.up()
            wait("document.querySelector('.hotspot[title=D1]').dataset.level==='0'")
            report["tests"].append("A 版真实鼠标按放驱动 D1，30 次连续转换")
            page.locator('#compare').click()
            wait("document.querySelectorAll('.compare-card').length===2",timeout=120000)
            assert page.locator('.compare-card').first.locator('.d1.lit').count()==1
            assert page.locator('.compare-card').last.locator('.d2.lit').count()==1
            page.screenshot(path=dest/'comparison.png')
            page.locator('dialog .compare-sheet summary').click()
            assert page.locator('.cmp-ok').count()==6
            page.locator('dialog .modal-head button').click()
            report["tests"].append("同一采样显示 A·D1 与 B·D2，对照六项一致")

            page.get_by_role("button",name="B",exact=True).click()
            wait("document.querySelector('#model-rev').textContent==='REV B' && !document.querySelector('#play').disabled")
            wait("document.querySelector('#notice').textContent.includes('D2')")
            wait("document.querySelector('#viewmode').textContent==='俯视'")
            sw = page.locator('.hotspot[title=SW1]').bounding_box()
            page.locator('#part-list').select_option('D2')
            assert "LED_OUT" in page.locator("#inspection").inner_text()
            page.locator('#inspection .source-link').first.click()
            wait("document.querySelectorAll('.source-line.match').length>0")
            raw = page.locator('.source-lines').inner_text()
            assert 'LED_OUT' in raw and 'D2' in raw, raw
            page.locator('dialog .modal-head button').click()
            page.locator('#inspection .source-link').last.click()
            wait("document.querySelectorAll('.source-line.match').length>0")
            assert 'D2' in page.locator('.source-lines').inner_text()
            page.locator('dialog .modal-head button').click()
            page.mouse.move(sw["x"] + sw["width"]/2, sw["y"] + sw["height"]/2)
            page.mouse.down()
            wait("document.querySelector('.hotspot[title=D2]').dataset.level==='1'")
            assert page.locator('.hotspot[title="D1"]').get_attribute('data-level') == '0'
            page.mouse.up()
            wait("document.querySelector('.hotspot[title=D2]').dataset.level==='0'")
            page.locator('#part-list').select_option('D2')
            assert 'led_o' in page.locator('#signal-names .active').inner_text()
            page.locator('#signal-names button').filter(has_text='key_i').click()
            assert page.locator('#part-list').input_value() == 'SW1'
            page.locator('#plot').focus();page.keyboard.press('Home')
            wait("document.querySelector('#stage-time').textContent==='t = 0 tick'")
            assert page.locator('#step').is_disabled()
            page.locator('#branch').click()
            wait("document.querySelector('#notice').textContent.includes('新会话')")
            assert page.locator('#stage-time').inner_text() == 't = 0 tick'
            report["tests"].append("B 版承接 A 的轨迹，D2 驱动通过；波形双向选择与历史分支通过")
            page.locator('#design').select_option('counter')
            wait("document.querySelector('#live').textContent==='运行中'")
            page.locator('#play').click()
            page.get_by_role('button',name='注入按键抖动').click()
            wait("document.querySelector('.hotspot[title=DS1]').dataset.level==='6' && document.querySelector('.hotspot[title=SW1]').dataset.level==='0'")
            page.locator('#part-list').select_option('DS1')
            page.screenshot(path=dest/'counter.png')
            page.locator('#replay').click()
            wait("document.querySelector('#notice').textContent.includes('重播完成')")
            page.locator('#export').click()
            link=page.get_by_role('link',name='运行记录 JSON').get_attribute('href')
            record=page.request.get(url.rstrip('/')+link).json()
            record_file=dest/'counter-run.json'
            record_file.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
            page.locator('dialog input[type=file]').set_input_files(record_file)
            wait("!document.querySelector('#modal').open")
            assert 'SHA-256' in page.locator('#notice').inner_text()
            report["tests"].append("消抖计数、七段译码、重播和 JSON 载入通过")
            page.locator('#import').click()
            upload=page.locator('dialog input[type=file]')
            upload.set_input_files({"name":"damaged.zip","mimeType":"application/zip","buffer":b"not a ZIP"})
            wait("document.querySelector('#config-error').textContent.length && !document.querySelector('#config-error').textContent.includes('正在')")
            assert page.locator('#apply').is_disabled()
            assert not page.locator('#package-info').inner_text()
            upload.set_input_files(ROOT/'examples/boards/A.board.zip')
            wait("document.querySelector('#package-info h3') && !document.querySelector('#apply').disabled")
            page.locator('[data-port=led_o]').fill('MISSING_NET')
            page.locator('#apply').click()
            wait("document.querySelector('#config-error').textContent.includes('MISSING_NET')")
            page.locator('[data-port=led_o]').fill('LED_OUT')
            page.locator('#apply').click()
            wait("!document.querySelector('#modal').open && document.querySelector('#model-rev').textContent==='REV A'",timeout=120000)
            report["tests"].append("坏 ZIP 拒绝、有效 ZIP 预览、丢失网络诊断和重新绑定通过")
            page.locator('#settings').click()
            page.locator('#rtl-details summary').click()
            wait("!document.querySelector('#apply').disabled && !document.querySelector('#rtl').readOnly")
            plain = page.locator('#rtl').input_value()
            page.locator('#rtl').fill('module top( input ; endmodule')
            page.locator('#apply').click()
            wait("document.querySelector('#config-error').textContent && !document.querySelector('#apply').disabled",timeout=120000)
            assert page.locator('#modal').evaluate("el=>el.open")
            page.locator('#rtl').fill(plain)
            page.locator('#apply').click()
            wait("!document.querySelector('#modal').open",timeout=120000)
            page.locator('#play').click()
            page.locator('#export').click()
            session = page.get_by_role('link',name='运行记录 JSON').get_attribute('href').rsplit('/',1)[0]
            page.locator('dialog .modal-head button').click()
            # Drive the real model to a full history window before timing the next GUI event.
            for _ in range(8):
                answer=page.request.post(url.rstrip('/')+session+'/step',data={'cycles':256,'inputs':{}})
                assert answer.ok, answer.text()
            page.locator('#step').click()
            wait("document.querySelector('#samples').textContent.startsWith('4096')")
            page.evaluate('''() => {
              window.longTiming=[];let t,goal;const d=document.querySelector('.hotspot[title=SW1]');
              for(const type of ['pointerdown','pointerup'])document.addEventListener(type,e=>{if(e.target.closest('.hotspot')?.title==='SW1'){t=performance.now();goal=type==='pointerdown'?'1':'0'}},true);
              new MutationObserver(()=>{if(t!=null&&d.dataset.level===goal){const from=t;t=null;requestAnimationFrame(()=>requestAnimationFrame(()=>window.longTiming.push(performance.now()-from)))}}).observe(d,{attributes:true,attributeFilter:['data-level']});
            }''')
            sw = page.locator('.hotspot[title=SW1]').bounding_box()
            page.mouse.move(sw['x']+sw['width']/2,sw['y']+sw['height']/2)
            for i in range(30):
                (page.mouse.down if i%2==0 else page.mouse.up)()
                wait("i=>window.longTiming.length>i", arg=i)
            long=sorted(page.evaluate('window.longTiming'))
            report['full_window_samples'] = 4096
            report['full_window_input_p95_ms'] = round(long[math.ceil(len(long)*.95)-1],1)
            report['full_window_latency_method'] = '4096 点窗口；真实鼠标 30 次，观测 SW1 输入由会话确认后经过两次 rAF'
            # Measure callback cadence during a real orbit drag, not an unconstrained idle loop.
            stage=page.locator('#stage').bounding_box();x=stage['x']+stage['width']*.18;y=stage['y']+stage['height']*.48
            page.mouse.move(x,y);page.mouse.down()
            page.evaluate('''() => {window.frameTimes=[];window.trackFrames=true;
              function measure(t){window.frameTimes.push(t);if(window.trackFrames)requestAnimationFrame(measure)}
              requestAnimationFrame(measure)}''')
            page.mouse.move(x+stage['width']*.22,y+12,steps=65)
            page.mouse.up()
            times=page.evaluate('() => {window.trackFrames=false;return window.frameTimes}')
            assert len(times)>15, times
            report['orbit_raf_fps'] = round(1000*(len(times)-1)/(times[-1]-times[0]),1)
            report['orbit_raf_frames'] = len(times)
            report['orbit_fps_method'] = 'Chrome headless 1440×900；真实拖动中 requestAnimationFrame 平均回调速率'
            page.locator('#fit').click()
            assert page.request.delete(url.rstrip('/')+session).ok
            page.locator('#step').click()
            page.get_by_role('button',name='重新连接并重播').click()
            wait("document.querySelector('#notice').textContent.includes('会话已恢复')",timeout=120000)
            report['tests'].append('无效 RTL 编译后可恢复、4096 点窗口、旋转、会话断开后重播并校验')

            # Archive a user's edited design and port mapping and restore it after switching revisions.
            page.locator('#settings').click()
            page.locator('#config-design').select_option('logic')
            page.locator('#rtl-details summary').click()
            wait("document.querySelector('#rtl').value.includes('assign led_o = key_i;') && !document.querySelector('#rtl').readOnly")
            custom = page.locator('#rtl').input_value().replace('assign led_o = key_i;','assign led_o = ~key_i;')
            page.locator('#rtl').fill(custom)
            page.locator('[data-port=led_o]').fill('LED_SPARE')
            page.locator('[data-port=spare_o]').fill('LED_OUT')
            page.locator('#apply').click()
            wait("!document.querySelector('#modal').open",timeout=120000)
            page.locator('#play').click()
            page.locator('#step').click()
            wait("!document.querySelector('#stage-time').textContent.endsWith('= 0 tick')")
            page.locator('#export').click()
            def read_open_record():
                link=page.get_by_role('link',name='运行记录 JSON').get_attribute('href')
                return page.request.get(url.rstrip('/')+link).json()
            saved = read_open_record()
            with tempfile.TemporaryDirectory(prefix='pcb-qa-archive-') as scratch:
                with page.expect_download() as event:
                    page.get_by_role('link',name='保存完整存档 ZIP').click()
                archive=Path(scratch)/'edited.fpga-lab.zip'
                event.value.save_as(archive)
                assert archive.stat().st_size>0
                page.locator('dialog .modal-head button').click()
                page.get_by_role('button',name='B',exact=True).click()
                wait("document.querySelector('#model-rev').textContent==='REV B' && !document.querySelector('#export').disabled")
                page.locator('#export').click()
                assert read_open_record()['board_hash'] != saved['board_hash']
                page.locator('dialog input[type=file]').set_input_files(archive)
                wait("!!document.querySelector('.restore-preview pre')")
                assert page.locator('.restore-preview pre').text_content() == custom
                assert page.locator('#model-rev').inner_text()=='REV B'
                page.get_by_role('button',name='运行此存档并核对波形').click()
                wait("!document.querySelector('#modal').open && document.querySelector('#notice').textContent.includes('SHA-256')",timeout=120000)
            assert page.locator('#model-rev').inner_text()=='REV A'
            page.locator('#export').click()
            recovered=read_open_record()
            assert recovered['run_id']!=saved['run_id']
            for key in ['board_hash','rtl_hash','bindings_hash','trace_sha256','events','tick']:
                assert recovered[key]==saved[key],key
            report['archive_restore']={key:recovered[key] for key in ('board_hash','rtl_hash','bindings_hash','trace_sha256')}
            report['archive_restore'].update(before_run=saved['run_id'],restored_run=recovered['run_id'])
            page.locator('dialog .modal-head button').click()
            report['tests'].append('自定义 RTL 和端口映射完整 ZIP：下载、切 B、预览、还原 A，运行 ID 已更新且四项哈希一致')
            page.set_viewport_size({"width":390,"height":844})
            page.reload()
            wait("document.querySelector('#live').textContent==='运行中'",timeout=120000)
            wait("document.querySelector('#viewmode').textContent==='俯视'")
            assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
            assert not page.locator('#inspection').is_visible()
            page.locator('.hotspot[title=D1]').click()
            assert page.locator('#inspection').is_visible()
            page.screenshot(path=dest/'mobile.png',full_page=True)
            report["tests"].append("390px 手机视口无横向溢出，点选器件展开检查器")
            page.locator('#viewmode').click()
            assert page.locator('#board-host canvas').last.is_visible()
            report["tests"].append("二维坐标视图通过")
            assert not errors, errors
        finally:
            if 'page' in locals():
                for handle in sessions:
                    try: page.request.delete(url.rstrip('/')+'/api/sessions/'+handle)
                    except Exception: pass
            browser.close()
    (dest/'browser-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",default="http://127.0.0.1:8765")
    p.add_argument("--out",type=Path,default=ROOT/"docs/evidence")
    p.add_argument("--channel",default=os.getenv("PCB_LAB_BROWSER","chrome"),help="chrome、msedge 或空字符串（Playwright Chromium）")
    args=p.parse_args();check(args.url,args.out,args.channel)
