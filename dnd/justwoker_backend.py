"""Justwoker API в OpenAI-совместимом формате."""
try:
    from . import net
    from .google_backend import SceneError
except ImportError:
    import net
    from google_backend import SceneError

HOST = "api.justwoker.icu"


def _classify(status, data, raw):
    error = (data or {}).get("error") or {}
    message = error.get("message") or (raw or "")[:200].strip() or "без описания"
    if status in (401, 403):
        return f"ключ Justwoker отклонён ({status}): {message}", False
    if status == 400:
        return f"Justwoker отклонил запрос: {message}", False
    if status == 404:
        return f"модель не найдена (404): {message}", True
    if status == 429 or status >= 500:
        return f"Justwoker временно недоступен ({status}): {message}", True
    return f"Justwoker ответил {status}: {message}", True


def _request_one(settings, model, prompt):
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "temperature": settings.temperature, "max_tokens": settings.max_output_tokens}
    status, data, raw = net.request_json(
        HOST, "/v1/chat/completions", payload,
        extra_headers={"Authorization": f"Bearer {settings.api_key}"},
        doh_endpoint=settings.doh_endpoint)
    if status != 200:
        message, retryable = _classify(status, data, raw)
        raise SceneError(message, retryable)
    choices = (data or {}).get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
    if not text:
        raise SceneError("Justwoker вернул пустой ответ", retryable=True)
    return text


def request_text(settings, prompt):
    problems = []
    chain = [settings.model] + [m for m in settings.fallback_models if m != settings.model]
    for index, model in enumerate(chain):
        try:
            return _request_one(settings, model, prompt), model
        except SceneError as error:
            problems.append(f"{model}: {error}")
            if not error.retryable or index == len(chain) - 1:
                if len(problems) == 1:
                    raise
                raise SceneError("ни одна модель Justwoker не ответила — " + "; ".join(problems),
                                 retryable=error.retryable) from error
    raise SceneError("цепочка моделей Justwoker пуста: задай justwoker_model")


def list_models(settings):
    status, data, raw = net.request_json(
        HOST, "/v1/models", extra_headers={"Authorization": f"Bearer {settings.api_key}"},
        timeout=30, doh_endpoint=settings.doh_endpoint)
    if status != 200:
        message, _ = _classify(status, data, raw)
        raise SceneError(message)
    return [item.get("id") for item in (data or {}).get("data", []) if item.get("id")]
