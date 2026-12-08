"""Capture real browser actions after the official A/B exports have passed E1.

Requires Playwright Chrome and ffmpeg with libass. The optional EDA still must be an
actual capture from the same accepted revision. Audio is intentionally omitted.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT, BAND = 1360, 840, 76


def stamp(value):
    cs = max(0, round(value * 100))
    return f"{cs//360000}:{cs//6000%60:02d}:{cs//100%60:02d}.{cs%100:02d}"


def subtitle_file(directory, blocks, offset):
    path = directory / "captions.ass"
    section = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT+BAND}
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Microsoft YaHei,23,&H00E8F2E3,&H00FFFFFF,&H001B2A22,&H001B2A22,0,0,0,0,100,100,0,0,1,0,0,2,24,24,23,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    for start, end, text in blocks:
        section += f"Dialogue: 0,{stamp(start-offset)},{stamp(end-offset)},Main,,0,0,0,,{text}\n"
    path.write_text(section,encoding="utf-8-sig")


def record(url, target, still, schematic):
    if not shutil.which("ffmpeg"):
        raise SystemExit("需要 PATH 中的 ffmpeg")
    target.parent.mkdir(parents=True,exist_ok=True)
    captions = []
    with tempfile.TemporaryDirectory(prefix="pcb-demo-") as scratch, sync_playwright() as pw:
        work = Path(scratch)
        browser = pw.chromium.launch(channel="chrome",headless=True,args=["--enable-unsafe-swiftshader"])
        ctx = browser.new_context(viewport={"width":WIDTH,"height":HEIGHT}, device_scale_factor=1,
                                  record_video_dir=work,record_video_size={"width":WIDTH,"height":HEIGHT})
        start=time.monotonic()
        page=ctx.new_page()
        video=page.video
        wait=page.wait_for_function
        sessions=set()
        def track(response):
            if response.url.rstrip('/').endswith('/api/sessions') and response.request.method=='POST' and response.ok:
                sessions.add(response.json()['id'])
        page.on('response',track)
        def caption(text):
            now=time.monotonic()-start
            if captions:
                captions[-1][1]=now
            captions.append([now,now,text])
        def hold(seconds):
            page.wait_for_timeout(seconds*1000)
        def focus(ref):
            page.locator('#part-list').select_option(ref)
        def press():
            sw=page.locator('.hotspot[title=SW1]').bounding_box()
            page.mouse.move(sw['x']+sw['width']/2,sw['y']+sw['height']/2)
            page.mouse.down()
        def popup_close():
            page.locator('dialog .modal-head button').click()
        try:
            if schematic:
                page.goto(schematic.resolve().as_uri())
                caption('原理图来自嘉立创专业版的原生导出：按键接入 KEY_IN，LED_OUT 经限流电阻连接到 D1。')
                hold(5)
            if still:
                page.goto(still.resolve().as_uri())
                caption('A 版 PCB 来自嘉立创专业版编辑器画布，以下实验使用同一工程修订导出的板卡包。')
                hold(5)
            page.goto(url)
            wait("document.querySelector('#live').textContent==='运行中'",timeout=120000)
            wait("document.querySelector('#viewmode').textContent==='俯视'")
            source=page.request.get(url.rstrip('/')+'/api/boards/A').json()['manifest']['source']
            if '夹具' in str(source) or 'fixture' in str(source).lower():
                raise RuntimeError("E1 尚未通过：当前服务仍在展示参考夹具")
            caption('A 版：按住板上的 SW1，Verilator 的 led_o 变高，D1 点亮。')
            hold(1);press()
            wait("document.querySelector('.hotspot[title=D1]').dataset.level==='1'")
            hold(4);page.mouse.up();hold(1)
            page.get_by_role('button',name='B',exact=True).click()
            wait("document.querySelector('#model-rev').textContent==='REV B' && !document.querySelector('#play').disabled")
            wait("document.querySelector('#viewmode').textContent==='俯视'")
            caption('B 版保留同一份 RTL 与输入记录；按下同一个 SW1，现在亮的是 D2。')
            hold(1);press();wait("document.querySelector('.hotspot[title=D2]').dataset.level==='1'")
            hold(4);page.mouse.up();focus('D2');hold(1)
            page.locator('#revision-diff').click()
            upload = page.locator('dialog .revision-file input')
            upload.nth(0).set_input_files(ROOT / 'examples/boards/A.board.zip')
            upload.nth(1).set_input_files(ROOT / 'examples/boards/B.board.zip')
            row = page.locator('.revision-diff details').filter(has_text='LED_OUT')
            row.locator('summary').click()
            wait("document.querySelectorAll('.revision-diff pre').length===2 && Array.from(document.querySelectorAll('.revision-diff pre')).every(p=>p.textContent.includes('LED_OUT'))")
            caption('修订对比逐个检查网络。LED_OUT 从 R1.1 换到 R2.1，两版网表的原始行就在下方。')
            hold(6);popup_close()
            page.locator('#compare').click()
            wait("document.querySelectorAll('.compare-card').length===2",timeout=120000)
            caption('同一个采样时刻，A 版的 D1 亮，B 版的 D2 亮。表格中的每一行都来自两版实际重放。')
            hold(5);page.locator('dialog .compare-sheet details summary').click()
            page.locator('dialog .hash').first.scroll_into_view_if_needed()
            caption('展开校验可以核对输入事件、几何、RTL 和绑定哈希，以及两版的网络路径。')
            hold(4);popup_close()
            page.locator('#inspection .source-link').first.click()
            wait("document.querySelectorAll('.source-line').length>0")
            caption('从 D2 打开网表原文，查到 LED_OUT 经串联电阻连接到具体引脚。')
            hold(6);popup_close()
            page.locator('#design').select_option('counter')
            wait("document.querySelector('#live').textContent==='运行中'",timeout=120000)
            page.locator('#play').click();page.get_by_role('button',name='注入按键抖动').click()
            wait("document.querySelector('.hotspot[title=DS1]').dataset.level==='6' && document.querySelector('.hotspot[title=SW1]').dataset.level==='0'")
            focus('DS1')
            caption('消抖案例输入一段抖动。连续四次稳定采样后，计数加一，数码管显示 1。')
            hold(7);page.locator('#plot').focus();page.keyboard.press('Home');page.keyboard.press('ArrowRight')
            caption('暂停后拖动或移动游标，波形、器件和检查器都回到同一历史采样。')
            hold(4);page.locator('#tail').click()
            page.locator('#import').click();upload=page.locator('dialog input[type=file]')
            upload.set_input_files({'name':'损坏的板卡包.zip','mimeType':'application/zip','buffer':b'broken archive'})
            wait("document.querySelector('#config-error').textContent.length>0 && !document.querySelector('#config-error').textContent.includes('正在')")
            caption('导入损坏的板卡包会得到错误提示，运行按钮保持禁用。')
            hold(4)
            upload.set_input_files(ROOT/'examples/boards/A.board.zip')
            wait("document.querySelector('#package-info h3') && !document.querySelector('#apply').disabled")
            caption('换成完整板卡包，查看来源、基准点和器件坐标，确认端口与网络的绑定。')
            hold(3);page.locator('#package-info details summary').click()
            caption('同一批次包含板上模型、毫米坐标和网表，清单逐项保留 SHA-256。')
            hold(4);page.locator('#package-info details summary').click();page.locator('#apply').click()
            wait("!document.querySelector('#modal').open",timeout=120000)
            page.locator('#export').click()
            caption('运行记录保存板卡、RTL、绑定和事件哈希；JSON 可重播，VCD 可交给其他波形工具。')
            hold(6);popup_close();hold(1)
            captions[-1][1]=time.monotonic()-start
            duration=captions[-1][1]-captions[0][0]
        finally:
            for handle in sessions:
                try:page.request.delete(url.rstrip('/')+'/api/sessions/'+handle)
                except Exception:pass
            ctx.close();browser.close()
        path=video.path()
        subtitle_file(work,captions,captions[0][0])
        args=["ffmpeg","-hide_banner","-loglevel","error","-y","-ss",str(captions[0][0]),"-i",str(path),
              "-t",str(duration),"-vf",f"pad={WIDTH}:{HEIGHT+BAND}:0:0:color=0x1e1e28,ass=captions.ass",
              "-an","-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p",
              "-movflags","+faststart",str(target.resolve())]
        subprocess.run(args,cwd=work,check=True)
        print(f"{target} ({duration:.1f} s)")


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default='http://127.0.0.1:8765')
    p.add_argument('--out',type=Path,default=ROOT/'docs/evidence/演示.mp4')
    p.add_argument('--eda-still',type=Path)
    p.add_argument('--schematic',type=Path)
    args=p.parse_args();record(args.url,args.out,args.eda_still,args.schematic)
