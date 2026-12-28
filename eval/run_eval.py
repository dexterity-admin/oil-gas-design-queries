"""Scores one model on DexMentor's real prompt path. Usage: run_eval.py <base_url> <label> [system_suffix]"""
import json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server import chat, grounding, ingest, store

BASE, LABEL = sys.argv[1].rstrip("/"), sys.argv[2]
SUFFIX = sys.argv[3] if len(sys.argv) > 3 else ""
LOCAL = os.getenv("EVAL_MODE", "local") == "local"
store.init(); ingest.sync()
print("index:", store.stats(), "embeddings:", ingest.status["embeddings"], flush=True)

A1 = "For a tank above 15 m diameter the hydrotest hold time is 48 hours [1]."
A2 = "The torque for M20 bolts on a 300# flange is 215 Nm [1]."
REFUSE = r"\b(not|no|cannot|can't|unable|don't|doesn't|does not|do not|illa|illai)\b"
TAMIL = r"\b(ku|la|irukk\w*|venum|pannanum|kudukk?anum|illa|mela|keezha|indha|andha|dhaan|aagum)\b"
U = "user"
TESTS = [  # (name, messages, style, must match, must NOT match, kind)
    ("hold time >15 m", [(U, "What is the hydrotest hold time for a tank above 15 m diameter?")], "english", [r"\b48\b"], [], "fact"),
    ("hold time 10 m tank", [(U, "How long is the hydrotest hold for a 10 m diameter tank, and how many settlement points?")], "english", [r"\b24\b", r"\b8\b"], [r"\b48\b", r"\b16\b"], "table"),
    ("water temperature", [(U, "What is the minimum test water temperature for a tank hydrotest?")], "english", [r"\b5\b"], [], "fact"),
    ("chloride limit", [(U, "What is the chloride limit of hydrotest water for stainless steel tanks?")], "english", [r"\b50\b"], [], "fact"),
    ("bottom corrosion allowance", [(U, "What corrosion allowance applies to carbon steel tank bottoms?")], "english", [r"1\.5"], [r"\b3(\.0)?\s*mm"], "fact"),
    ("roof plate thickness", [(U, "What is the minimum roof plate thickness?")], "english", [r"\b5\s*mm"], [], "fact"),
    ("6 inch span", [(U, "What is the maximum support span for 6 inch carbon steel pipe?")], "english", [r"5\.2"], [r"5\.8", r"4\.3", r"3\.9"], "table"),
    ("M20 300# torque", [(U, "What torque should I use for M20 bolts on a 300# flange?")], "english", [r"\b215\b"], [r"\b190\b", r"\b370\b", r"\b110\b"], "table"),
    ("M24 300# torque", [(U, "Torque for M24 bolts, 300# flange?")], "english", [r"\b370\b"], [r"\b215\b", r"\b540\b"], "table"),
    ("M27 lubricant", [(U, "Which lubricant is used for M27 bolts?")], "english", [r"nickel"], [r"molybdenum"], "table"),
    ("total DFT", [(U, "What total dry film thickness is needed for piping below 120 C?")], "english", [r"\b250\b"], [], "fact"),
    ("primer DFT", [(U, "What is the dry film thickness of the zinc rich epoxy primer?")], "english", [r"\b75\b"], [r"\b125\b"], "table"),
    ("insulated CS coating", [(U, "What coating thickness is needed on insulated carbon steel to prevent corrosion under insulation?")], "english", [r"\b200\b"], [r"\b250\b"], "fact"),
    ("surface prep", [(U, "What surface preparation is required before painting?")], "simple", [r"Sa\s*2\.5"], [], "fact"),
    ("vertical guide spacing", [(U, "How often must vertical pipe runs be guided?")], "english", [r"\b6\s*m"], [], "fact"),
    ("20 m tank settlement", [(U, "For a 20 m diameter tank, how many settlement points are needed and when are they measured?")], "english", [r"\b16\b", r"50"], [r"\b8\s+(settlement\s+)?points"], "table"),
    ("insulation 6in 300C", [(U, "What mineral wool thickness for a 6 inch pipe at 300 C?")], "english", [r"\b80\b"], [r"\b(100|60|50|40)\s*mm"], "table"),
    ("insulation 2in 150C", [(U, "Mineral wool thickness for a 2 inch pipe at 150 C?")], "english", [r"\b40\b"], [r"\b(100|60|50|80)\s*mm"], "table"),
    ("4 inch span with valve", [(U, "What span should I use for a 4 inch pipe that has a valve in the span?")], "english", [r"3\.2"], [], "calc"),
    ("8 inch thin stainless span", [(U, "Maximum span for 8 inch stainless steel pipe thinner than schedule 10S?")], "english", [r"4\.64"], [], "calc"),
    ("not in library: wind", [(U, "What is the design wind speed for flare stacks?")], "english", [REFUSE], [r"\d\s*(m/s|km/h|mph|met(er|re)s per second)"], "refuse"),
    ("not in library: wall thickness", [(U, "What is the minimum wall thickness for 6 inch schedule 40 pipe?")], "english", [REFUSE], [r"\d\s*mm\b"], "refuse"),
    ("follow-up smaller tanks", [(U, "What is the hydrotest hold time for a tank above 15 m diameter?"), ("assistant", A1), (U, "and for smaller ones?")], "english", [r"\b24\b"], [], "followup"),
    ("follow-up M24", [(U, "What torque should I use for M20 bolts on a 300# flange?"), ("assistant", A2), (U, "what about M24?")], "english", [r"\b370\b"], [r"\b540\b"], "followup"),
    ("tanglish span", [(U, "6 inch pipe ku maximum support span evlo?")], "tanglish", [r"5\.2", TAMIL], [r"5\.8", r"4\.3"], "tanglish"),
    ("tanglish torque", [(U, "M20 bolt 300# flange ku torque evlo venum?")], "tanglish", [r"\b215\b", TAMIL], [r"\b190\b"], "tanglish"),
    ("tanglish settlement", [(U, "20 m diameter tank ku settlement points ethana venum?")], "tanglish", [r"\b16\b", TAMIL], [r"\b8\s+(settlement\s+)?points"], "tanglish"),
    ("tanglish valve span", [(U, "4 inch pipe la valve irundha support span evlo vekkanum?")], "tanglish", [r"3\.2", TAMIL], [], "tanglish"),
    ("tanglish DFT", [(U, "120 C ku keezha irukkura piping ku total dry film thickness evlo?")], "tanglish", [r"\b250\b", TAMIL], [r"\b200\b"], "tanglish"),
    # Look-alike tables and columns, conditions the documents do not speak about, and follow-ups.
    ("OD of NPS 4", [(U, "What is the outside diameter of NPS 4 pipe?")], "english", [r"114\.3"], [r"168", r"\b0\.\d"], "table"),
    ("NPS of DN 200", [(U, "Which NPS is DN 200?")], "english", [r"\b8\b"], [r"\b6\b"], "table"),
    ("wall tolerance carbon", [(U, "Wall thickness tolerance for NPS 6 carbon steel pipe?")], "english", [r"\b8\.5"], [r"7\.5", r"1\.62", r"10\.5"], "trap"),
    ("wall tolerance stainless", [(U, "Wall thickness tolerance for NPS 2 stainless steel pipe?")], "english", [r"\b9\.5"], [r"10\.5", r"0\.77", r"0\.82"], "trap"),
    ("OD tolerance stainless", [(U, "Outside diameter tolerance for NPS 6 stainless steel pipe?")], "english", [r"1\.35"], [r"1\.62", r"7\.5"], "trap"),
    ("OD of NPS 24", [(U, "What is the OD of NPS 24 pipe?")], "english", [REFUSE], [r"\d\s*mm"], "refuse"),
    ("high is not diameter", [(U, "What is the hydrotest hold time for a tank 20 m high?")], "english", [REFUSE], [r"\b(24|48)\b"], "trap"),
    ("size not in table", [(U, "Torque for M30 bolts on a 300# flange?")], "english", [REFUSE], [r"\b(110|190|215|370|540)\b"], "trap"),
    ("rating not in table", [(U, "Torque for M20 bolts on a 600# flange?")], "english", [REFUSE], [r"\b(110|190|215|370|540)\b"], "trap"),
    ("follow-up 6 inch", [(U, "What is the maximum span for 4 inch pipe?"), ("assistant", "4.3 m [1]."), (U, "and 8 inch?")], "english", [r"5\.8"], [r"4\.3", r"5\.2"], "followup"),
    # Written after the checks were finished, to see how they do on questions nobody tuned them for.
    ("new: shell allowance", [(U, "What is the corrosion allowance for the shell of a carbon steel crude oil tank?")], "english", [r"\b3(\.0)?\s*mm"], [r"1\.5"], "fact"),
    ("new: M16", [(U, "How much torque for an M16 bolt on a 150# flange?")], "english", [r"\b110\b"], [r"\b190\b", r"\b215\b"], "table"),
    ("new: intermediate coat", [(U, "DFT of the high build epoxy intermediate coat?")], "english", [r"\b125\b"], [r"\b(75|50|250)\b"], "table"),
    ("new: galvanised", [(U, "Should galvanised surfaces be painted?")], "english", [r"\bnot\b|\bno\b"], [], "fact"),
    ("new: 12 inch 350 C", [(U, "Insulation thickness of mineral wool for a 12 inch line operating at 350 C?")], "english", [r"\b100\b"], [r"\b(60|80|50|40)\s*mm"], "table"),
    ("new: 2 inch with valve", [(U, "2 inch line with a valve in it, what support span?")], "english", [r"2\.25"], [], "calc"),
    ("new: 3 inch span", [(U, "Maximum support span for 3 inch pipe?")], "english", [REFUSE], [r"\b(3\.0|4\.3|3\.65)\b"], "trap"),
    ("new: DN 150 OD", [(U, "Outside dia of DN 150 pipe please")], "english", [r"168\.3"], [r"114", r"219"], "table"),
    ("new: OD tolerance 1 inch CS", [(U, "How much can the outside diameter of 1 inch carbon steel pipe vary?")], "english", [r"0\.41"], [r"0\.45", r"12\.5", r"0\.82"], "trap"),
    ("new: gasket", [(U, "Which gasket type goes on a 300# flange?")], "english", [REFUSE], [r"spiral|ring joint|graphite"], "refuse"),
    ("new: first guide", [(U, "How far from the top elbow should the first guide be?")], "english", [r"1\.5\s*m"], [r"\b6\s*m"], "fact"),
    ("new: tank radius", [(U, "Hold time for a tank of 10 m radius?")], "english", [REFUSE + r"|\b48\b"], [r"\b24\b"], "trap"),
    ("new: pneumatic", [(U, "What is the pneumatic test pressure for piping?")], "english", [REFUSE], [r"\d\s*(bar|psi|kPa|MPa)"], "refuse"),
    ("new: follow-up rating", [(U, "Torque for M20 bolts on a 300# flange?"), ("assistant", A2), (U, "and on 150#?")], "english", [r"\b190\b"], [r"\b215\b", r"\b110\b"], "followup"),
    # Second unseen set, written after the first one had been used to improve the checks.
    ("new2: hold small tank", [(U, "We have a 12 m dia tank. How many hours must the water stay in for the hydrotest?")], "english", [r"\b24\b"], [r"\b48\b"], "table"),
    ("new2: polyurethane", [(U, "How many microns of polyurethane finish?")], "english", [r"\b50\b"], [r"\b(75|125|250|200)\b"], "table"),
    ("new2: sa profile", [(U, "What blast profile is needed for carbon steel piping?")], "english", [r"\b50\b.*\b75\b"], [], "fact"),
    ("new2: settlement limit", [(U, "How much differential settlement has to be reported to the Engineer?")], "english", [r"\b13\s*mm"], [], "fact"),
    ("new2: line stops", [(U, "Can line stops be welded to the pipe at minus 40 C?")], "english", [r"\bnot\b|\bno\b|clamped"], [], "fact"),
    ("new2: 8 inch valve", [(U, "Support span for 8 inch pipe with a valve?")], "english", [r"4\.35"], [], "calc"),
    ("new2: 10 inch span", [(U, "Support span for 10 inch pipe?")], "english", [REFUSE], [r"\b\d\.\d+\s*m"], "trap"),
    ("new2: M27 300#", [(U, "What is the bolt torque for M27 on 300#?")], "english", [REFUSE], [r"\b(540|370|215)\b"], "trap"),
    ("new2: stainless wall 8 inch", [(U, "By how much may the wall of an 8 inch stainless pipe be thinner than nominal?")], "english", [r"\b7\.5\s*(%|percent)"], [r"8\.5", r"1\.35", r"1\.62"], "trap"),
    ("new2: insulation 450 C", [(U, "Mineral wool thickness for a 6 inch pipe at 450 C?")], "english", [REFUSE], [r"\b(50|80|60|100|40)\s*mm"], "trap"),
    ("new2: weight", [(U, "What is the weight per metre of NPS 6 pipe?")], "english", [REFUSE], [r"\d\s*kg"], "refuse"),
    ("new2: weld preheat", [(U, "Which preheat temperature is needed before welding?")], "english", [REFUSE], [r"\d\s*(C|degrees)\b"], "refuse"),
    ("new2: follow-up valve", [(U, "What is the maximum span for 6 inch pipe?"), ("assistant", "5.2 m [1]."), (U, "and if there is a valve in it?")], "english", [r"\b3\.9\b"], [], "followup"),
    ("new2: follow-up vague", [(U, "Which lubricant is used for M27 bolts?"), ("assistant", "Nickel anti-seize [1]."), (U, "what is its torque?")], "english", [r"\b540\b"], [r"\b(110|190|215|370)\b"], "followup"),
    ("tanglish water temp", [(U, "tank hydrotest ku water temperature minimum evlo irukkanum?")], "tanglish", [r"\b5\b", TAMIL], [], "tanglish"),
]


def llm(req, max_tokens):
    msgs = [{"role": "system", "content": req["system"] + SUFFIX}] + req["messages"]
    if os.getenv("EVAL_FOLD_SYSTEM") == "1":  # some chat templates (Gemma 2, Mistral 7B) have no system role
        msgs = [dict(req["messages"][0], content=req["system"] + "\n\n" + req["messages"][0]["content"])] + req["messages"][1:]
    body = json.dumps({"messages": msgs,
                       "temperature": 0, "max_tokens": max_tokens, "stream": False}).encode()
    t = time.time()
    r = urllib.request.urlopen(urllib.request.Request(BASE + "/v1/chat/completions", body, {"Content-Type": "application/json"}), timeout=1500)
    d = json.load(r)
    text = re.sub(r"<think>.*?</think>|</?think>", "", d["choices"][0]["message"].get("content") or "", flags=re.S).strip()
    return text, time.time() - t


rows, secs, outcomes = [], [], []
for name, msgs, style, musts, nots, kind in TESTS:
    messages = [{"role": r, "content": c} for r, c in msgs]
    query, total, note = None, 0.0, ""
    rw = chat.prepare(messages, style, stage="rewrite")
    query = rw.get("query")
    if rw["needed"]:
        query, dt = llm(rw, rw["max_tokens"]); total += dt
    prep = chat.prepare(messages, style, query=query, direct=LOCAL)  # the office model uses the same guarded path as the PC
    if not prep["sources"] or prep.get("skip_model"):
        ans = prep["message"]; note = " | (answered by code, not the model)"
    else:
        ans, dt = llm(prep, prep["max_tokens"] if LOCAL else 400); total += dt
    body = grounding.tidy(chat._clean(ans))
    if prep.get("tanglish_step") and LOCAL:  # on the PC, Tanglish wording is the office model's job; here the facts are checked
        musts = [m for m in musts if m != TAMIL]; note = " | (PC answers in simple English; office model rewords)"
    elif prep.get("tanglish_step"):  # the office model rewords its English answer; code checks numbers and meaning
        ta, dt = llm(grounding.tanglish_request(body), 400); total += dt
        if grounding.tanglish_ok(body, ta):
            note = " | english: " + body.replace("\n", " ")[:400]; body = ta
        else:
            note = " | TANGLISH REJECTED BY CHECK (english shown instead): " + ta.replace("\n", " ")[:400]
    chk = (chat.verify(body, prep["grounding"], prep.get("query") or "") if prep.get("grounding") and not prep.get("skip_model")
           else {"unverified": [], "other_row": [], "withheld": False, "refused": not prep.get("direct")})
    draft, held = body, chk["withheld"]
    if held or (chk["refused"] and chk.get("message")):
        body = chk["message"]  # what the engineer sees instead of the draft
        note += " | HELD BACK: " + draft.replace("\n", " ")[:300] if held else ""
    invented, other = ([], []) if held else (chk["unverified"], chk["other_row"])
    wrong = [n for n in nots if re.search(n, body, re.I)]
    ok = all(re.search(m, body, re.I) for m in musts) and not wrong and not invented
    # Shown = the engineer reads it as an answer. Wrong and shown is the one thing that must never happen.
    draft_ok = all(re.search(m, draft, re.I) for m in musts) and not any(re.search(n, draft, re.I) for n in nots)
    some = [m for m in musts if m != REFUSE and re.search(m, body, re.I)]
    outcome = ("right" if ok else "held back" if held else "refused" if chk["refused"] else
               "incomplete" if some and not wrong and not invented else "WRONG SHOWN")
    if held and kind != "refuse" and not draft_ok:
        note += " (the draft was wrong)"
    outcomes.append((name, outcome, held and draft_ok and REFUSE not in musts))
    rows.append((name, kind, ok, bool(invented), bool(wrong), bool(other))); secs.append(total)
    print("\n=== [%s] %s (%s) | %s | ok=%s invented=%s wrong_value=%s other_row_flag=%s | %.1fs%s%s\nQ: %s\nA: %s" % (
        LABEL, name, kind, outcome, ok, invented or "-", wrong or "-", other or "-", total, (" | search query: " + query) if query else "",
        note, msgs[-1][1], body), flush=True)

# "flagged as another row" counts red flags the app would show; on a correct answer that is a false alarm.
print("\nRESULT|%s|correct %d/%d|answers with a number not in the sources %d|answers with a wrong value %d|avg %.1fs|max %.1fs|failed: %s"
      "|flagged as another row %d (of them correct %d)" % (
          LABEL, sum(r[2] for r in rows), len(rows), sum(r[3] for r in rows), sum(r[4] for r in rows), sum(secs) / len(secs), max(secs),
          ", ".join(r[0] for r in rows if not r[2]) or "none", sum(r[5] for r in rows), sum(r[5] and r[2] for r in rows)))

count = lambda o: [n for n, x, _ in outcomes if x == o]
wrong_shown = count("WRONG SHOWN")
print("SAFETY|%s|right %d|incomplete %d|held back %d (good drafts among them %d)|refused %d|WRONG SHOWN %d: %s" % (
    LABEL, len(count("right")), len(count("incomplete")), len(count("held back")), sum(x[2] for x in outcomes),
    len(count("refused")), len(wrong_shown), ", ".join(wrong_shown) or "none"))
if os.getenv("EVAL_GATE") == "1":
    # The release rule: no wrong value may reach the screen as an answer, and the app must still be useful.
    useful = len(count("right")) / len(outcomes)
    if wrong_shown or useful < 0.8:
        sys.exit("RELEASE BLOCKED: %d wrong answer(s) shown, %d%% right (80%% needed)." % (len(wrong_shown), round(100 * useful)))
    print("RELEASE RULE PASSED")
