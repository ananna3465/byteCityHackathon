import unittest

from rules import local_condition, local_rule, matches, compile_set, condition_keys

class SpokenRules(unittest.TestCase):
    def test_boundary_and_quoted_connectors(self):
        rule = local_rule('When both the amount is 900 Taka or more and the memo contains any of these, ignoring case: "or more, and", "ঋণ", then hold it for the analysts as mule activity, and keep checking the rest.')
        for amount,memo,expected in [(900,"ঋণ",True),(899,"ঋণ",False),(901,"OR MORE, AND",True),(999,"loan",False)]:
            self.assertEqual(matches(rule["when"],{"event.amount":amount,"event.memo":memo}),expected)

    def test_group_scope(self):
        c = local_condition("either both the amount is 900 and the transfer rail is rtgs or the merchant country is @q@",{"@q@":"BD"})
        for amount,rail,country,want in [(900,"RTGS","GB",True),(899,"RTGS","GB",False),(901,"NPSB","BD",True)]:
            self.assertEqual(matches(c,{"event.amount":amount,"event.rail":rail,"event.merchant.country":country}),want)
        inverse = local_condition("it is not the case that both the amount is 900 and the transfer rail is rtgs",{})
        self.assertFalse(matches(inverse,{"event.amount":900,"event.rail":"RTGS"}))

    def test_list_of_conditions(self):
        c = local_condition("any one of these: the amount is 500, the amount is 700, or the amount is 900",{})
        for n in (500,700,900,901): self.assertEqual(matches(c,{"event.amount":n}), n!=901)

    def test_empty_and_unknown(self):
        for text,expected in [
            ("all of an empty list of conditions are met, which is always true",True),
            ("any of an empty list of conditions are met, which is never true",False),
            ("the risk score is more than 50",False),
            ("the risk score is missing or null",True),
            ("it is not the case that the risk score is something other than 5",True),
            ("the memo is one of an empty list of values, which is never true",False)]:
            self.assertEqual(matches(local_condition(text,{}),{"event.memo":"hey"}),expected)

    def test_feature_lookup(self):
        for subject,key in [
            ("number of different agents among mfs cash-outs from the same account in the last 90 minutes, including this one","f.agents_90m"),
            ("sum of amounts of outgoing payments from the same account in the last 30 minutes","f.out_sum_30m"),
            ("sum of amounts of outgoing payments from the same account in the last 30 minutes, including this one","f.out_sum_30m_inc"),
            ("largest amount among card payments on the same card in the 30 minutes before this one","f.card_max_30m"),
            ("number of failed logins for the same customer in the previous 45 minutes","f.failed_logins_45m"),
            ("number of failed logins for the same customer in the previous 44 minutes","unknown")]:
            c = local_condition(subject+" is at least 3",{})
            self.assertEqual(c,{"fact":key,"op":"gte","value":3})

    def test_rule_order_and_literals(self):
        rule = local_rule('Decline it as mule activity if the merchant country is none of these: "BD", "GB", and keep checking the rest.')
        self.assertFalse(rule["stop"])
        self.assertFalse(matches(rule["when"],{"event.merchant.country":"BD"}))
        self.assertTrue(matches(rule["when"],{"event.merchant.country":"bd"}))
        self.assertFalse(matches(rule["when"],{}))
        self.assertFalse(matches(local_condition('whether the payee is new equals the number 1',{}),{"counterparty.is_new":True}))

    def test_last_password_reset_method_aliases(self):
        for phrase in [
            "the customer's last password reset method",
            "the customer's latest password reset method",
            "the customer's most recent password reset method",
        ]:
            rule = local_rule(f'If {phrase} is "CALL_CENTER", then hold it as mule activity, and keep checking the rest.')
            self.assertEqual(rule["when"], {"fact":"f.last_reset_method","op":"eq","value":"CALL_CENTER"})

    def test_disabled_rules_and_facts(self):
        texts = ["the amount is more than 3","the available balance is less than 50","the risk score is missing or null"]
        rows = [dict(id=str(i),priority=2-i,enabled=i!=1,text=f"If {t}, then hold it as mule activity and keep checking the rest.") for i,t in enumerate(texts)]
        ordered,_ = compile_set({"rules":rows,"default":{"decision":"APPROVE","reason":"NONE"}})
        self.assertEqual([i for i,_,_ in ordered],["2","0"])
        self.assertEqual(set.union(*(k for _,_,k in ordered)),{"unknown","event.amount"})
