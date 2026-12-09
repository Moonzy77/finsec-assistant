"""Exact event matching for calibration diagnostics. Candidate labels are not acceptance truth."""
from __future__ import annotations

import hashlib
from collections import Counter
from fractions import Fraction
from .reference import RULES


def _key(obj, valid_ids):
    rule=obj['rule_id']; ids=obj['transaction_ids']
    if rule not in RULES or not isinstance(ids,list) or not ids or any(type(i) is not str for i in ids) or len(set(ids))!=len(ids) or not set(ids)<=valid_ids:
        raise ValueError('Некорректная ссылка события')
    return rule,tuple(sorted(ids))


def _scores(tp,fp,fn):
    def div(a,b): return float(Fraction(a,b)) if b else None
    return {'tp':tp,'fp':fp,'fn':fn,'precision':div(tp,tp+fp),'recall':div(tp,tp+fn),'f1':div(2*tp,2*tp+fp+fn)}


def compare(data: bytes, valid_ids: set[str], truth: dict, prediction: dict, review_queue: dict) -> dict:
    sha=hashlib.sha256(data).hexdigest()
    if any(x.get('dataset_sha256')!=sha for x in (truth,prediction,review_queue)):
        raise ValueError('Несовпадение SHA-256 набора')
    if truth.get('labeling_policy')!='scenario_intent_candidate_v1' or review_queue.get('purpose')!='calibration_only':
        raise ValueError('Инструмент предназначен только для калибровки сценарных кандидатов')
    if prediction.get('status')!='complete': raise ValueError('Неполный анализ не оценивается как полный')
    expected=Counter(_key(e,valid_ids) for e in truth['events'])
    if any(n!=1 for n in expected.values()): raise ValueError('Дубли меток')
    predicted=Counter(_key(e,valid_ids) for e in prediction['events'])
    if not isinstance(prediction.get('engine_id'),str) or not prediction['engine_id']: raise ValueError('Не указан движок')
    ambiguous={_key(e,valid_ids) for e in review_queue['episodes'] if e['category']=='ambiguous_business'}
    results={}; review=[]
    for rule in RULES:
        exp={k for k in expected if k[0]==rule}; pred={k:n for k,n in predicted.items() if k[0]==rule}
        tp=len(exp & pred.keys()); fp=sum(pred.values())-tp; fn=len(exp)-tp
        results[rule]=_scores(tp,fp,fn)
        for key in sorted(exp-pred.keys()): review.append({'rule_id':rule,'transaction_ids':list(key[1]),'kind':'unmatched_scenario_target'})
        for key,n in sorted(pred.items()):
            if key not in exp or n>1:
                review.append({'rule_id':rule,'transaction_ids':list(key[1]),'kind':'ambiguous_business_exact' if key in ambiguous else 'unmatched_prediction_or_duplicate','unmatched_count':n-int(key in exp)})
    micro=_scores(*(sum(x[k] for x in results.values()) for k in ('tp','fp','fn')))
    return {'purpose':'diagnostic_only_not_acceptance','dataset_sha256':sha,'engine_id':prediction['engine_id'],'label_status':review_queue['status'],'per_rule':results,'micro':micro,'duplicate_predictions':sum(n-1 for n in predicted.values()),'review_items':review,'notes':'TP/FP/FN относительно сценарных кандидатов, не независимой разметки. Неоднозначные и случайные совпадения требуют разметчика. Не использовать как основание приёмки или автоматической настройки.'}
