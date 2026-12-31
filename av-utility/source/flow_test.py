"""Checks downloading, the MP3 question, cancelling and errors, with a stand-in for YouTube."""
import sys,os,subprocess,tempfile,time,types
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
os.environ['APPDATA']=tempfile.mkdtemp()
import wx, av_utility as S
out=tempfile.mkdtemp(); spoken=[]; asked=[]; answers=[]; optslog=[]
S.speak=lambda t,interrupt=False: spoken.append(t)
class Y:
    def __init__(s,o): s.o=o; optslog.append(o)
    def __enter__(s): return s
    def __exit__(s,*a): pass
    def extract_info(s,u,download):
        secs,name=u.split('|'); p=os.path.join(out,name+'.m4a')
        subprocess.run([S.find_ffmpeg(),'-loglevel','error','-y','-f','lavfi','-i','sine=440','-t',secs,'-c:a','aac',p],check=True)
        return {'requested_downloads':[{'filepath':p}]}
S.yt_dlp.YoutubeDL=Y
class D:
    def __init__(s,p,m,t,st): asked.append(m)
    def ShowModal(s): return answers.pop(0)
    def Destroy(s): pass
app=wx.App(False); f=S.MainFrame(); f.Show()
real=wx.MessageDialog; S.wx.MessageDialog=D
f.settings['download_folder']=out
def pump(cond,t=150):
    e=time.time()+t
    loop=wx.GUIEventLoop(); a=wx.EventLoopActivator(loop)
    while not cond():
        assert time.time()<e,('timeout',spoken[-5:])
        while loop.Pending(): loop.Dispatch()
        app.ProcessPendingEvents(); loop.ProcessIdle(); time.sleep(.01)
def dl(*items,audio=True):
    f.results=[dict(title=n,channel='c',duration=1,views=1,live=False,url=f'{s}|{n}') for s,n in items]
    f.results_list.Set([n for _,n in items])
    for i in range(len(items)): f.results_list.SetSelection(i); f.download_selected(audio)
idle=lambda: not f.downloading and not f.queue and not f.mp3_candidates
answers[:]=[wx.ID_YES]; dl((2,'one')); pump(idle); assert sorted(os.listdir(out))==['one.m4a','one.mp3'] and len(asked)==1,(os.listdir(out),asked)
asked.clear(); answers[:]=[wx.ID_YES]; dl((2,'one')); pump(idle); assert 'one (2).mp3' in os.listdir(out)
asked.clear(); answers[:]=[wx.ID_NO]; dl((1,'keep')); pump(idle); assert not os.path.exists(out+'/keep.mp3') and len(asked)==1
asked.clear(); answers[:]=[wx.ID_YES]; dl((1,'a'),(1,'b'),(1,'c')); pump(idle); assert len(asked)==1 and '3 MP3' in spoken[-1],(asked,spoken[-1])
asked.clear(); dl((1,'vid'),audio=False); pump(idle); assert not asked
answers[:]=[wx.ID_YES]; dl((2400,'long')); pump(lambda: 'Converting to MP3...'==spoken[-1]); t=time.time(); pump(lambda: time.time()-t>.4); f.on_cancel(); pump(idle); assert [x for x in os.listdir(out) if x.startswith('long')]==['long.m4a'] and 'cancelled' in spoken[-1],spoken[-1]
f.ffmpeg_ok=f.ffmpeg; f.ffmpeg=sys.executable; answers[:]=[wx.ID_YES]; dl((1,'bad')); pump(idle); assert 'failed' in spoken[-1]
f.ffmpeg=None; asked.clear(); dl((1,'nof')); pump(idle); assert not asked and 'missing' in spoken[-1]
print('All flow tests passed')
sys.stdout.flush()
os._exit(0)
