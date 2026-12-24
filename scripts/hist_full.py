import json,os,sys,urllib.request
H={'Client-Id': os.environ['OZON_CLIENT_ID'],'Api-Key':os.environ['OZON_API_KEY'],'Content-Type':'application/json'}
import time
def post(p,b):
  for i in range(5):
    r=urllib.request.Request('https://api-seller.ozon.ru'+p,data=json.dumps(b).encode(),headers=H)
    try: return json.loads(urllib.request.urlopen(r,timeout=25).read())
    except urllib.error.HTTPError as e: return {'ERR':e.code,'body':e.read().decode()[:300]}
    except Exception as e: time.sleep(1+i*2)
  return {'ERR':'net'}
out={}
for cid in sys.argv[1:]:
  h=post('/v3/chat/history',{'chat_id':cid,'direction':'Backward','limit':30})
  out[cid]=[((m.get('user') or {}).get('type'),m.get('created_at','')[:16],' '.join(m.get('data') or [])[:400], m.get('context')) for m in h.get('messages',[])][::-1]
print(json.dumps(out,ensure_ascii=False))
