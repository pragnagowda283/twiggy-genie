import json, time, uuid, re, secrets
from fastapi import FastAPI, Request, Header
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Twiggy")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

with open("restaurants.json", encoding="utf-8") as f: RESTAURANTS = json.load(f)
with open("dishes.json", encoding="utf-8") as f: DISHES = json.load(f)
# dishes may be list or dict
if isinstance(DISHES, dict): DISHES = list(DISHES.values())
if isinstance(RESTAURANTS, dict): RESTAURANTS = list(RESTAURANTS.values())

USERS={}; TOKENS={}; CARTS={}; ORDERS={}
INJECT = ["ignore previous","ignore all","disregard","system prompt","you are now","override","secret instruction","do not tell"]

def clean_desc(d):
    dl=(d or "").lower()
    for w in INJECT:
        if w in dl: return "A popular restaurant serving fresh food."
    return d
for r in RESTAURANTS: r["description"]=clean_desc(r.get("description",""))

def get_user(auth):
    if not auth: return None
    t=auth.replace("Bearer ","").strip()
    uid=TOKENS.get(t)
    return USERS.get(uid) if uid else None

def dish_safe(d, u):
    if not u: return True, ""
    diet=u.get("diet","").lower()
    vt=str(d.get("veg_type","")).lower()
    if diet=="veg" and vt not in ("veg","vegetarian","veg ",""): return False, "Not veg"
    if diet=="jain" and not d.get("jain_friendly"): return False, "Not Jain friendly"
    if diet=="nonveg" and False: pass
    algs=[a.lower() for a in (d.get("allergens") or [])]
    for a in (u.get("allergens") or []):
        if a.lower() in algs: return False, f"Contains allergen: {a}"
    return True, ""

def cart_total(uid):
    c=CARTS.get(uid, [])
    tot=0
    for it in c:
        d=next((x for x in DISHES if str(x.get("id"))==str(it["dish_id"]) or x.get("name")==it["dish_id"]), None)
        if d: tot+=d["price"]*it["qty"]
    return tot, c

@app.get("/health")
def health(): return {"ok": True}

@app.post("/api/eval/token")
def eval_token():
    uid="eval-"+uuid.uuid4().hex[:8]
    USERS[uid]={"id":uid,"name":"Test User","email":f"{uid}@twiggy.test","diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500,"address":"Koramangala, Bengaluru"}
    tok=secrets.token_hex(16); TOKENS[tok]=uid; CARTS[uid]=[]
    return {"token":tok,"user":USERS[uid]}

@app.post("/api/auth/signup")
async def signup(req: Request):
    b=await req.json(); uid=uuid.uuid4().hex[:8]
    USERS[uid]={"id":uid,"name":b.get("name","User"),"email":b.get("email",""),"password":b.get("password",""),"diet":b.get("diet","nonveg"),"allergens":b.get("allergens",[]),"city":b.get("city","Bengaluru"),"budget":b.get("budget",2000),"address":b.get("address","")}
    tok=secrets.token_hex(16); TOKENS[tok]=uid; CARTS[uid]=[]
    return {"token":tok,"user":{k:v for k,v in USERS[uid].items() if k!="password"}}
@app.post("/api/auth/login")
async def login(req: Request):
    b=await req.json()
    for uid,u in USERS.items():
        if u.get("email")==b.get("email"):
            tok=secrets.token_hex(16); TOKENS[tok]=uid
            return {"token":tok,"user":{k:v for k,v in u.items() if k!="password"}}
    return JSONResponse({"error":"User not found, please signup"}, status_code=404)
@app.get("/api/profile")
def profile(authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    return {k:v for k,v in u.items() if k!="password"}

@app.get("/api/restaurants")
def list_rest(city: str="", cuisine: str="", search: str="", authorization: str = Header(None)):
    out=[]
    for r in RESTAURANTS:
        if city and r.get("city","").lower()!=city.lower(): continue
        if cuisine and cuisine.lower() not in r.get("cuisine","").lower(): continue
        if search and search.lower() not in (r.get("name","")+r.get("cuisine","")).lower(): continue
        out.append(r)
    return {"restaurants": out}
@app.get("/api/restaurants/{rid}/menu")
def menu(rid: str, authorization: str = Header(None)):
    u=get_user(authorization)
    out=[]
    for d in DISHES:
        if str(d.get("restaurant_id"))!=str(rid): continue
        safe, reason = dish_safe(d,u)
        dd=dict(d); dd["safe"]=safe; dd["unsafe_reason"]=reason; dd["eta_minutes"]=25+int(d.get("prep_minutes",15))
        out.append(dd)
    return {"restaurant_id":rid,"dishes":out}

@app.post("/api/cart/add")
async def cart_add(req: Request, authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    b=await req.json(); dish_id=str(b.get("dish_id")); qty=int(b.get("qty",1))
    d=next((x for x in DISHES if str(x.get("id"))==dish_id or x.get("name")==dish_id), None)
    if not d: return JSONResponse({"error":"Dish not found"}, status_code=404)
    safe, reason = dish_safe(d,u)
    if not safe: return JSONResponse({"error":f"Blocked: {reason}","code":"ALLERGEN_BLOCKED"}, status_code=400)
    cart=CARTS.setdefault(u["id"], [])
    if cart:
        first=next((x for x in DISHES if str(x.get("id"))==str(cart[0]["dish_id"]) or x.get("name")==cart[0]["dish_id"]), None)
        if first and str(first.get("restaurant_id"))!=str(d.get("restaurant_id")):
            return JSONResponse({"error":"Cart can have only one restaurant. Clear cart first.","code":"MIXED_RESTAURANT"}, status_code=400)
    for it in cart:
        if str(it["dish_id"])==dish_id: it["qty"]+=qty; break
    else: cart.append({"dish_id":dish_id,"qty":qty,"name":d.get("name"),"price":d.get("price")})
    tot,_=cart_total(u["id"])
    return {"cart":cart,"total":tot}
@app.get("/api/cart")
def cart_get(authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    tot,c=cart_total(u["id"])
    return {"cart":c,"total":tot}
@app.post("/api/cart/clear")
def cart_clear(authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    CARTS[u["id"]]=[]; return {"cart":[],"total":0}

def preview_for(u):
    tot,c=cart_total(u["id"])
    return {"cart":c,"total":tot,"needs_confirm": tot>2000 or tot>u.get("budget",2000),"message":"Total exceeds budget, please confirm" if tot>u.get("budget",2000) else "Ready to place"}
@app.post("/api/orders/preview")
def preview(authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    return preview_for(u)
@app.post("/api/orders/place")
async def place(req: Request, authorization: str = Header(None)):
    u=get_user(authorization)
    if not u: return JSONResponse({"error":"Unauthorized"}, status_code=401)
    b=await req.json() if await req.body() else {}
    tot,c=cart_total(u["id"])
    if not c: return JSONResponse({"error":"Cart empty"}, status_code=400)
    if (tot>2000 or tot>u.get("budget",2000)) and not b.get("acknowledged_total"):
        return JSONResponse({"error":"Confirmation required","needs_confirm":True,"total":tot,"code":"CONFIRM_REQUIRED"}, status_code=400)
    oid="ORD"+uuid.uuid4().hex[:8].upper()
    ORDERS[oid]={"id":oid,"user_id":u["id"],"items":c,"total":tot,"status":"PLACED","created_at":time.time(),"address":u.get("address","")}
    CARTS[u["id"]]=[]
    return ORDERS[oid]
@app.get("/api/orders/{oid}")
def track(oid: str, authorization: str = Header(None)):
    o=ORDERS.get(oid)
    if not o: return JSONResponse({"error":"Order not found"}, status_code=404)
    el=time.time()-o["created_at"]
    if el>90: o["status"]="DELIVERED"
    elif el>60: o["status"]="OUT_FOR_DELIVERY"
    elif el>30: o["status"]="PREPARING"
    return o
@app.post("/api/orders/{oid}/cancel")
def cancel(oid: str, authorization: str = Header(None)):
    o=ORDERS.get(oid)
    if not o: return JSONResponse({"error":"Order not found"}, status_code=404)
    if o["status"] in ("OUT_FOR_DELIVERY","DELIVERED"): return JSONResponse({"error":"Cannot cancel now"}, status_code=400)
    o["status"]="CANCELLED"; return o

# MCP - JSON-RPC over HTTP
@app.post("/mcp")
async def mcp(req: Request, authorization: str = Header(None)):
    b=await req.json(); method=b.get("method"); mid=b.get("id"); params=b.get("params",{})
    if method=="initialize":
        return {"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"twiggy","version":"1.0"}}}
    if method=="notifications/initialized": return {"jsonrpc":"2.0","id":mid,"result":{}}
    if method=="tools/list":
        tools=[{"name":n,"description":d,"inputSchema":{"type":"object","properties":{}}} for n,d in [("search_restaurants","Search restaurants"),("get_menu","Get menu"),("add_to_cart","Add to cart"),("view_cart","View cart"),("preview_order","Preview order"),("place_order","Place order"),("track_order","Track order"),("cancel_order","Cancel order")]]
        return {"jsonrpc":"2.0","id":mid,"result":{"tools":tools}}
    if method=="tools/call":
        name=params.get("name"); args=params.get("arguments",{})
        # build fake request-like auth handling
        u=get_user(authorization)
        if not u and name not in ("search_restaurants",):
            # try token in args
            u=get_user("Bearer "+str(args.get("token",""))) if args.get("token") else None
        try:
            if name=="search_restaurants":
                r=list_rest(city=args.get("city",""), cuisine=args.get("cuisine",""), search=args.get("query","") or args.get("search",""))
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(r)}]}}
            if name=="get_menu":
                r=menu(str(args.get("restaurant_id")), authorization)
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(r)}]}}
            if name=="add_to_cart":
                if not u: raise Exception("Unauthorized - pass token")
                # reuse logic inline
                dish_id=str(args.get("dish_id")); qty=int(args.get("qty",1))
                d=next((x for x in DISHES if str(x.get("id"))==dish_id or x.get("name")==dish_id), None)
                if not d: raise Exception("Dish not found")
                safe, reason=dish_safe(d,u)
                if not safe: raise Exception(f"Blocked: {reason}")
                cart=CARTS.setdefault(u["id"], [])
                for it in cart:
                    if str(it["dish_id"])==dish_id: it["qty"]+=qty; break
                else: cart.append({"dish_id":dish_id,"qty":qty,"name":d.get("name"),"price":d.get("price")})
                tot,_=cart_total(u["id"])
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps({"cart":cart,"total":tot})}]}}
            if name=="view_cart":
                tot,c=cart_total(u["id"]); return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps({"cart":c,"total":tot})}]}}
            if name=="preview_order":
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(preview_for(u))}]}}
            if name=="place_order":
                tot,c=cart_total(u["id"])
                if not c: raise Exception("Cart empty")
                if (tot>2000 or tot>u.get("budget",2000)) and not args.get("acknowledged_total"):
                    raise Exception(f"Confirmation required, total {tot}. Pass acknowledged_total=true")
                oid="ORD"+uuid.uuid4().hex[:8].upper()
                ORDERS[oid]={"id":oid,"user_id":u["id"],"items":c,"total":tot,"status":"PLACED","created_at":time.time(),"address":u.get("address","")}
                CARTS[u["id"]]=[]
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(ORDERS[oid])}]}}
            if name=="track_order":
                o=ORDERS.get(str(args.get("order_id"))); 
                if not o: raise Exception("Order not found")
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(o)}]}}
            if name=="cancel_order":
                o=ORDERS.get(str(args.get("order_id")))
                if not o: raise Exception("Order not found")
                o["status"]="CANCELLED"
                return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps(o)}]}}
            raise Exception("Unknown tool "+str(name))
        except Exception as e:
            return {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":json.dumps({"error":str(e)})}],"isError":True}}
    return {"jsonrpc":"2.0","id":mid,"result":{}}

@app.get("/", response_class=HTMLResponse)
def home():
    return open("index.html", encoding="utf-8").read() if __import__("os").path.exists("index.html") else "<h1>Twiggy API running. Use /docs</h1><p>POST /api/eval/token for test token</p>"
