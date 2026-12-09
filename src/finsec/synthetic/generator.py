"""Standalone calibration candidate generator; no dependency on finsec analysis.
All actors are fictitious.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = '1.1.0-candidate.1'
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
DAYS = 90
FIELDS = ('transaction_id', 'timestamp', 'sender_id', 'receiver_id', 'amount', 'currency', 'description', 'sender_name', 'receiver_name')
SCENARIOS = ('large_invoice', 'staged_invoice', 'settlement_chain', 'circular_accounts', 'exceptional_batch', 'duplicate_invoice', 'routine_batch', 'regular_installments', 'agent_settlement', 'refund_chain', 'recurring_invoice')
RULES = dict(zip(SCENARIOS[:6], ('R-01','R-02','R-03','R-04','R-05','R-07')))
AMBIGUOUS_RULES = dict(zip(SCENARIOS[6:], ('R-05','R-02','R-03','R-04','R-07')))
DESCRIPTIONS = ('Оплата по договору', 'Оплата услуг', 'Поставка товара', 'Расчёт по счёту', 'Оплата работ')
ROLES = ('Магазин', 'Поставщик', 'Подрядчик', 'Агент', 'Сервис', 'Производитель')

@dataclass(frozen=True, slots=True)
class GeneratorSpec:
    size: int
    seed: int
    scenario_ids: tuple[str, ...] = SCENARIOS
    generator_version: str = VERSION

    def __post_init__(self):
        if type(self.size) is not int or not 1 <= self.size <= 10000:
            raise ValueError('size: целое число 1..10000')
        if type(self.seed) is not int:
            raise ValueError('seed: целое число')
        if not isinstance(self.scenario_ids, (list, tuple)) or any(type(x) is not str for x in self.scenario_ids):
            raise ValueError('scenario_ids: список строк')
        if len(set(self.scenario_ids)) != len(self.scenario_ids) or not set(self.scenario_ids) <= set(SCENARIOS):
            raise ValueError('scenario_ids: неизвестный или повторный сценарий')
        if self.generator_version != VERSION:
            raise ValueError('Неподдерживаемая версия генератора')
        object.__setattr__(self, 'scenario_ids', tuple(self.scenario_ids))

@dataclass(frozen=True, slots=True)
class Payment:
    at: datetime
    sender: int
    receiver: int
    minor: int
    description: str

@dataclass(frozen=True, slots=True)
class Episode:
    name: str
    rows: tuple[Payment, ...]
    target_indices: tuple[int, ...]
    rationale: str

@dataclass(frozen=True, slots=True)
class Generated:
    csv_bytes: bytes
    ground_truth: dict
    review_queue: dict


def _json(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')


class _Economy:
    def __init__(self, spec: GeneratorSpec):
        self.r = random.Random(spec.seed)
        self.size = spec.size
        self.n = max(18, min(210, 12 + spec.size // 25))
        self.roles = [self.r.randrange(len(ROLES)) for _ in range(self.n)]
        self.scale = [self.r.choice((900, 2500, 8000, 25000, 85000, 220000)) for _ in range(self.n)]
        self.partners = [self.r.sample([j for j in range(self.n) if j != i], self.r.randint(2, 6)) for i in range(self.n)]
        self.names = [f'{ROLES[self.roles[i]]} {i+1:03d} (синт.)' for i in range(self.n)]

    def at(self, day: int, hour: int | None = None) -> datetime:
        return START + timedelta(days=day, hours=self.r.randint(8, 18) if hour is None else hour, minutes=self.r.randrange(60), seconds=self.r.randrange(60))

    def price(self, actor: int) -> int:
        # Economic size, with heterogeneous invoice amounts and non-zero kopecks.
        return self.scale[actor] * self.r.randint(35, 185) + self.r.randrange(100)

    def pay(self, t: datetime, a: int, b: int, amount: int | None = None, text: str | None = None) -> Payment:
        return Payment(t, a, b, self.price(a) if amount is None else amount, self.r.choice(DESCRIPTIONS) if text is None else text)

    def ordinary(self, n: int) -> list[Payment]:
        """Recurring contracts plus working-day invoice activity; no rule-aware rejection."""
        r = self.r
        calendar = []
        for a in range(self.n):
            for b in self.partners[a][:2]:
                start = r.randrange(7)
                cadence = r.choice((7, 14, 30))
                amount = self.price(a)
                for day in range(start, DAYS, cadence):
                    calendar.append(self.pay(self.at(day), a, b, amount, 'Оплата по договору'))
        # Select complete individual invoices; recurring chains can be incompletely observed.
        r.shuffle(calendar)
        rows = calendar[: n * 2 // 5]
        while len(rows) < n:
            a = r.randrange(self.n)
            b = r.choice(self.partners[a]) if r.random() < .85 else r.choice([i for i in range(self.n) if i != a])
            day = r.randrange(DAYS)
            if (START + timedelta(days=day)).weekday() >= 5 and r.random() < .8:
                day = max(0, day - 1)
            # End-of-month activity / peak season; not based on rule windows.
            if r.random() < .22:
                day = r.choice((27, 28, 29, 55, 56, 57, 84, 85, 86))
            rows.append(self.pay(self.at(day), a, b))
        return rows

    def episode(self, name: str) -> Episode:
        r = self.r
        a, b, c, d = r.sample(range(self.n), 4)
        t = self.at(r.randint(17, 81))
        p = self.pay
        rows: list[Payment] = []
        target: tuple[int, ...]
        # Events are labeled by originating economic scenario, not by rule results.
        if name == 'large_invoice':
            # Ordinary procurement history followed by extraordinary equipment purchase.
            for day in sorted(r.sample(range(3, 29), r.randint(3, 12)), reverse=True):
                rows.append(p(t-timedelta(days=day), a, r.choice(self.partners[a])))
            rows.append(p(t, a, b, r.choice((45000, 120000, 360000, 850000, 2400000))*100 + r.randrange(100), 'Оплата оборудования'))
            target = (len(rows)-1,)
            rationale = 'Отдельная капитальная закупка на фоне текущих расходов; признак, не обвинение.'
        elif name in ('staged_invoice','regular_installments'):
            # Installment schedule derived from the invoice and cash availability.
            count = r.randint(2, 5)
            total = r.choice((36000, 96000, 180000, 420000, 900000))*100 + r.randrange(100)
            weights = [r.randint(1, 8) for _ in range(count)]
            pieces = [total*w//sum(weights) for w in weights]
            pieces[-1] += total-sum(pieces)
            elapsed = 0
            for piece in pieces:
                rows.append(p(t+timedelta(minutes=elapsed), a, b, piece, 'Оплата по договору'))
                elapsed += r.choice((20, 90, 240, 720, 1440)) if name == 'staged_invoice' else r.choice((60, 360, 1440, 10080))
            target = tuple(range(count))
            rationale = 'Один счёт оплачен частями; основания графика не представлены.' if name == 'staged_invoice' else 'Договорный график частичных платежей; требуется отличать сигнал от правомерности.'
        elif name in ('settlement_chain','agent_settlement'):
            amount = r.choice((7500, 18000, 74000, 210000, 630000))*100 + r.randrange(100)
            fee_bps = r.choice((0, 150, 300, 750, 1250, 2200))
            delay = r.choice((15, 90, 360, 1440, 2160, 2880))
            rows = [p(t,a,b,amount), p(t+timedelta(minutes=delay), b,c,amount*(10000-fee_bps)//10000)]
            target = (0,1)
            rationale = 'Связанный расчёт с последующим платежом; экономическое основание неизвестно.' if name == 'settlement_chain' else 'Агент перечисляет поставщику средства за вычетом комиссии; законный контекст возможен.'
        elif name in ('circular_accounts','refund_chain'):
            actors = (a,b,c) if r.random() < .65 else (a,b,c,d)
            amount = r.choice((8500, 38000, 160000, 480000))*100
            elapsed = 0
            for i, actor in enumerate(actors):
                rows.append(p(t+timedelta(minutes=elapsed),actor,actors[(i+1)%len(actors)],amount))
                amount = amount*r.choice((82, 94, 98, 100, 103))//100
                elapsed += r.choice((30, 180, 720, 1440, 2160))
            target = tuple(range(len(rows)))
            rationale = 'Связанный оборот по замкнутому расчётному контуру; назначение требует проверки.' if name == 'circular_accounts' else 'Сверка взаимных обязательств и возврат по цепочке; сам цикл не доказывает нарушение.'
        elif name in ('exceptional_batch','routine_batch'):
            # A work schedule, not the rule's reference window. Both routine and exceptional batches.
            for offset in range(1, r.randint(7, 17)):
                for _ in range(r.randint(0, 3)):
                    rows.append(p(t-timedelta(days=offset, minutes=r.randint(0, 240)), a, r.choice(self.partners[a])))
            start = len(rows)
            count = r.randint(3, 12)
            for _ in range(count):
                rows.append(p(t+timedelta(minutes=r.randrange(r.choice((30, 90, 240)))), a, r.choice(self.partners[a])))
            target = tuple(range(start,len(rows)))
            rationale = 'Незапланированный пакет поручений в один рабочий день.' if name == 'exceptional_batch' else 'Штатная пакетная обработка счетов в конце расчётного периода.'
        elif name in ('duplicate_invoice','recurring_invoice'):
            amount = self.price(a)
            count = r.randint(2, 3)
            step = r.choice((5, 120, 1440, 4320, 10080))
            rows = [p(t+timedelta(minutes=i*step),a,b,amount,'Оплата услуг') for i in range(count)]
            target = tuple(range(count))
            rationale = 'В сценарии одна заявка проведена повторно; первичные документы не представлены.' if name == 'duplicate_invoice' else 'Разные периодические счета с одинаковым тарифом.'
        else:
            raise ValueError('Неизвестный сценарий')
        # Dates remain within 90-day synthetic observation period; no filter based on rule windows.
        if min(x.at for x in rows) < START:
            shift = START-min(x.at for x in rows)
            rows = [Payment(x.at+shift,x.sender,x.receiver,x.minor,x.description) for x in rows]
        if max(x.at for x in rows) >= START+timedelta(days=DAYS):
            shift = max(x.at for x in rows)-(START+timedelta(days=DAYS,seconds=-1))
            rows = [Payment(x.at-shift,x.sender,x.receiver,x.minor,x.description) for x in rows]
        return Episode(name,tuple(rows),target,rationale)


def generate(spec: GeneratorSpec) -> Generated:
    econ = _Economy(spec)
    r = econ.r
    rows: list[Payment] = []
    manifest: list[dict] = []
    # Complete episodes only, preserve background. Selection never inspects detection results.
    cap = spec.size*45//100
    while spec.scenario_ids and len(rows) < cap:
        order = list(spec.scenario_ids)
        r.shuffle(order)
        before = len(rows)
        for name in order:
            ep = econ.episode(name)
            if len(rows)+len(ep.rows) > cap:
                continue
            indices = list(range(len(rows), len(rows)+len(ep.rows)))
            rows.extend(ep.rows)
            manifest.append({'scenario_id': name, 'indices': indices, 'target': [indices[i] for i in ep.target_indices], 'rationale': ep.rationale})
        if len(rows) == before:
            break
    rows.extend(econ.ordinary(spec.size-len(rows)))
    # Opaque identifiers assigned after independent shuffles. No scenario names in CSV.
    actor_order = list(range(econ.n)); r.shuffle(actor_order)
    actor_ids = {a: f'P{i+1:06d}' for i,a in enumerate(actor_order)}
    # Names are fictitious and tied to the opaque IDs, not scenario or allocation order.
    names = {a: f'{ROLES[econ.roles[a]]} {actor_ids[a][1:]} (синт.)' for a in actor_order}
    order = list(range(len(rows))); r.shuffle(order)
    ids = {ix: f'T{i+1:06d}' for i,ix in enumerate(order)}
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n'); writer.writerow(FIELDS)
    for ix in order:
        x = rows[ix]
        writer.writerow((ids[ix], x.at.strftime('%Y-%m-%dT%H:%M:%SZ'),actor_ids[x.sender],actor_ids[x.receiver],f'{x.minor//100}.{x.minor%100:02d}','RUB',x.description,names[x.sender],names[x.receiver]))
    csv_bytes = out.getvalue().encode('utf-8')
    sha = hashlib.sha256(csv_bytes).hexdigest()
    events, queue, public_manifest = [], [], []
    for i,m in enumerate(manifest, 1):
        eid = f'E{i:06d}'
        txs = sorted(ids[k] for k in m['target'])
        all_txs = sorted(ids[k] for k in m['indices'])
        public_manifest.append({'scenario_id':m['scenario_id'],'episode_id':eid,'transaction_ids':all_txs})
        item = {'episode_id':eid,'scenario_id':m['scenario_id'],'rule_id':(RULES|AMBIGUOUS_RULES)[m['scenario_id']], 'transaction_ids':txs,'rationale':m['rationale'],'review_status':'pending','category':'scenario_target' if m['scenario_id'] in RULES else 'ambiguous_business'}
        queue.append(item)
        if m['scenario_id'] in RULES:
            events.append({'event_id':eid,'rule_id':item['rule_id'],'transaction_ids':txs,'scenario_id':m['scenario_id']})
    truth = {'schema_version':'1.0','dataset_sha256':sha,'generator_version':VERSION,'seed':spec.seed,'scenario_manifest':public_manifest,'events':events,'notes':'Предварительные метки сценариев, не независимо подтверждённая разметка и не метки преступления. Случайные пересечения подлежат отдельной проверке.','labeling_policy':'scenario_intent_candidate_v1'}
    review = {'dataset_sha256':sha,'status':'pending_independent_review','purpose':'calibration_only','size':spec.size,'seed':spec.seed,'episodes':queue,'notes':'Сценарные события и неоднозначные ситуации требуют независимого просмотра. Не считать остальные операции заведомо безопасными.'}
    assert len(rows)==spec.size and len(csv_bytes)<=5_000_000
    return Generated(csv_bytes,truth,review)


def write_artifacts(spec: GeneratorSpec, csv_path: Path, evaluation_dir: Path) -> Generated:
    """Write new files only; evaluator artifacts never embedded in CSV."""
    result=generate(spec)
    csv_path=Path(csv_path); evaluation_dir=Path(evaluation_dir)
    targets=((csv_path,result.csv_bytes),(evaluation_dir/'ground_truth.json',_json(result.ground_truth)),(evaluation_dir/'review_queue.json',_json(result.review_queue)))
    if len({p.resolve() for p,_ in targets}) != 3 or any(p.exists() for p,_ in targets):
        raise FileExistsError('Выберите новые пути для всех артефактов')
    for p,data in targets:
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f: f.write(data)
    return result
