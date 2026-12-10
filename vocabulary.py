"""Natural names for published facts and history queries. Windows come from the keyword table."""
from facts import features, ACCOUNT, CUSTOMER, PAYEE, DEVICE, CARD, OUT

EVENT_NAMES = {
    "login":"LOGIN", "device change":"DEVICE_CHANGE", "sim swap":"SIM_SWAP",
    "password reset":"PASSWORD_RESET", "beneficiary add":"BENEFICIARY_ADD",
    "transfer":"TRANSFER", "mfs cash-out":"MFS_CASHOUT", "card payment":"CARD_TXN",
    "bill payment":"BILL_PAY", "salary credit":"SALARY_CREDIT",
    "incoming remittance":"REMITTANCE_IN", "analyst verdict":"ANALYST_VERDICT",
}

ALIASES = {
    "event type":"event.type", "type of event":"event.type",
    "customer's account":"event.account_id", "customer identifier":"event.customer.id",
    "customer segment":"event.customer.segment", "customer age band":"event.customer.age_band",
    "place where this event was made":"event.geo", "device used":"event.device_id",
    "payee account":"event.counterparty.account_id", "payee's account":"event.counterparty.account_id",
    "date the customer first paid this payee":"event.counterparty.first_seen",
    "mfs agent":"event.agent_id", "card used":"event.card_id", "merchant identifier":"event.merchant.id",
    "source of the salary":"event.source", "remittance source country":"event.source_country",
    "whether the login succeeded":"event.success", "old device":"event.old_device_id",
    "new device":"event.new_device_id", "password reset method":"event.method",
    "saved payee's account":"event.beneficiary.account_id", "saved payee's bank":"event.beneficiary.bank",
    "saved payee's name":"event.beneficiary.name", "referenced sequence number":"event.ref_seq",
    "analyst's verdict":"event.verdict", "available balance before this payment":"account.balance",
    "hour in dhaka":"txn.hour", "whether the location is the customer's home location":"txn.geo_is_home",
    "amount as a percentage of the customer's average monthly outgoing amount":"txn.amount_pct_of_monthly_avg",
    "whether the payee is new":"counterparty.is_new", "days since the customer first paid this payee":"counterparty.first_seen_days",
    "whether the payee is a confirmed fraudster":"counterparty.confirmed_fraud",
    "minutes since the customer last added this payee as a beneficiary":"counterparty.mins_since_beneficiary_add",
    "memo of the latest earlier transfer from the same account":"f.last_memo",
    "memo of the latest earlier transfer or mfs cash-out from the same account":"f.last_out_memo",
    "method of the customer's latest password reset":"f.last_reset_method",
    "new device from the customer's latest device change":"f.new_device",
}
for name,phrase in {"sim_swap":"sim swap","device_change":"device change","reset":"password reset",
                    "login":"successful login","fail":"failed login","out":"outgoing payment"}.items():
    for owner in ("the last ", "the latest ", "the customer's last ", "this account's last "):
        for unit in ("minutes since ", "whole minutes since "):
            ALIASES[unit+owner+phrase] = "f.mins_since_"+name

TYPES = {"LOGIN":"logins","CARD_TXN":"card payments","TRANSFER":"transfers",
         "MFS_CASHOUT":"mfs cash-outs","BILL_PAY":"bill payments"}
KEY = {ACCOUNT:"account", CUSTOMER:"customer", PAYEE:"payee account", DEVICE:"device", CARD:"card"}
DISTINCT = {"agent_id":"agents","device_id":"devices","account_id":"sending accounts","customer.id":"customers"}
WINDOW_NAMES = {}
for name,spec in features.items():
    if spec.window is None:
        continue
    kind = " or ".join(TYPES[t] for t in spec.types)
    kinds = [kind]
    if spec.types == OUT:
        kinds = ["outgoing payments", "outgoing payments (transfers, mfs cash-outs, card payments or bill payments)",
                 "transfers, mfs cash-outs, card payments or bill payments"]
    if spec.filter == "failed": kinds = ["failed logins","unsuccessful logins"]
    if spec.filter == "small": kinds = ["card payments of 100 taka or less","card payments of at most 100 taka"]
    if spec.filter == "big": kinds = ["transfers or mfs cash-outs of at least 10000 taka"]
    if spec.filter == "new": kinds = ["transfers to new payees","transfers to payees never paid before"]
    for kind in kinds:
        subjects = {
            "count":["number of "+kind,"count of "+kind],
            "sum":["sum of amounts of "+kind,"total amount of "+kind],
            "max":["largest amount among "+kind,"maximum amount among "+kind],
            "distinct":["number of different "+DISTINCT.get(spec.column,"values")+" among "+kind],
        }[spec.operation]
        for subject in subjects:
            # Bind the wording to a feature signature. An unsupported window has no entry.
            key = (subject,KEY[spec.key],spec.window,spec.include)
            assert key not in WINDOW_NAMES
            WINDOW_NAMES[key] = name
