import os, re, hmac, logging, tempfile, subprocess, asyncio, json, uuid
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from collections import deque
import requests
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import PlainTextResponse
import yt_dlp

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
TOKEN = os.environ['TELEGRAM_BOT_TOKEN']
OWNER = int(os.environ['TELEGRAM_OWNER_ID'])
SECRET = os.environ['WEBHOOK_SECRET']
BASE = 'https://api.telegram.org/bot' + TOKEN + '/'
PUBLIC = os.environ.get('RENDER_EXTERNAL_URL', os.environ.get('PUBLIC_URL','')).rstrip('/')
LIMIT = 49_000_000
queue = asyncio.Queue(maxsize=40)
seen = deque(maxlen=1000)

def links(text):
    result=[]
    for raw in re.findall(r'https?://[^\s<>]+',text):
        url=raw.rstrip('.,);]')
        p=urlsplit(url)
        if p.scheme=='https' and p.hostname in {'facebook.com','www.facebook.com','m.facebook.com','fb.watch','web.facebook.com'} and not p.username and not p.password:
            if url not in result: result.append(url)
    return result[:10]

def telegram(method, data=None, files=None):
    response=requests.post(BASE+method,data=data,files=files,timeout=(15,120))
    if response.status_code==429:
        import time
        time.sleep(min(30,response.json().get('parameters',{}).get('retry_after',1)))
        if files:
            for _,f in files.values(): f.seek(0)
        response=requests.post(BASE+method,data=data,files=files,timeout=(15,120))
    if not response.ok or not response.json().get('ok'): raise RuntimeError('Telegram API request failed: '+str(response.status_code))
    return response.json()['result']

def notify(chat, text):
    telegram('sendMessage', {'chat_id':chat,'text':text,'disable_web_page_preview':'true'})

def copy_keyboard(job):
    return json.dumps({'inline_keyboard': [[{'text': '📋 Copy Text', 'callback_data': 'copy:' + job}]]}, ensure_ascii=False)

def send(chat,path,label,job):
    with path.open('rb') as f:
        telegram('sendDocument',{'chat_id':chat,'caption':label,'reply_markup':copy_keyboard(job)}, {'document':(path.name,f)})

def handle_copy(query):
    if query.get('from', {}).get('id') != OWNER:
        return
    msg = query.get('message') or {}
    match = re.fullmatch(r'copy:([0-9a-f]{32})', query.get('data') or '')
    if (not match or msg.get('chat', {}).get('id') != OWNER or msg.get('chat', {}).get('type') != 'private'
            or (msg.get('document') or {}).get('file_name') != '03_Original_Caption.txt'
            or not re.search(r'\bReelID:' + match.group(1) + r'\b', msg.get('caption') or '')):
        telegram('answerCallbackQuery', {'callback_query_id':query['id'], 'text':'Không tìm thấy caption.'})
        return
    job = match.group(1)
    try:
        # A fresh marker makes repeated presses generate a new message edit.
        telegram('editMessageCaption', {'chat_id':OWNER, 'message_id':msg['message_id'],
            'caption':f'Caption gốc | ReelID:{job} | Copy:{uuid.uuid4().hex}', 'reply_markup':copy_keyboard(job)})
    except Exception:
        telegram('answerCallbackQuery', {'callback_query_id':query['id'], 'text':'Không gửi được yêu cầu sao chép. Thử lại.'})
        raise
    telegram('answerCallbackQuery', {'callback_query_id':query['id'], 'text':'Đã gửi yêu cầu copy tới receiver Windows.'})

def run_ffmpeg(*args):
    subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y',*map(str,args)],check=True,timeout=120,capture_output=True)

def download(url, folder):
    opts={'outtmpl':str(folder/'source.%(ext)s'),'format':'best[ext=mp4][height<=1080]/best[ext=mp4]/best','noplaylist':True,'quiet':True,'no_warnings':True,'socket_timeout':20,'retries':2,'fragment_retries':2,'max_filesize':LIMIT,'match_filter':yt_dlp.utils.match_filter_func('duration <= 300 & duration >= 0'),'allowed_extractors':['facebook.*'],'restrictfilenames':True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info=ydl.extract_info(url,download=True)
        if not info or info.get('_type') in ('playlist','multi_video'): raise RuntimeError('Không tìm được một video Reel riêng lẻ.')
        source=Path(ydl.prepare_filename(info))
    if not source.is_file() or source.stat().st_size>LIMIT: raise RuntimeError('Video không tải được hoặc vượt giới hạn 49 MB.')
    video=folder/'01_Original_Video.mp4'
    if source.suffix.lower()=='.mp4': source.rename(video)
    else: run_ffmpeg('-i',source,'-c:v','libx264','-preset','ultrafast','-threads','2','-c:a','aac',video)
    if video.stat().st_size>LIMIT: raise RuntimeError('Video vượt giới hạn 49 MB.')
    image=folder/'02_Opening_Frame.png'
    run_ffmpeg('-i',video,'-map','0:v:0','-frames:v','1','-threads','1',image)
    caption=folder/'03_Original_Caption.txt'
    description=info.get('description')
    caption.write_text(description if isinstance(description,str) and description.strip() else '[Không lấy được caption gốc từ Facebook.]',encoding='utf-8')
    return video,image,caption

def process(chat,url):
    import uuid
    job = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix='reel-') as tmp:
        video, image, caption = download(url,Path(tmp))
        with video.open('rb') as f:
            telegram('sendVideo', {'chat_id':chat,'caption':f'Video Reel | ReelID:{job}','supports_streaming':'true'}, {'video':(video.name,f)})
        with image.open('rb') as f:
            telegram('sendPhoto', {'chat_id':chat,'caption':f'Ảnh mở đầu 0:00 | ReelID:{job}'}, {'photo':(image.name,f)})
        send(chat,caption,f'Caption gốc | ReelID:{job}',job)

async def worker():
    while True:
        chat,url=await queue.get()
        try: await asyncio.to_thread(process,chat,url)
        except Exception as e:
            logging.warning('Job failed: %s',type(e).__name__)
            try: await asyncio.to_thread(notify,chat,'Không xử lý được Reel. Hãy kiểm tra link công khai, dung lượng (tối đa 49 MB), thời lượng (tối đa 5 phút) hoặc thử lại. Có thể Facebook đang giới hạn truy cập từ server.')
            except Exception: logging.warning('Error notification failed')
        finally: queue.task_done()

@asynccontextmanager
async def lifespan(app):
    if not PUBLIC.startswith('https://'): raise RuntimeError('Missing public HTTPS URL')
    await asyncio.to_thread(telegram,'setWebhook',{'url':PUBLIC+'/webhook','secret_token':SECRET,'allowed_updates':'["message","callback_query"]','max_connections':2})
    logging.info('Webhook registered')
    task=asyncio.create_task(worker())
    try: yield
    finally: task.cancel()

app=FastAPI(lifespan=lifespan)
@app.get('/',response_class=PlainTextResponse)
async def health(): return 'OK'

@app.head('/', response_class=PlainTextResponse)
async def health_head(): return ''

@app.post('/webhook')
async def webhook(request:Request):
    if not hmac.compare_digest(request.headers.get('X-Telegram-Bot-Api-Secret-Token',''),SECRET): raise HTTPException(403)
    update=await request.json()
    if update.get('callback_query'):
        await asyncio.to_thread(handle_copy, update['callback_query'])
        return {'ok':True}
    msg=update.get('message') or {}
    if msg.get('from',{}).get('id')!=OWNER or msg.get('chat',{}).get('type')!='private': return {'ok':True}
    uid=update.get('update_id')
    if uid in seen: return {'ok':True}
    chat=msg['chat']['id']; text=msg.get('text','')
    urls=links(text)
    if not urls:
        seen.append(uid)
        await asyncio.to_thread(notify,chat,'Gửi link Facebook Reel công khai để nhận video, ảnh mở đầu và caption.')
        return {'ok':True}
    if queue.qsize()+len(urls)>queue.maxsize: raise HTTPException(503,'Queue full; retry later')
    for url in urls: queue.put_nowait((chat,url))
    seen.append(uid)
    return {'ok':True}
