"""Single job. Only publish the requested file after validation."""
import os, sys, tempfile, shutil, re, signal
from pathlib import Path
from urllib.parse import urlparse
from types import SimpleNamespace

root = Path(__file__).resolve().parent


def stage(percent, message):
    print(f"@{int(percent)} {message}",flush=True)


def download(url, folder):
    from yt_dlp import YoutubeDL
    host = urlparse(url)
    if host.scheme != 'https' or host.hostname not in ('youtube.com','www.youtube.com','youtu.be','m.youtube.com','music.youtube.com'):
        raise ValueError("Enter an https YouTube video link.")
    def hook(data):
        size = data.get('total_bytes') or data.get('total_bytes_estimate')
        if size:
            stage(5+min(12,12*data.get('downloaded_bytes',0)/size),"Downloading piano audio")
    opts = dict(noplaylist=True, noprogress=True, quiet=True, format='bestaudio/best', socket_timeout=20,
                js_runtimes={'node':{'path':str(root/'node')}}, retries=2,
                outtmpl=str(folder/'source.%(ext)s'),progress_hooks=[hook])
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url,download=False)
        if info.get('_type') in ('playlist','multi_video') or info.get('is_live'):
            raise ValueError('Choose a single recorded video.')
        info = ydl.process_ie_result(info,download=True)
        return ydl.prepare_filename(info),info['title']


def job(folder, mode, source, target, engine, title):
    stage(3,'Checking source')
    if mode == 'web':
        source, original = download(source,folder)
    else:
        if not Path(source).is_file():
            raise ValueError('Choose a local recording.')
        original = Path(source).stem
    title = title.strip() or original
    pdf = target.suffix.lower()=='.pdf'
    os.environ['PIANO_CHECKPOINT']=str(root/'piano.pth')
    import imageio_ffmpeg
    (folder/'ffmpeg').symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
    os.environ['PATH']=str(folder)+os.pathsep+os.environ.get('PATH','/usr/bin:/bin')
    stage(18,'Preparing audio tools')
    import transcribe as tr
    base=str(folder/'score')
    wav,mid=base+'.wav',base+'.mid'
    bd=engine=='bytedance'
    stage(22,'Decoding mono audio')
    tr.extract_audio(source,wav,16000 if bd else 44100)
    stage(26,'Recognizing notes with '+('ByteDance' if bd else 'Basic Pitch'))
    (tr.transcribe_bytedance if bd else tr.transcribe_basicpitch)(wav,mid)
    import pretty_midi
    count=sum(len(i.notes) for i in pretty_midi.PrettyMIDI(mid).instruments)
    if not count:
        raise ValueError("No piano notes detected.")
    stage(76,f'{count:,} notes detected')
    result=mid
    if pdf:
        from notation import arrange
        from audit import audit
        stage(79,'Tracking beats and assigning hands')
        args=SimpleNamespace(bpm=None,ts=None,split=None,grid=None,pickup=0,composer='')
        score,bpm=arrange(mid,args)
        score.metadata.title=title
        stage(86,f'Writing two staves at about {bpm} BPM')
        score.write('musicxml',base+'.musicxml')
        audit(base)
        stage(91,'Engraving piano score')
        result=base+'.pdf'
        tr.sheet.engrave(base+'.musicxml',result,38,title,f'Solo piano    /    approx. {bpm} BPM')
    stage(98,'Saving '+target.suffix[1:].upper())
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as out:
        try:
            with open(result,'rb') as src:
                shutil.copyfileobj(src,out)
            out.flush()
            os.replace(out.name,target)
        finally:
            Path(out.name).unlink(missing_ok=True)
    stage(100,f'Saved {count:,} notes')


if __name__=='__main__':
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(130))
    try:
        with tempfile.TemporaryDirectory() as temp:
            mode,source,path,engine,title=sys.argv[1:]
            job(Path(temp),mode,source,Path(path),engine,title)
    except Exception as e:
        print('!'+re.sub(r'\x1b\[[0-9;]*m','',str(e)).replace('\n',' ')[:350],flush=True)
        raise
