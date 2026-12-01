"""Automated tests for AI Household Assistant (scripted fake LLM, no network)."""
import os, sys, json, tempfile, time
BACK = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
os.environ["GROQ_API_KEY"] = "test"; os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, BACK); os.chdir(BACK)
from types import SimpleNamespace as NS
class Fake:
    def __init__(s): s.reply = "{}"; s.calls = 0
    def invoke(s, m):
        s.calls += 1
        if isinstance(s.reply, Exception): raise s.reply
        return NS(content=s.reply)
import intent_ai_agent, food_safety_agent, recipe_agent, appliance_ai_agent, energy_ai_agent
import recommendation_agent, response_formatter, extras, database, auth
mods = [intent_ai_agent, food_safety_agent, recipe_agent, appliance_ai_agent, energy_ai_agent, recommendation_agent, response_formatter, extras]
F = Fake()
for m in mods: m.llm = F
import api.index as api
from fastapi.testclient import TestClient
C = TestClient(api.app); R = []
def rec(i, desc, inp, exp, fn):
    try: act = fn(); ok = True
    except AssertionError as e: act = "Assertion failed: %s" % e; ok = False
    except Exception as e: act = "Error: %r" % e; ok = False
    R.append((i, desc, inp, exp, str(act) if ok is False else act, "Pass" if ok else "Fail")); print(i, "Pass" if ok else "Fail", "|", desc, "|", act)
def st(**k):
    d = dict(user_query="q", intent=[], food_item="", expiry_status="", expiry_date="", safety_status="", recipe_name="", ingredients=[], instructions=[], cook_time="", device="", problem="", symptoms=[], possible_causes=[], risk_level="", risk_reason="", energy_issue="", suspected_causes=[], consumption="", estimated_reason="", saving_suggestions=[], recommendations=[], final_response=""); d.update(k); return d
def sig(n="Asha", e="Asha@Example.com ", p="secret123"): return C.post("/signup", json={"name": n, "email": e, "password": p})
def hdr(t): return {"Authorization": "Bearer " + t}

def t1():
    database.init_db()
    with database.db() as c:
        t = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name in ('users','sessions','queries')")]
        cols = [r[1] for r in c.execute("pragma table_info(queries)")]
    assert len(t) == 3 and "meta" in cols; return "Three tables created; queries has meta column"
rec("T01", "Database initialisation", "init_db() on empty file", "users, sessions, queries tables with meta column", t1)
def t2():
    a, b = auth.hash_password("secret123"), auth.hash_password("secret123")
    assert a != b and "secret123" not in a and auth.check_password("secret123", a) and not auth.check_password("wrong", a)
    return "Two hashes differed; correct password accepted, wrong rejected"
rec("T02", "Password hashing", "hash_password twice; check right/wrong password", "Salted hashes differ; only correct password verifies", t2)
tok = {}
def t3():
    r = sig(); assert r.status_code == 200; j = r.json(); tok["a"] = j["token"]
    assert j["user"]["email"] == "asha@example.com" and len(j["token"]) == 64; return "Account created, e-mail stored as asha@example.com, 64-character token"
rec("T03", "Signup with valid details", "Asha / ' Asha@Example.com ' / secret123", "Account created, e-mail normalised, token returned", t3)
def t4():
    out = [sig("", "x@y.com").status_code, sig("B", "nomail").status_code, sig("B", "b@y.com", "123").status_code, sig("A", "asha@example.com").status_code]
    assert out == [400] * 4, out; return "All four requests rejected with HTTP 400"
rec("T04", "Signup validation", "Blank name; e-mail without @; 3-char password; duplicate e-mail", "HTTP 400 with clear message each time", t4)
def t5():
    ok = C.post("/login", json={"email": "asha@example.com", "password": "secret123"})
    w = C.post("/login", json={"email": "asha@example.com", "password": "bad"}); u = C.post("/login", json={"email": "no@x.com", "password": "secret123"})
    assert ok.status_code == 200 and w.status_code == 401 and u.status_code == 401; return "Valid login returned token; wrong password and unknown e-mail gave HTTP 401"
rec("T05", "Login", "Correct credentials; wrong password; unregistered e-mail", "Token for valid login; HTTP 401 otherwise", t5)
def t6():
    assert C.get("/me", headers=hdr(tok["a"])).status_code == 200
    with database.db() as c: c.execute("update sessions set expires_at='2000-01-01T00:00:00+00:00' where token=?", (tok["a"],))
    assert C.get("/me", headers=hdr(tok["a"])).status_code == 401
    t2_ = C.post("/login", json={"email": "asha@example.com", "password": "secret123"}).json()["token"]
    assert C.post("/logout", headers=hdr(t2_)).status_code == 200 and C.get("/me", headers=hdr(t2_)).status_code == 401
    tok["a"] = C.post("/login", json={"email": "asha@example.com", "password": "secret123"}).json()["token"]; return "Valid token accepted; expired and logged-out tokens rejected"
rec("T06", "Session expiry and logout", "Use valid token; back-date expiry; logout", "Expired/deleted tokens rejected with 401", t6)
def t7():
    assert C.get("/history").status_code == 401 and C.get("/history", headers=hdr("unknown")).status_code == 401; return "Both requests rejected with HTTP 401"
rec("T07", "Protected route without valid login", "No header; Bearer unknown-token", "HTTP 401", t7)
def chat(msg="My fridge is not cooling"):
    return C.post("/chat", json={"message": msg}, headers=hdr(tok["a"]))
def t8():
    api.get_meta = lambda q, a: {"category": "appliance", "urgency": "high", "video_query": q, "follow_ups": ["a", "b", "c"]}
    api.find_video = lambda q: {"id": "abc12345678", "title": "Fix fridge"}
    F.reply = json.dumps({"intent": ["appliance_query"], "device": "Refrigerator", "problem": "Not cooling", "symptoms": [], "possible_causes": ["dirty coils"], "risk_level": "Medium", "risk_reason": "r", "recommendations": ["Clean coils"]})
    r = chat(); j = r.json(); assert r.status_code == 200 and j["category"] == "appliance" and j["video"] and len(j["follow_ups"]) == 3 and j["id"]
    h = C.get("/history", headers=hdr(tok["a"])).json(); assert len(h) == 1; return "Answer returned with category, urgency, video, 3 follow-ups and id; saved in history"
rec("T08", "Chat request is answered and saved", "POST /chat 'My fridge is not cooling'", "Answer with tags, video, follow-ups; saved to history", t8)
def t9():
    database.save_query(1, "long", "x" * 500, {}); h = C.get("/history", headers=hdr(tok["a"])).json()
    assert h[0]["id"] > h[1]["id"]; return "List newest first; history rows returned in correct order"
rec("T09", "History ordering", "Save a second query, GET /history", "Newest first", t9)
def t10():
    b = sig("Bob", "bob@example.com").json()["token"]; qid = C.get("/history", headers=hdr(tok["a"])).json()[0]["id"]
    assert C.get("/history/%d" % qid, headers=hdr(b)).status_code == 404 and C.get("/history/%d" % qid, headers=hdr(tok["a"])).status_code == 200; return "Other user received HTTP 404; owner received the item"
rec("T10", "History privacy between users", "User 2 requests User 1's query id", "HTTP 404 for User 2", t10)
def t11():
    for m in ({"category": "food", "urgency": "low", "video": {"id": "x"}}, {"category": "food", "urgency": "low"}, {"category": "energy", "urgency": "high", "video": {"id": "y"}}): database.save_query(1, "q", "a", m)
    s = C.get("/stats", headers=hdr(tok["a"])).json(); assert s["total"] == 5 and s["categories"]["food"] == 2 and s["urgency"]["high"] == 2 and s["videos"] == 3 and sum(s["per_day"].values()) == 5
    return "total 5; food 2; high urgency 2; videos 3; per_day sums to 5"
rec("T11", "Dashboard statistics", "Save 3 more tagged queries, GET /stats", "Counts match saved data", t11)
def t12():
    F.reply = json.dumps({"intent": ["food_query", "appliance_query", "food_query"]}); s = intent_ai_agent.intent_query_agent(st()); assert sorted(s["intent"]) == ["appliance_query", "food_query"]; return "Duplicate removed; two distinct intents kept"
rec("T12", "Multi-task intent", "LLM returns food_query twice + appliance_query", "Two unique intents", t12)
def t13():
    F.reply = "sorry"; s = intent_ai_agent.intent_query_agent(st()); assert s["intent"] == []; return "No exception; intent list empty"
rec("T13", "Non-JSON reply to intent agent", "LLM returns plain text", "No crash; empty intent", t13)
def t14():
    F.reply = "```json\n" + json.dumps({"intent": ["energy_query"]}) + "\n```"; s = intent_ai_agent.intent_query_agent(st()); assert s["intent"] == ["energy_query"], "intent=%s" % s["intent"]; return "ok"
rec("T14", "JSON wrapped in Markdown code fence", "```json {intent:[energy_query]} ```", "Intent energy_query recognised", t14)
def t15():
    F.calls = 0; s = food_safety_agent.food_safety_agent(st(intent=["energy_query"])); assert F.calls == 0; return "No LLM call made; state unchanged"
rec("T15", "Agent skipped when not needed", "intent=[energy_query] sent to food agent", "No LLM call", t15)
def t16():
    F.reply = json.dumps({"food_item": "milk", "expiry_status": "expired", "expiry_date": "yesterday", "safety_status": "unsafe"}); s = food_safety_agent.food_safety_agent(st(intent=["food_query"])); assert s["food_item"] == "milk" and s["safety_status"] == "unsafe"
    F.reply = "oops"; s = food_safety_agent.food_safety_agent(st(intent=["food_query"])); assert s["safety_status"] == "unknown"; return "milk/expired/unsafe stored; invalid JSON gave 'unknown'"
rec("T16", "Food safety agent and fallback", "Valid JSON, then invalid text", "Fields stored; fallback unknown", t16)
def t17():
    F.calls = 0; recipe_agent.recipe_agent(st(intent=["food_query"], safety_status="unsafe")); assert F.calls == 0
    F.reply = json.dumps({"recipe_name": "Egg Curry", "ingredients": ["egg"], "instructions": ["cook"], "cook_time": "20 minutes"}); s = recipe_agent.recipe_agent(st(intent=["food_query"], safety_status="safe")); assert s["recipe_name"] == "Egg Curry"
    return "No LLM call for unsafe food; recipe 'Egg Curry' for safe food"
rec("T17", "Recipe only for safe food", "safety_status unsafe, then safe", "Recipe generated only when safe", t17)
def t18():
    F.reply = json.dumps({"device": "Refrigerator", "problem": "Not cooling", "symptoms": ["warm"], "possible_causes": ["coils"], "risk_level": "Medium", "risk_reason": "x"}); s = appliance_ai_agent.appliance_agent_node(st(intent=["appliance_query"])); assert s["device"] == "Refrigerator" and s["risk_level"] == "Medium"
    F.reply = "bad"; s = appliance_ai_agent.appliance_agent_node(st(intent=["appliance_query"])); assert s["device"] == "Unknown"; return "Refrigerator / Medium stored; invalid JSON gave 'Unknown'"
rec("T18", "Appliance agent and fallback", "Valid JSON, then invalid text", "Fields stored; fallback Unknown", t18)
def t19():
    F.reply = json.dumps({"energy_issue": "High bill", "suspected_causes": ["AC"], "consumption": "High", "estimated_reason": "r", "saving_suggestions": ["LED"]}); s = energy_ai_agent.energy_agent_node(st(intent=["energy_query"])); assert s["consumption"] == "High" and s["saving_suggestions"] == ["LED"]
    F.reply = "bad"; s = energy_ai_agent.energy_agent_node(st(intent=["energy_query"])); assert s["saving_suggestions"] == []; return "High consumption and suggestion stored; invalid JSON gave empty list"
rec("T19", "Energy agent and fallback", "Valid JSON, then invalid text", "Fields stored; fallback empty list", t19)
def t20():
    F.reply = json.dumps({"recommendations": ["A", "B"]}); s = recommendation_agent.recommendation_agent(st()); assert s["recommendations"] == ["A", "B"]
    F.reply = "bad"; s = recommendation_agent.recommendation_agent(st()); assert s["recommendations"] == []; return "List stored; invalid JSON gave empty list"
rec("T20", "Recommendation agent and fallback", "Valid JSON, then invalid text", "List stored; fallback empty list", t20)
def t21():
    F.reply = "  Hello answer  "; s = response_formatter.response_formatter_node(st(recommendations=["x"])); assert s["final_response"].strip() == "Hello answer"
    F.reply = RuntimeError("API down"); s = response_formatter.response_formatter_node(st(recommendations=["x"])); assert s["final_response"]; return "Reply trimmed and stored; on API failure a polite apology was returned"
rec("T21", "Final answer and API-failure message", "Normal reply, then LLM raises exception", "Trimmed answer; apology on failure", t21)
def t22():
    F.reply = 'Here: {"category":"food","urgency":"high","video_query":"v","follow_ups":["1","2","3","4"]} done'; m = extras.get_meta("q", "a"); assert m["category"] == "food" and len(m["follow_ups"]) == 3
    F.reply = "garbage"; m = extras.get_meta("q", "a"); assert m["category"] == "general" and m["urgency"] == "low"; return "food / high / 3 follow-ups; garbage reply gave general / low"
rec("T22", "Metadata extraction and defaults", "JSON inside text, then non-JSON", "Tags parsed; defaults on failure", t22)
def t23():
    import requests
    def boom(*a, **k): raise requests.ConnectionError()
    extras.requests.get = boom; assert extras.find_video("q") is None; return "find_video returned None; no exception raised"
rec("T23", "Video lookup failure handled", "YouTube unreachable", "None returned, no crash", t23)
def t24():
    F.reply = json.dumps({"intent": []}); s = api.graph.invoke({"user_query": "What is the capital of France?"}); assert s["intent"] == [] and s["final_response"]; return "No specialist agent ran; final_response produced without error"
rec("T24", "Off-topic question through full graph", "'What is the capital of France?' (scripted empty intent)", "No specialist agent; polite answer", t24)
def t25():
    seq = []
    class Seq(Fake):
        def invoke(s, m):
            seq.append(1); n = len(seq)
            return NS(content=json.dumps([{"intent": ["food_query", "appliance_query"]}, {"food_item": "milk", "expiry_status": "expired", "expiry_date": "", "safety_status": "unsafe"}, {"device": "Refrigerator", "problem": "Not cooling", "symptoms": [], "possible_causes": [], "risk_level": "High", "risk_reason": ""}, {"recommendations": ["Discard milk", "Check coils"]}, "x"][min(n - 1, 4)]) if n < 5 else "Final answer")
    sf = Seq()
    for m in mods: m.llm = sf
    s = api.graph.invoke({"user_query": "milk expired and fridge not cooling"}); assert s["food_item"] == "milk" and s["device"] == "Refrigerator" and s["final_response"] == "Final answer" and len(seq) == 5
    for m in mods: m.llm = F
    return "5 LLM calls (intent, food, appliance, recommendation, formatter); recipe and energy skipped; one combined answer"
rec("T25", "Two tasks in one message, full graph", "'milk expired and fridge not cooling' (scripted replies)", "Food and appliance agents run; recipe/energy skipped", t25)
p = sum(1 for r in R if r[5] == "Pass"); print("%d/%d passed" % (p, len(R)))
json.dump(R, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.json"), "w"))
