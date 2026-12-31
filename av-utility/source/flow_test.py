"""Checks downloading, the MP3 question, cancelling and errors, with a stand-in for YouTube."""
import faulthandler,sys,os,subprocess,tempfile,time,types
faulthandler.dump_traceback_later(200,exit=True)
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
def dl(*items,audio=True):
    f.results=[dict(title=n,channel='c',duration=1,views=1,live=False,url=f'{s}|{n}') for s,n in items]
    f.results_list.Set([n for _,n in items])
    for i in range(len(items)): f.results_list.SetSelection(i); f.download_selected(audio)
idle=lambda: not f.downloading and not f.queue and not f.mp3_candidates
def steps():
    answers[:]=[wx.ID_YES]; dl((2,'one')); yield (idle); assert sorted(os.listdir(out))==['one.m4a','one.mp3'] and len(asked)==1,(os.listdir(out),asked)
    asked.clear(); answers[:]=[wx.ID_YES]; dl((2,'one')); yield (idle); assert 'one (2).mp3' in os.listdir(out)
    asked.clear(); answers[:]=[wx.ID_NO]; dl((1,'keep')); yield (idle); assert not os.path.exists(out+'/keep.mp3') and len(asked)==1
    asked.clear(); answers[:]=[wx.ID_YES]; dl((1,'a'),(1,'b'),(1,'c')); yield (idle); assert len(asked)==1 and '3 MP3' in spoken[-1],(asked,spoken[-1])
    asked.clear(); dl((1,'vid'),audio=False); yield (idle); assert not asked
    answers[:]=[wx.ID_YES]; dl((2400,'long')); yield (lambda: 'Converting to MP3...'==spoken[-1]); t=time.time(); yield (lambda: time.time()-t>.4); f.on_cancel(); yield (idle); assert [x for x in os.listdir(out) if x.startswith('long')]==['long.m4a'] and 'cancelled' in spoken[-1],spoken[-1]
    f.ffmpeg_ok=f.ffmpeg; f.ffmpeg=sys.executable; answers[:]=[wx.ID_YES]; dl((1,'bad')); yield (idle); assert 'failed' in spoken[-1]
    f.ffmpeg=None; asked.clear(); dl((1,'nof')); yield (idle); assert not asked and 'missing' in spoken[-1]

run=steps(); waiting=None
def tick():
    """Runs the steps inside the app's normal event loop."""
    global waiting
    try:
        if waiting is None or waiting():
            waiting=next(run)
    except StopIteration:
        print('All flow tests passed',flush=True); os._exit(0)
    except BaseException:
        import traceback; traceback.print_exc(); print(spoken[-5:],flush=True); os._exit(1)
    wx.CallLater(20,tick)
wx.CallLater(200,tick)
app.MainLoop()
