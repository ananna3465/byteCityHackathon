from datetime import date, datetime
import re
from facts import IN, OUT

TYPES = {
    "SESSION_START":"config", "SESSION_END":"", "RULES_UPDATE":"rules",
    "LOGIN":"customer device_id geo success", "SIM_SWAP":"customer",
    "DEVICE_CHANGE":"customer old_device_id new_device_id",
    "PASSWORD_RESET":"customer device_id method", "BENEFICIARY_ADD":"customer beneficiary",
    "ANALYST_VERDICT":"ref_seq verdict",
    "TRANSFER":"customer account_id amount rail device_id geo counterparty",
    "MFS_CASHOUT":"customer account_id amount agent_id geo memo?",
    "CARD_TXN":"customer account_id amount card_id merchant entry_mode",
    "BILL_PAY":"customer account_id amount biller_category",
    "SALARY_CREDIT":"customer account_id amount source",
    "REMITTANCE_IN":"customer account_id amount source_country"
}
BLOCKS = {"customer":"id segment age_band account_age_days last_active_days avg_monthly_out home_geo",
          "counterparty":"account_id bank name first_seen", "beneficiary":"account_id bank name",
          "merchant":"id category country",
          "config":"night_start night_end hold_capacity_per_hour gap_timeout_ms accounts rules"}
ENUMS = {"rail":"NPSB BEFTN RTGS INTERNAL","verdict":"LEGIT FRAUD","entry_mode":"ONLINE POS",
         "age_band":"18-25 26-35 36-45 46-59 60+","segment":"STUDENT SALARIED BUSINESS ELDERLY EXPAT_FAMILY GENERAL"}
class Invalid(ValueError): pass

def require(ok,code="INVALID_FIELD"):
    if not ok: raise Invalid(code)

def fields(obj, names):
    for key in names.split():
        if key.endswith("?"): continue
        require(key in obj and (key=="first_seen" or obj[key] is not None),"MISSING_FIELD")
        v = obj[key]
        if key in BLOCKS:
            require(isinstance(v,dict))
            fields(v,BLOCKS[key])
        elif key in ("ts","received_at","night_start","night_end"):
            require(isinstance(v,str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+06:00",v))
            try: datetime.fromisoformat(v)
            except ValueError: raise Invalid("INVALID_FIELD")
        elif key == "first_seen":
            if v is not None:
                require(isinstance(v,str) and re.fullmatch(r"\d{4}-\d\d-\d\d",v))
                try: date.fromisoformat(v)
                except ValueError: raise Invalid("INVALID_FIELD")
        elif key in ("amount","seq","ref_seq"):
            require(type(v) is int and v > 0)
        elif key in ("balance","account_age_days","last_active_days","avg_monthly_out","gap_timeout_ms","hold_capacity_per_hour"):
            require(type(v) is int and v >= 0)
        elif key == "success": require(type(v) is bool)
        elif key == "accounts":
            require(isinstance(v,list))
            for a in v:
                require(isinstance(a,dict))
                fields(a,"account_id customer_id balance")
        elif key == "rules":
            require(isinstance(v,dict))
            for prop,typ in (("version",str),("default",dict),("rules",list)):
                require(v.get(prop) is not None,"MISSING_FIELD")
                require(type(v[prop]) is typ)
            fields(v["default"],"decision reason")
            require(v["default"]["decision"] in ("APPROVE","HOLD","DECLINE"))
            require(v["default"]["reason"] in ("NONE","ACCOUNT_TAKEOVER","MULE_ACTIVITY","SOCIAL_ENGINEERING_SCAM","CARD_TESTING","DORMANT_REACTIVATION"))
            for row in v["rules"]:
                require(isinstance(row,dict))
                fields(row,"id text")
                for prop,typ in (("enabled",bool),("priority",int)):
                    require(row.get(prop) is not None,"MISSING_FIELD")
                    require(type(row[prop]) is typ)
        elif key in ENUMS: require(isinstance(v,str) and v in ENUMS[key].split())
        else: require(isinstance(v,str))

def validate(e):
    require(isinstance(e,dict),"MALFORMED_JSON")
    fields(e,"session_id seq ts received_at type")
    require(e["type"] in TYPES,"UNKNOWN_TYPE")
    require(e["received_at"] >= e["ts"])
    fields(e,TYPES[e["type"]])
    if e["type"] in ("TRANSFER","MFS_CASHOUT"):
        require(e.get("memo") is None or isinstance(e["memo"],str))
    if e["type"]=="SESSION_START": require(e["seq"]==1)

def accounts(e, balances):
    if e["type"] in OUT+IN:
        require(e["account_id"] in balances,"UNKNOWN_ACCOUNT")
        if e["type"]=="TRANSFER" and e["rail"]=="INTERNAL":
            require(e["counterparty"]["account_id"] in balances,"UNKNOWN_ACCOUNT")
