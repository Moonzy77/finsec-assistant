"""Explicit, IPv4-loopback-only llama.cpp chat transport. No proxies or downloads."""
from http.client import HTTPConnection, HTTPException
import logging
import re
from json import loads
from socket import SHUT_RDWR
from threading import Event, Thread
from time import monotonic

from pydantic import ValidationError

from finsec.domain.conclusions import Conclusion, narrative_issue
from finsec.domain.errors import DomainError
from finsec.domain.types import canonical
from finsec.llm.context import SYSTEM, validate
from finsec.persistence.codec import strict_json

MAX_HTTP = 100_000
MAX_OUTPUT = 20_000
MAX_REQUEST = 14_000
LOG = logging.getLogger(__name__)


MAX_GENERATION = 1300
RETRY_GENERATION = 1000
# Anchored character class supported by llama.cpp JSON-schema grammar.
# Length is checked locally: some converter versions ignore length alongside pattern.
TEXT_PATTERN = r"^[А-Яа-яЁёA-Za-z ,.;:!?()«»—–-]+$"


def response_schema(evidence):
    """Compact wire schema; persistent Conclusion contract is unchanged."""
    def obj(props):
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    def text():
        return {"type": "string", "pattern": TEXT_PATTERN}
    def item(extra=None):
        return obj({"text": text(), "ref": {"type": "string", "enum": [*evidence.findings, "NONE"]}, **(extra or {})})
    props = {"explanations": obj({key: text() for key in evidence.findings}),
             "summary": item()}
    if evidence.findings:
        props.update(hypothesis=item({"caveat": text()}), alternative=item({"caveat": text()}))
    props.update(missing=item(), action=item({"rationale": text()}))
    return obj(props)


# Remove only standalone stock disclaimers, never qualifications of a specific claim.
# A wholly generic field is retained and logged for quality review rather than invented.
_STOCK_SENTENCES = frozenset({
    "требуется проверка", "требуется дополнительная проверка", "необходима дополнительная проверка",
    "требуется дополнительный анализ", "необходим дополнительный анализ", "требуется перерасчёт",
    "требуется перерасчет", "требуется вмешательство специалиста", "необходимо вмешательство специалиста",
    "окончательное решение принимает специалист", "это не доказывает мошенничество",
    "признаки риска не доказывают мошенничество", "это требует проверки", "это требует дополнительной проверки",
    "это требует дополнительного анализа", "требуется проверка специалистом",
})


def polish_narrative(value: str) -> str:
    # Do not let cosmetic processing bypass the existing safety validator.
    if narrative_issue(value):
        return value
    sentences = re.split(r"(?<=[.!?]) +", value)
    kept = [s for s in sentences if s.casefold().rstrip(".!?").strip() not in _STOCK_SENTENCES]
    if len(kept) != len(sentences):
        LOG.info("LLM style check: %s", "removed_redundant_sentence" if kept else "generic_only")
    return " ".join(kept) if kept else value


def expand_compact(obj, evidence):
    if type(obj) is not dict:
        raise ValueError("compact_object")
    expected = response_schema(evidence)["properties"]
    if set(obj) != set(expected):
        raise ValueError("compact_keys")
    def clean(value):
        if type(value) is not str or len(value) > 240:
            raise ValueError("compact_text")
        # Normalize harmless formatting, not facts, markup, or hidden controls.
        return polish_narrative(" ".join(value.replace("\r", " ").replace("\n", " ").replace("\t", " ").split(" ")).strip(" "))
    raw = obj["explanations"]
    if type(raw) is not dict or set(raw) != set(evidence.findings):
        raise ValueError("explanation_keys")
    def item(name, extra=()):
        x = obj[name]
        if type(x) is not dict or set(x) != {"text", "ref", *extra}:
            raise ValueError("compact_item_keys")
        ref = x["ref"]
        if type(ref) is not str or (ref != "NONE" and ref not in evidence.findings):
            raise ValueError("compact_reference")
        return {"text": clean(x["text"]), "finding_refs": [] if ref == "NONE" else [ref],
                "fact_refs": [], **{key: clean(x[key]) for key in extra}}
    return {"schema_version": "1.0",
            "explanations": {k: clean(v) for k,v in raw.items()},
            "summary": item("summary"),
            "hypotheses": [item("hypothesis", ("caveat",))] if evidence.findings else [],
            "alternatives": [item("alternative", ("caveat",))] if evidence.findings else [],
            "missing_information": [item("missing")],
            "recommendations": [item("action", ("rationale",))], "limitations": []}


def expand_explanations(obj, evidence):
    """Map keyed model explanations to the existing validated storage contract.

    Facts are the actual evidence for that finding, not claims verified by the model.
    Other sections retain model-selected references and undergo normal validation.
    """
    raw = obj.get("explanations")
    if not isinstance(raw, dict):
        return obj  # legacy validated envelope, retained for compatibility
    if set(raw) != set(evidence.findings):
        raise ValueError("explanation_keys")
    return {**obj, "explanations": [{"finding_ref": key, "text": raw[key],
                "fact_refs": evidence.data["finding_catalog"][key]["facts"][:8]}
                for key in evidence.findings]}


class LoopbackBackend:
    def __init__(self, port: int = 8080, timeout: float = 65):
        if type(port) is not int or not 1 <= port <= 65535 or not 0 < timeout <= 600:
            raise ValueError("Некорректные параметры локального адаптера")
        self.port = port
        self.timeout = timeout

    def request(self, evidence, cancel=None, retry=False, deadline=None):
        if cancel is not None and cancel.is_set():
            raise DomainError("MODEL_CANCELLED", "Генерация отменена")
        instructions = SYSTEM + (" Только поля схемы. Наблюдения без советов; действия только в action. Короткие предметные фразы без цифр, кодов, разметки и обвинений." if retry else "")
        body = canonical({
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": canonical(evidence.data).decode("utf-8")}],
            "response_format": {"type": "json_object", "schema": response_schema(evidence)},
            "chat_template_kwargs": {"enable_thinking": False},
            "temperature": 0, "max_tokens": RETRY_GENERATION if retry else MAX_GENERATION, "stream": False,
            "cache_prompt": False,
        })
        started = monotonic()
        LOG.info("LLM request: attempt=%s findings=%s operations=%s bytes=%s", 2 if retry else 1,
                 len(evidence.findings), len(evidence.data["selected_operations"]), len(body))
        if len(body) > MAX_REQUEST:
            raise DomainError("CONTEXT_LIMIT", "Запрос слишком велик для локального профиля")
        cutoff = min(monotonic() + self.timeout, deadline) if deadline is not None else monotonic() + self.timeout
        remaining = cutoff - monotonic()
        if remaining <= 0:
            raise DomainError("MODEL_TIMEOUT", "Превышено время ожидания модели")
        client = HTTPConnection("127.0.0.1", self.port, timeout=remaining)
        stop, interrupted = Event(), Event()
        guard = None
        try:
            client.connect()
            sock = client.sock
            remaining = cutoff - monotonic()
            if remaining <= 0:
                raise TimeoutError
            sock.settimeout(remaining)

            def watch():
                while not stop.wait(0.05):
                    if monotonic() >= cutoff or (cancel is not None and cancel.is_set()):
                        interrupted.set()
                        try:
                            sock.shutdown(SHUT_RDWR)
                        except OSError:
                            pass
                        return

            guard = Thread(target=watch, daemon=True)
            guard.start()
            client.request("POST", "/v1/chat/completions", body,
                           {"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"})
            with client.getresponse() as response:
                if response.status != 200:  # no redirects or fallback
                    LOG.warning("LLM runtime rejected request: HTTP %s", response.status)
                    raise DomainError("MODEL_RUNTIME_ERROR", "Локальный сервер отклонил запрос")
                if response.headers.get_content_type() != "application/json":
                    raise DomainError("INVALID_RESPONSE", "Локальный сервер вернул неожиданный тип")
                blob = response.read(MAX_HTTP+1)
            if interrupted.is_set() or monotonic() >= cutoff or (cancel is not None and cancel.is_set()):
                raise TimeoutError
        except (OSError, HTTPException) as exc:
            if cancel is not None and cancel.is_set():
                raise DomainError("MODEL_CANCELLED", "Генерация отменена") from None
            if interrupted.is_set() or isinstance(exc, TimeoutError):
                raise DomainError("MODEL_TIMEOUT", "Превышено время ожидания модели") from None
            raise DomainError("MODEL_UNAVAILABLE", "Локальный сервер недоступен") from None
        finally:
            stop.set()
            client.close()
            if guard:
                guard.join()
        try:
            result = decode(blob, evidence, compact_only=True)
        except DomainError:
            LOG.warning("LLM failed after %.1f s", monotonic()-started)
            raise
        LOG.info("LLM accepted after %.1f s", monotonic()-started)
        return result


def decode(blob, evidence, *, compact_only=False):
    stage = "envelope"
    try:
        if len(blob) > MAX_HTTP:
            raise ValueError
        def unique(pairs):
            obj = {}
            for k, v in pairs:
                if k in obj:
                    raise ValueError
                obj[k] = v
            return obj
        def bad(_):
            raise ValueError
        obj = loads(blob.decode("utf-8"), object_pairs_hook=unique, parse_constant=bad)
        choices = obj["choices"]
        if type(choices) is not list or len(choices) != 1:
            raise ValueError
        if choices[0]["finish_reason"] != "stop":
            stage = "generation_not_finished"
            raise ValueError
        msg = choices[0]["message"]
        if msg.get("role") != "assistant" or msg.get("tool_calls") or msg.get("function_call"):
            raise ValueError
        text = msg["content"]
        if type(text) is not str or len(text.encode("utf-8")) > MAX_OUTPUT:
            raise ValueError
        stage = "json"
        payload = strict_json(text.encode("utf-8"))
        stage = "compact_structure_or_reference"
        if compact_only or (isinstance(payload, dict) and "action" in payload):
            payload = expand_compact(payload, evidence)
        stage = "explanation_keys"
        payload = expand_explanations(payload, evidence)
        stage = "schema_or_text"
        # Report only fixed field labels and issue codes, never Pydantic's input.
        if isinstance(payload, dict):
            for section in ("explanations", "summary", "hypotheses", "alternatives", "missing_information", "recommendations", "limitations"):
                rows = payload.get(section, [])
                if isinstance(rows, dict): rows = [rows]
                if not isinstance(rows, list): continue
                for row in rows:
                    if not isinstance(row, dict): continue
                    for field in ("text", "caveat", "rationale"):
                        if field in row and isinstance(row[field], str):
                            issue = narrative_issue(row[field])
                            if issue:
                                LOG.warning("LLM text check: field=%s.%s reason=%s", section, field, issue)
        result = Conclusion.model_validate(payload)
        stage = "references"
        return validate(result, evidence)
    except (DomainError, ValueError, UnicodeError, KeyError, TypeError, AttributeError,
            RecursionError, ValidationError):
        LOG.warning("LLM rejected response: %s (no case data logged)", stage)
        raise DomainError("INVALID_RESPONSE", "Заключение отклонено: формат, текст или ссылки не прошли проверку", details_safe={"stage": stage}) from None
