from pathlib import Path
import os, sys, subprocess, tempfile, webbrowser
from run import run

def main():
    os.chdir(Path(__file__).resolve().parent)
    run()
    report=sorted(Path('reports').glob('*/index.html'))[-1].resolve()
    tests=report.with_name('tests.txt')
    r=subprocess.run([sys.executable,'-m','unittest','-v'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(r.stdout)
    tests.write_text(r.stdout)
    if r.returncode: sys.exit(r.returncode)
    browsers=[Path(os.environ[root])/name for root in ['ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'] if root in os.environ for name in ['Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe']]
    browser=next((p for p in browsers if p.is_file()),None)
    for p in [report,tests]:
        img=Path('screenshots').resolve()/(report.parent.name+'_'+p.stem+'.png')
        if browser:
            try:
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                    subprocess.run([str(browser),'--headless','--user-data-dir='+tmp,'--window-size=1440,1000','--screenshot='+str(img),p.as_uri()],timeout=35,check=True)
            except (OSError,subprocess.SubprocessError) as exc: print(exc)
        if img.exists() and img.stat().st_size: print('Saved',img)
        else: print('Capture manually with Win+Shift+S:',p)
        webbrowser.open(p.as_uri())
if __name__=='__main__': main()
