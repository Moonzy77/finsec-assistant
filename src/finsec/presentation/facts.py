"""Human-readable facts, without changing canonical values or evidence IDs."""
from fractions import Fraction
from finsec.domain.types import Ratio

FACT_LABELS = {
    'current_amount': 'Сумма операции', 'history_median': 'Медианная сумма прошлых операций',
    'history_count': 'Количество прошлых операций', 'current_to_median': 'Кратность к медианной сумме',
    'history_window': 'Период анализа истории', 'window_count': 'Количество операций',
    'window_sum': 'Общая сумма за период', 'maximum_amount': 'Максимальная сумма операции',
    'window_span': 'Интервал операций', 'total_threshold': 'Порог общей суммы',
    'incoming_amount': 'Входящий перевод', 'outgoing_amount': 'Исходящий перевод',
    'absolute_difference': 'Разница сумм', 'relative_difference': 'Относительная разница сумм',
    'elapsed': 'Интервал между переводами', 'chronological_ids': 'Последовательность операций',
    'first_amount': 'Сумма первого перевода', 'cycle_span': 'Длительность цикла',
    'cycle_length': 'Количество переводов в цикле', 'max_relative_difference': 'Максимальное отклонение сумм',
    'current_count': 'Количество операций за текущий период', 'baseline_median': 'Медианное количество операций',
    'window_seconds': 'Длительность периода', 'current_to_baseline': 'Кратность к базовой частоте',
    'single_amount': 'Сумма одного перевода',
    **{f'edge_amount_{i}': f'Сумма перевода №{i}' for i in range(1, 5)},
    **{f'baseline_day_{i}': f'Операций за аналогичный час {i} д. назад' for i in range(1, 8)},
}

def label(fact):
    return FACT_LABELS.get(fact.method, 'Показатель анализа')

def fraction(value):
    return Fraction(value.numerator, value.denominator) if isinstance(value, Ratio) else Fraction(value)

def decimal(value, places=2, minimum=0):
    """Integer arithmetic; mark rounded non-exact values with ≈."""
    value = Fraction(value)
    scale = 10 ** places
    num, den = abs(value.numerator) * scale, value.denominator
    rounded, rem = divmod(num, den)
    if rem * 2 >= den:
        rounded += 1
    integer, tail = divmod(rounded, scale)
    whole = f'{integer:,}'.replace(',', '\u00a0')
    digits = (f'{tail:0{places}d}'.rstrip('0') if places else '').ljust(minimum, '0')
    return ('≈ ' if rem else '') + ('−' if value < 0 else '') + whole + (',' + digits if digits else '')

def duration(value):
    parts = []
    for scale, suffix in ((86400, 'д.'), (3600, 'ч.'), (60, 'мин.'), (1, 'с')):
        n, value = divmod(value, scale)
        if n:
            parts.append(f'{n:,}'.replace(',', '\u00a0') + ' ' + suffix)
    return ' '.join(parts) or '0 с'

def format_fact(fact):
    """Return display value and unit; text and durations need no extra suffix."""
    value = fact.value
    if fact.kind == 'amount_minor':
        # Median can contain half a kopeck. Preserve it as a third decimal.
        return decimal(fraction(value) / 100, places=3, minimum=2), '₽'
    if fact.kind == 'duration_seconds':
        return duration(value), ''
    if fact.kind == 'count':
        return decimal(value, places=0), 'шт.'
    if fact.kind == 'ratio':
        v = fraction(value)
        if fact.method in ('relative_difference', 'max_relative_difference'):
            return decimal(v * 100), '%'
        if fact.method in ('current_to_median', 'current_to_baseline'):
            return decimal(v), '×'
        if fact.method == 'baseline_median':
            return decimal(v), 'шт.'
        return decimal(v), ''
    if fact.kind == 'utc':
        return str(value), 'UTC'
    return str(value), ''

def fact_text(fact):
    return ' '.join(part for part in format_fact(fact) if part)
