import json,os,urllib.request,sys,time
from concurrent.futures import ThreadPoolExecutor
H={'Client-Id': os.environ['OZON_CLIENT_ID'],'Api-Key':os.environ['OZON_API_KEY'],'Content-Type':'application/json'}
def post(p,b):
  last=None
  for i in range(4):
    r=urllib.request.Request('https://api-seller.ozon.ru'+p,data=json.dumps(b).encode(),headers=H)
    try: return json.loads(urllib.request.urlopen(r,timeout=25).read())
    except urllib.error.HTTPError as e: return {'ERR':e.code,'body':e.read().decode()[:300]}
    except Exception as e: last=str(e); time.sleep(1+i*2)
  return {'ERR':'net','body':last}
PAGES=int(os.environ.get('PAGES','3'))
allc=[];cur=None
for p in range(PAGES):
  b={'filter':{'chat_status':'Opened'},'limit':100}
  if cur: b['cursor']=cur
  res=post('/v3/chat/list',b)
  if 'ERR' in res: print(json.dumps({'error':res})); sys.exit(0)
  allc+=res.get('chats',[]); cur=res.get('cursor')
  if not res.get('has_next'): break
chats=[c for c in allc if (c.get('chat') or {}).get('chat_type')=='BUYER_SELLER']
def hist(c):
  cid=c['chat']['chat_id']
  h=post('/v3/chat/history',{'chat_id':cid,'direction':'Backward','limit':8})
  msgs=h.get('messages',[])
  if not msgs: return {'id':cid,'err':h.get('ERR') or 'empty'}
  last=msgs[0]
  return {'id':cid,'unread':c.get('unread_count'),'last_user':(last.get('user') or {}).get('type'),'last_time':last.get('created_at'),
   'msgs':[((m.get('user') or {}).get('type'),m.get('created_at'),' '.join(m.get('data') or [])[:500]) for m in msgs[:8]]}
with ThreadPoolExecutor(6) as ex: out=list(ex.map(hist,chats))
errs=[o for o in out if 'err' in o]
cutoff=time.strftime('%Y-%m-%dT%H',time.gmtime(time.time()-10*86400))
wait=[o for o in out if 'err' not in o and str(o['last_user']).lower()=='customer' and (o['last_time'] or '')>=cutoff]
wait.sort(key=lambda o:o['last_time'],reverse=True)
print(json.dumps({'buyer_chats':len(chats),'errors':len(errs),'error_ids':[(o['id'],o['err']) for o in errs],'waiting':wait},ensure_ascii=False))
