import json,os,sys,urllib.request,time
H={'Client-Id': os.environ['OZON_CLIENT_ID'],'Api-Key':os.environ['OZON_API_KEY'],'Content-Type':'application/json'}
def post(p,b):
  for i in range(5):
    r=urllib.request.Request('https://api-seller.ozon.ru'+p,data=json.dumps(b).encode(),headers=H)
    try: return json.loads(urllib.request.urlopen(r,timeout=25).read())
    except urllib.error.HTTPError as e: return {'ERR':e.code,'body':e.read().decode()[:300]}
    except Exception as e: time.sleep(1+i*2)
  return {'ERR':'net'}
offers=sys.argv[1].split(',')
st=post('/v4/product/info/stocks',{'filter':{'offer_id':offers,'visibility':'ALL'},'limit':100})
stocks={i['offer_id']:sum(s.get('present',0)-s.get('reserved',0) for s in i.get('stocks',[])) for i in st.get('items',[])}
pr=post('/v5/product/info/prices',{'filter':{'offer_id':offers,'visibility':'ALL'},'limit':100})
prices={i['offer_id']:(i.get('price') or {}).get('price') for i in pr.get('items',[])}
rv=post('/v1/review/list',{'limit':100,'sort_dir':'DESC','status':'ALL'})
revs=[{k:r.get(k) for k in ('sku','rating','published_at','text','order_status','status')} for r in rv.get('reviews',[]) if r.get('rating',5)<=3]
print(json.dumps({'stocks':stocks,'prices':prices,'st_err':st.get('ERR'),'rv_err':rv.get('ERR'),'rv_body':rv.get('body'),'low':revs[:40]},ensure_ascii=False))
