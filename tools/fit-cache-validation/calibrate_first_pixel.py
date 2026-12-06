"""Windows-only physical DXGI calibration: real foreground color change, followed by an overlapping HWND."""
import argparse
import csv
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

def main():
    if sys.platform!='win32':raise SystemExit('Windows desktop, Developer PowerShell and Tk required')
    import tkinter as tk
    import numpy as np
    from PIL import Image
    from first_pixel import Capture,audit
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    folder=a.out.resolve();folder.mkdir(parents=True);cap=folder/'capture'
    user=ctypes.windll.user32
    if not user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):raise RuntimeError('Use a physical per-monitor aware Python process')
    def qpc():
        v=ctypes.c_int64();ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(v));return v.value
    window=tk.Tk();window.geometry('240x170+100+100');window.title('Fit ROI calibration')
    canvas=tk.Canvas(window,bg='#285064',borderwidth=0,highlightthickness=0);canvas.pack(fill='both',expand=True)
    heartbeat=canvas.create_rectangle(0,0,12,12,fill='black')
    window.update();window.lift();window.focus_force()
    left,top=canvas.winfo_rootx()+30,canvas.winfo_rooty()+30
    cmd=['powershell','-NoProfile','-File',str(Path(__file__).with_name('capture_first_pixel.ps1')),'-OutputDirectory',str(cap),
         '-GameProcessId',str(os.getpid()),'-X',str(left),'-Y',str(top),'-Width','48','-Height','48','-Seconds','5']
    process=subprocess.Popen(cmd,creationflags=subprocess.CREATE_NO_WINDOW)
    t0=None;marks={};occluder=None;timeout=time.monotonic()+90
    def poll():
        nonlocal t0,occluder
        if process.poll() is not None or time.monotonic()>timeout:
            window.quit();return
        canvas.itemconfigure(heartbeat,fill='white' if int(time.monotonic()*9)%2 else 'black')
        if (cap/'capture.json').exists():
            if t0 is None:t0=time.monotonic()
            elapsed=time.monotonic()-t0
            if elapsed>.65 and 'begin1' not in marks:marks['begin1']=qpc()
            if elapsed>1 and 'ready1' not in marks:marks['ready1']=qpc();canvas.configure(bg='#b4bea7')
            if elapsed>1.55 and 'end1' not in marks:marks['end1']=qpc();canvas.configure(bg='#285064')
            if elapsed>2.1 and 'begin2' not in marks:marks['begin2']=qpc()
            if elapsed>2.35 and occluder is None and 'raised' not in marks:
                marks['raised']=qpc();occluder=tk.Toplevel(window);occluder.overrideredirect(True)
                occluder.geometry(f'50x50+{left}+{top}');occluder.configure(bg='#285064');occluder.attributes('-topmost',True)
            if elapsed>2.95 and occluder is not None:occluder.destroy();occluder=None;window.focus_force()
            if elapsed>3.25 and 'ready2' not in marks:marks['ready2']=qpc();canvas.configure(bg='#b4bea7')
            if elapsed>3.9 and 'end2' not in marks:marks['end2']=qpc()
        window.after(20,poll)
    window.after(25,poll);window.mainloop();window.destroy()
    if process.poll() is None:process.terminate();raise RuntimeError('Capture did not finish')
    if process.returncode or 'end2' not in marks:raise RuntimeError('Calibration capture failed')
    capture=Capture(cap)
    for label,color in [('old',(40,80,100)),('target',(180,190,167)),('mask',(255,255,255))]:
        Image.fromarray(np.full((48,48,3),color,dtype=np.uint8)).save(folder/(label+'.png'))
    trace=folder/'calibration.tsv'
    with trace.open('w',newline='') as file:
        out=csv.writer(file,delimiter='\t');out.writerow('state seq pid qpc frequency draft session actor epoch wear items'.split())
        for i in (1,2):
            for offset,(kind,stamp) in enumerate([('request','begin'),('ready','ready')]):
                out.writerow([kind,2*i-1+offset,os.getpid(),marks[stamp+str(i)],capture.frequency,i,1,1,0,i,'7'])
        out.writerow(['watermark',5,os.getpid(),qpc(),capture.frequency,0,0,0,0,0,''])
    phases=[dict(name='normal' if i==1 else 'same-color occluding window',request=i,actor=1,expectedItems=[7],target='target',
              allowedBefore=['old'],endFrame=max(r['frame'] for r in capture.rows if r['presentQpc']<marks['end'+str(i)])) for i in (1,2)]
    spec=dict(witness=trace.name,mask='mask.png',references={'old':'old.png','target':'target.png'},phases=phases)
    report=audit(capture,spec,folder)
    (folder/'calibration-result.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['phases'][0]['passed'] or not any('occluded' in msg for _,msg in report['phases'][1]['failures']):
        raise RuntimeError('Expected clean foreground success and same-color occluding HWND rejection')
    print('Clean desktop ROI passed. The same-color occluder was detected. See calibration-result.json.')

if __name__=='__main__':main()
