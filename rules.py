"""Compile desk English to data, then evaluate the data locally."""
import json
import re
import unicodedata
from functools import lru_cache

from facts import features, resolve
from vocabulary import ALIASES, EVENT_NAMES, WINDOW_NAMES

REASONS = {"account takeover":"ACCOUNT_TAKEOVER","mule activity":"MULE_ACTIVITY",
           "social engineering scam":"SOCIAL_ENGINEERING_SCAM","card testing":"CARD_TESTING",
           "dormant reactivation":"DORMANT_REACTIVATION","no fraud reason":"NONE"}
OPS = {"eq","neq","gt","gte","lt","lte","in","not_in","contains_any","is_missing"}
BUILTINS = "account.balance txn.hour txn.geo_is_home txn.amount_pct_of_monthly_avg counterparty.is_new counterparty.first_seen_days counterparty.confirmed_fraud counterparty.mins_since_beneficiary_add".split()
EVENT_FIELDS = "type amount account_id customer.id customer.segment customer.age_band customer.account_age_days customer.last_active_days customer.avg_monthly_out customer.home_geo geo device_id rail memo counterparty.account_id counterparty.bank counterparty.name counterparty.first_seen agent_id card_id merchant.id merchant.category merchant.country entry_mode biller_category source source_country success old_device_id new_device_id method beneficiary.account_id beneficiary.bank beneficiary.name ref_seq verdict".split()
KEYS = set(BUILTINS) | set(features) | {"event."+key for key in EVENT_FIELDS}
class CompileError(ValueError): pass

def leaf(name, op, value):
    return {"fact":name, "op":op, "value":value}

def threshold(words):
    number = int(re.search(r"-?\d+",words)[0])
    for phrases,op in [(("or more","at least"),"gte"),(("or less","no more than","at most"),"lte"),
                       (("less than",),"lt"),(("more than",),"gt")]:
        if any(p in words for p in phrases): return op,number
    return "eq",number

NUM = r"(?:(?:at least|at most|no more than|more than|less than) )?-?\d+(?: (?:taka|minutes?)(?: ago)?)?(?: or (?:less|more))?"
def local_leaf(clause):
    clause = clause.strip(" .,")
    m = re.fullmatch(r"(?:the |their |this )?(?:customer's )?(?:latest )?sim (?:was swapped|swap was) ("+NUM+r")",clause)
    if m: return leaf("f.mins_since_sim_swap",*threshold(m[1]))
    if re.fullmatch(r"(?:it's |it is )?a transfer to a payee (?:they have|this customer has) never paid before",clause):
        return leaf("counterparty.is_new","eq",True)
    m = re.fullmatch(r"(?:the )?(amount|available balance|account balance|transaction hour) (?:is |equals )?("+NUM+r")(?: taka)?",clause)
    if m: return leaf({"amount":"event.amount","account balance":"account.balance","available balance":"account.balance","transaction hour":"txn.hour"}[m[1]],*threshold(m[2]))
    m = re.fullmatch(r"(?:the|this) account (?:has already sent|already made) ("+NUM+r") outgoing payments? \([^()]+\) in the (\d+) minutes before this one",clause)
    if m:
        key = ("f.out_cnt_60m" if int(m[2]) == 60 else f"f.out_count_{m[2]}m")
        return leaf(key if key in features else "unknown",*threshold(m[1]))
    m = re.fullmatch(r"(?:the|this) customer has failed to log in ("+NUM+r") times in the (\d+) minutes before this (?:event|one)",clause)
    if m:
        key = "f.failed_25m" if int(m[2]) == 25 else f"f.failed_logins_{m[2]}m"
        return leaf(key if key in features else "unknown",*threshold(m[1]))
    m = re.fullmatch(r"(?:the )?number of (failed logins|outgoing payments(?: \([^()]+\))?) (?:for|by|from) (?:this|the same) (customer|account) in the (?:last |previous )?(\d+) minutes(?: before this (?:event|one))? (?:is|equals) ("+NUM+r")",clause)
    if m:
        metric,key,window,comparison = m.groups()
        if metric == "failed logins" and key == "customer":
            name = "f.failed_25m" if window=="25" else f"f.failed_logins_{window}m"
        elif metric.startswith("outgoing payments") and key == "account":
            name = "f.out_cnt_60m" if window=="60" else f"f.out_count_{window}m"
        else:
            name = "unknown"
        return leaf(name if name in features else "unknown",*threshold(comparison))
    raise CompileError("Unrecognised clause")

# Directly named common facts allow new rule IDs, outcomes, thresholds and quoted values.
COMMON = {
    "transaction amount":"event.amount", "taka value of this payment":"event.amount",
    "amount of this payment":"event.amount", "payment value":"event.amount",
    "value of the transaction":"event.amount", "amount in taka":"event.amount",
    "available funds":"account.balance", "available account balance":"account.balance",
    "customer's average monthly outgoing amount":"event.customer.avg_monthly_out",
    "days since the account was opened":"event.customer.account_age_days",
    "days since the customer was last active before tonight":"event.customer.last_active_days",
    "merchant's country code":"event.merchant.country", "payment rail":"event.rail",
    "transfer memo":"event.memo", "transaction memo":"event.memo",
    "minutes since the customer's latest sim swap":"f.mins_since_sim_swap",
    "whole minutes since the last password reset":"f.mins_since_reset",
    "number of minutes since the last device change":"f.mins_since_device_change",
    "amount":"event.amount", "payment amount":"event.amount", "transfer amount":"event.amount",
    "available balance":"account.balance", "account balance":"account.balance",
    "transaction hour":"txn.hour", "hour on the dhaka clock":"txn.hour",
    "memo":"event.memo", "payment memo":"event.memo", "payee's name":"event.counterparty.name",
    "payee's bank":"event.counterparty.bank", "merchant category":"event.merchant.category",
    "merchant's category":"event.merchant.category", "merchant country":"event.merchant.country",
    "merchant's country":"event.merchant.country", "customer's segment":"event.customer.segment",
    "customer's age band":"event.customer.age_band", "transfer rail":"event.rail",
    "card entry mode":"event.entry_mode", "biller category":"event.biller_category",
    "customer's usual city":"event.customer.home_geo", "last reset method":"f.last_reset_method",
    "customer's last password reset method":"f.last_reset_method",
    "customer's latest password reset method":"f.last_reset_method",
    "customer's most recent password reset method":"f.last_reset_method",
    "method of the customer's latest password reset":"f.last_reset_method",
    "method of the customer's most recent password reset":"f.last_reset_method"
}
COMMON.update(ALIASES)
ENUM_VALUES = set("NPSB BEFTN RTGS INTERNAL STUDENT SALARIED BUSINESS ELDERLY EXPAT_FAMILY GENERAL ONLINE POS FRAUD LEGIT".split())
def atom(word,quoted):
    word = word.strip().removeprefix("the number ").removeprefix("the string ")
    if word in quoted: return quoted[word]
    if word in ("true","false"): return word=="true"
    if word=="null": return None
    if re.fullmatch(r"-?\d+",word): return int(word)
    if word in EVENT_NAMES: return EVENT_NAMES[word]
    if word in {"18-25","26-35","36-45","46-59","60+"}: return word
    if word.upper() in ENUM_VALUES: return word.upper()
    raise CompileError("Unknown literal")

def common_leaf(s,quoted):
    s = s.removeprefix("the ")
    match = re.fullmatch(r"(it's|it is|this is) (?:a|an) (.+)",s)
    if match and match[2] in EVENT_NAMES:
        return leaf("event.type","eq",EVENT_NAMES[match[2]])
    match = re.fullmatch(r"(?:it is |it's |the transfer is )?sent by (rtgs|npsb|beftn|internal)",s)
    if match: return leaf("event.rail","eq",match[1].upper())
    if s in ("customer is elderly", "customer is an elderly customer"):
        return leaf("event.customer.segment","eq","ELDERLY")
    if s == "customer is aged 60 or more":
        return leaf("event.customer.age_band","eq","60+")
    if s == "payee has been confirmed as a fraudster":
        return leaf("counterparty.confirmed_fraud","eq",True)
    for phrase,key in COMMON.items():
        if s.startswith(phrase+" "):
            try: return comparison(key,s[len(phrase)+1:],quoted)
            except CompileError: pass
    window = re.fullmatch(
        r"(.+?) (?:of|from|for|by|to|on|with) (?:this|the same) (payee account|customer|account|device|card) "
        r"in the (?:last |previous )?(\d+) minutes(?: before (?:this one|this event))?"
        r"(?:,? (including (?:this one|the current event)|excluding (?:this one|the current event)))? (is .+|equals .+)",s)
    if window:
        subject,key,n,inclusion,tail = window.groups()
        incl = bool(inclusion and inclusion.startswith("including"))
        return comparison(WINDOW_NAMES.get((subject,key,int(n),incl),"unknown"),tail,quoted)
    raise CompileError("Unknown comparison")

def comparison(key,rem,quoted):
    if rem=="is missing or null": return leaf(key,"is_missing",None)
    if re.fullmatch(r"is (one|none) of an empty list of values(?:, which is (?:never|always) true)?",rem):
        return leaf(key,"not_in" if rem.startswith("is none") else "in",[])
    for prefix,op in (("contains any of these, ignoring case: ","contains_any"),
                      ("is none of these: ","not_in"),("is one of these: ","in"),
                      ("is none of ","not_in"),("is one of ","in")):
        if rem.startswith(prefix):
            items = re.split(r",? (?:or|and) |,\s*",rem[len(prefix):])
            return leaf(key,op,[atom(i,quoted) for i in items])
    for prefix,op in (("is not equal to ","neq"),("is something other than ","neq"),
                      ("is equal to ","eq"),("equals ","eq"),("is ","eq")):
        if rem.startswith(prefix):
            literal = rem[len(prefix):]
            if re.fullmatch(NUM+r"(?: taka)?",literal) and op=="eq":
                return leaf(key,*threshold(literal))
            return leaf(key,op,atom(literal,quoted))
    raise CompileError("Unknown comparison")

def local_condition(raw,quoted):
    @lru_cache(maxsize=256)
    def parse(s):
        for fn in (lambda: common_leaf(s,quoted), lambda: local_leaf(s)):
            try: return fn()
            except CompileError: pass
        neg = "it is not the case that "
        if s.startswith(neg):
            return {"not":parse(s[len(neg):])}
        if re.fullmatch(r"all of an empty list of conditions are met(?:, which is always true)?",s):
            return {"all":[]}
        if re.fullmatch(r"any (?:one )?of an empty list of conditions (?:is|are) met(?:, which is never true)?",s):
            return {"any":[]}
        group,body,separator = "all",s,r",\s*(?:and )?| and "
        for prefix,kind,sep in (
            ("both ","all",r",? and "),("either ","any",r",? or (?!more\b|less\b|null\b)"),
            ("all of these: ","all",r",\s*(?:and )?| and "),
            ("any one of these: ","any",r",\s*(?:or )?| or (?!more\b|less\b|null\b)"),
            ("three things come together: ","all",r",\s*(?:and )?| and "),
            ("three things: ","all",r",\s*(?:and )?| and ")):
            if s.startswith(prefix):
                group,body,separator = kind,s[len(prefix):],sep
                break
        # Try boundaries until both sides parse. Quoted strings are protected,
        # and parenthesised descriptions of the outgoing event types stay together.
        for m in re.finditer("(?:"+separator+r")(?![^()]*\))",body):
            left,right = body[:m.start()].strip(),body[m.end():].strip()
            if not left or not right: continue
            try:
                a = parse(left)
                if group=="any" and s.startswith("any one of these: "):
                    try: b = parse("any one of these: "+right)
                    except CompileError: b = parse(right)
                else: b = parse(right)
                return {group:[a,b]}
            except CompileError: pass
        # Accept an undefined noun phrase in a fully understood comparison.
        # Structural words in the subject belong to the grammar, not a new fact.
        if group=="all" and body==s:
            m = re.fullmatch(r"(?:the )?([a-z][a-z '-]*?) (is .+|equals .+)",s)
            if m and not re.search(r"\b(and|or|both|either|that|these)\b",m[1]):
                return comparison("unknown",m[2],quoted)
        raise CompileError("Unrecognised condition")
    cleaned = raw.strip(" ,.:").replace("and on top of both of those either","and either")
    return parse(cleaned)

def local_rule(text):
    # Shield quoted strings before normalising the surrounding English.
    quoted = {}
    def preserve(match):
        label = "@literal"+str(len(quoted))+"@"
        quoted[label] = json.loads(match[0])
        return label
    text = re.sub(r'"(?:[^"\\]|\\.)*"',preserve,text)
    s = " ".join(text.lower().replace("’","'").split())
    stop = "don't check any further rules" in s
    if not stop and "keep checking the rest" not in s: raise CompileError("Unknown stop instruction")
    if s.startswith(("if ","when ")):
        m = re.fullmatch(r"(?:if|when) (.+?)(?:, |\. )(?:then )?((?:approve|hold|decline) it\b.*)",s)
        if not m: raise CompileError("Unknown rule order")
        cond,outcome = m.groups()
    else:
        m = re.fullmatch(r"((?:approve|hold|decline) it\b.+?) (?:when|if) (.+?)(?:\. |, (?:and )?)((?:once that matches, )?(?:don't check any further rules|keep checking the rest).*)",s)
        if not m: raise CompileError("Unknown rule order")
        outcome,cond,tail = m.groups()
        outcome += " "+tail
    decision = outcome.split()[0].upper()
    reason = next((v for k,v in REASONS.items() if k in outcome),None)
    if reason is None: raise CompileError("Unknown reason")
    return {"when":local_condition(cond,quoted),"then":{"decision":decision,"reason":reason,
            "freeze":"freeze the account" in outcome},"stop":stop}

def condition_keys(node):
    if not isinstance(node,dict): raise CompileError("Invalid condition")
    for group in ("all","any","not"):
        if set(node)=={group}:
            if group == "not": return condition_keys(node[group])
            if not isinstance(node[group],list): raise CompileError("Invalid group")
            return set().union(*(condition_keys(item) for item in node[group]))
    if set(node) != {"fact","op","value"} or node["op"] not in OPS or not isinstance(node["fact"],str):
        raise CompileError("Invalid comparison")
    return {node["fact"]}

def checked(rule):
    keys = condition_keys(rule["when"])
    outcome = rule["then"]
    if (outcome["decision"] not in ("APPROVE","HOLD","DECLINE") or outcome["reason"] not in REASONS.values()
        or type(outcome["freeze"]) is not bool or type(rule["stop"]) is not bool):
        raise CompileError("Invalid outcome")
    return rule,keys

@lru_cache(maxsize=512)
def compile_text(text):
    return checked(local_rule(text))

def compile_set(config):
    enabled = sorted((r for r in config["rules"] if r["enabled"]), key=lambda r:(r["priority"],r["id"]))
    return [(r["id"], *compile_text(r["text"])) for r in enabled], config["default"]

def compare(actual,op,wanted):
    if op == "is_missing": return actual is None
    if actual is None: return False
    if op in ("eq","neq"):
        return type(actual) is type(wanted) and ((actual == wanted) == (op == "eq"))
    if op in ("in","not_in"):
        if not isinstance(wanted,list): return False
        return any(type(actual) is type(v) and actual==v for v in wanted) == (op=="in")
    if op == "contains_any":
        if not isinstance(actual,str) or not isinstance(wanted,list) or not all(isinstance(v,str) for v in wanted): return False
        norm = lambda s: unicodedata.normalize("NFC",s).lower()
        return any(norm(v) in norm(actual) for v in wanted)
    if type(actual) is not int or type(wanted) is not int: return False
    return {"gt":actual>wanted,"gte":actual>=wanted,"lt":actual<wanted,"lte":actual<=wanted}[op]

def matches(node,facts):
    if "all" in node: return all(matches(c,facts) for c in node["all"])
    if "any" in node: return any(matches(c,facts) for c in node["any"])
    if "not" in node: return not matches(node["not"],facts)
    return compare(facts.get(node["fact"]),node["op"],node["value"])

def evaluate(night,event):
    rules,default = night.rules
    keys = set().union(*(keys for _,_,keys in rules))
    facts = {k:resolve(k,night,event) for k in keys if k in KEYS}
    decisions, reasons, ids, freeze = [], [], [], False
    for rid,rule,_ in rules:
        if not matches(rule["when"],facts): continue
        outcome = rule["then"]
        decisions.append(outcome["decision"])
        if outcome["reason"] != "NONE" and outcome["reason"] not in reasons: reasons.append(outcome["reason"])
        ids.append(rid)
        freeze |= outcome["decision"] == "DECLINE" and outcome["freeze"]
        if rule["stop"]: break
    rank = ["APPROVE","HOLD","DECLINE"]
    decision = max(decisions,key=rank.index) if ids else default["decision"]
    return decision,reasons or [("NONE" if ids else default["reason"])],ids,freeze,{k:v for k,v in facts.items() if not k.startswith("event.")}
