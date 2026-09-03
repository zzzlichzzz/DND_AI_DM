"""Сетевой слой: DoH-резолвинг и HTTPS в обход фильтрации DNS. Без внешних библиотек.

Зачем: провайдер отдаёт NXDOMAIN на generativelanguage.googleapis.com, а прямой выход
с российского IP Google отклоняет с 400 "User location is not supported for the API use".
DoH-анлокер отдаёт адрес своего релея, через него запрос проходит.
"""
import base64
import http.client
import json
import random
import socket
import ssl
import struct
import time
import urllib.error
import urllib.request

try:
    import diag
except ImportError:
    # Журнал необязателен: без него сеть работает молча, как до этапа 33.
    class _NoDiag:
        debug = info = warn = error = staticmethod(lambda *a: None)
        count = staticmethod(lambda *a, **k: None)
    diag = _NoDiag()

# Дефолтный DoH-анлокер. Работает только в бинарном формате RFC 8484, JSON-API у него нет.
DEFAULT_DOH = "https://xbox-dns.ru/dns-query"
CACHE_MIN_TTL = 60
CACHE_MAX_TTL = 600

_cache = {}


class NetError(Exception):
    """Сетевая ошибка с текстом, который можно показать игрокам."""


def _build_query(name):
    header = struct.pack(">HHHHHH", random.randint(0, 0xFFFF), 0x0100, 1, 0, 0, 0)
    labels = [p.encode("idna") for p in name.strip(".").split(".") if p]
    question = b"".join(bytes([len(p)]) + p for p in labels) + b"\x00"
    return header + question + struct.pack(">HH", 1, 1)  # QTYPE=A, QCLASS=IN


def _skip_name(data, off):
    while True:
        length = data[off]
        if length == 0:
            return off + 1
        if length & 0xC0 == 0xC0:
            return off + 2
        off += length + 1


def _parse_answer(data):
    if len(data) < 12:
        raise NetError("DoH вернул слишком короткий ответ")
    _, flags, qdcount, ancount = struct.unpack(">HHHH", data[:8])
    rcode = flags & 0xF
    if rcode == 3:
        raise NetError("DoH-сервер не знает этот домен (NXDOMAIN)")
    if rcode != 0:
        raise NetError(f"DoH-сервер ответил кодом ошибки {rcode}")
    off = 12
    for _ in range(qdcount):
        off = _skip_name(data, off) + 4
    ips, ttls = [], []
    for _ in range(ancount):
        off = _skip_name(data, off)
        rtype, _, ttl, rdlen = struct.unpack(">HHIH", data[off:off + 10])
        off += 10
        if rtype == 1 and rdlen == 4:
            ips.append(".".join(str(b) for b in data[off:off + rdlen]))
            ttls.append(ttl)
        off += rdlen
    if not ips:
        raise NetError("DoH-ответ без A-записей")
    return ips, min(ttls)


def resolve(host, doh_endpoint=DEFAULT_DOH, timeout=15):
    """IP-адреса host. Сначала DoH (он же снимает гео-блок), при неудаче системный DNS."""
    cached = _cache.get(host)
    if cached and cached[1] > time.time():
        return cached[0]

    errors = []
    if doh_endpoint:
        try:
            query = base64.urlsafe_b64encode(_build_query(host)).rstrip(b"=").decode()
            request = urllib.request.Request(
                f"{doh_endpoint}?dns={query}",
                headers={"Accept": "application/dns-message", "User-Agent": "dnd-ai-dm/1"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if "dns-message" not in (response.headers.get("Content-Type") or ""):
                    raise NetError("эндпоинт вернул не DNS-ответ (проверь адрес DoH)")
                ips, ttl = _parse_answer(response.read())
            _cache[host] = (ips, time.time() + max(CACHE_MIN_TTL, min(ttl, CACHE_MAX_TTL)))
            diag.debug(f"DoH {doh_endpoint}: {host} → {', '.join(ips)} (ttl {ttl})")
            return ips
        except (urllib.error.URLError, NetError, OSError, struct.error, IndexError) as error:
            errors.append(f"DoH {doh_endpoint}: {error}")
            # WARN, а не DEBUG: отказ анлокера — самая частая причина «рассказчик
            # недоступен» у хоста из РФ, и в журнале это должно быть видно сразу.
            diag.warn(f"DoH {doh_endpoint} не ответил ({error}); пробую системный DNS")
            diag.count("отказов DoH")

    try:
        ips = sorted({info[4][0] for info in socket.getaddrinfo(host, 443, socket.AF_INET)})
        _cache[host] = (ips, time.time() + CACHE_MIN_TTL)
        diag.debug(f"системный DNS: {host} → {', '.join(ips)}")
        return ips
    except OSError as error:
        errors.append(f"системный DNS: {error}")

    diag.error(f"адрес {host} не определён: " + "; ".join(errors))
    diag.count("провалов резолвинга")
    raise NetError("не удалось определить адрес " + host + " — " + "; ".join(errors))


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Соединяется по заданному IP, но SNI и заголовок Host остаются настоящими."""

    def __init__(self, host, ip, **kwargs):
        super().__init__(host, **kwargs)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self._tunnel()
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


def request_json(host, path, payload=None, timeout=90, doh_endpoint=DEFAULT_DOH,
                 attempts=3, retry_statuses=(429, 500, 502, 503, 504), extra_headers=None,
                 deadline=None, retry_pause=0.5):
    """HTTPS-запрос с JSON. Возвращает (статус, разобранное тело, сырой текст).

    Транспортные проблемы поднимают NetError. HTTP-ошибки возвращаются как статус,
    чтобы вызывающий код мог их осмысленно классифицировать.

    deadline — абсолютный момент времени (time.monotonic), после которого новых попыток
    не делается. Появился в этапе 27: лимиты здесь ПЕРЕМНОЖАЛИСЬ (попытки × адреса ×
    модели цепочки), и живая партия встала больше чем на минуту, ни разу не получив
    ошибки. Один общий дедлайн — единственный способ дать этому произведению потолок;
    таймаут одного соединения его не даёт по построению.

    retry_pause — пауза перед повтором, секунды. Была 2·(номер попытки), то есть 2 и 4
    секунды сна на ровном месте (решение пользователя: «пытаться делать запрос чаще, чтобы
    минимизировать время ожидания»). Ошибка 503 «high demand» проходит сама и почти
    сразу, ждать её секундами незачем; при этом пауза не ноль — иначе три попытки
    улетели бы в одну миллисекунду и уперлись в тот же занятый сервер.
    """
    ips = resolve(host, doh_endpoint, timeout=min(timeout, 20))
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"User-Agent": "dnd-ai-dm/1", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    if body is not None:
        headers["Content-Type"] = "application/json"
    context = ssl.create_default_context()
    # В журнал уходит путь БЕЗ строки запроса: в ней лежит ключ Google. Вырезание
    # есть и в самом журнале, но полагаться на один заслон в таком месте нельзя.
    route = path.split("?")[0]

    failures = []
    for attempt in range(attempts):
        for ip in ips:
            # Соединению отдаётся не больше, чем осталось до дедлайна: иначе последняя
            # попытка законно проспала бы весь свой таймаут уже за границей срока.
            left = timeout if deadline is None else min(timeout, deadline - time.monotonic())
            if left <= 0:
                failures.append("вышло время ожидания")
                diag.error(f"{route}: срок раунда вышел, попыток сделано "
                           f"{attempt + 1}; {'; '.join(failures[-3:])}")
                diag.count("сорванных по сроку запросов")
                raise NetError(f"{host} не ответил за отведённое время "
                               f"({'; '.join(failures[-3:])})")
            connection = _PinnedHTTPSConnection(host, ip, port=443, timeout=left, context=context)
            started = time.monotonic()
            try:
                connection.request("POST" if body is not None else "GET", path, body=body, headers=headers)
                response = connection.getresponse()
                status = response.status
                text = response.read().decode("utf-8", "replace")
            except (OSError, ssl.SSLError, http.client.HTTPException, UnicodeError) as error:
                failures.append(f"{ip}: {type(error).__name__}: {error}")
                # Ровно этих строк не хватало при разборе живых зависаний: какой адрес
                # отвалился, на какой секунде и почему. Раньше список failures обрезался
                # до трёх последних записей и умирал вместе с исключением.
                diag.warn(f"{ip} не ответил за {time.monotonic() - started:.1f} с "
                          f"({attempt + 1}-я попытка): {type(error).__name__}: {error}")
                diag.count("сетевых отказов")
                continue
            finally:
                connection.close()

            spent = time.monotonic() - started
            if status in retry_statuses and attempt < attempts - 1:
                failures.append(f"{ip}: HTTP {status}")
                diag.warn(f"{route}: HTTP {status} от {ip} за {spent:.1f} с, повтор")
                diag.count(f"повторов по HTTP {status}")
                break
            diag.debug(f"{route}: HTTP {status} от {ip} за {spent:.1f} с, "
                       f"{len(text)} байт ответа")
            try:
                data = json.loads(text) if text.strip() else {}
            except ValueError:
                data = None
            return status, data, text

        if attempt < attempts - 1:
            if deadline is not None and time.monotonic() + retry_pause >= deadline:
                # Спать до конца срока незачем: вызывающий должен узнать об отказе
                # сейчас, а не после бесполезной паузы.
                break
            time.sleep(retry_pause)

    diag.error(f"{route}: {host} недоступен, попыток {attempts} на {len(ips)} адресов; "
               + "; ".join(failures[-3:]))
    diag.count("недоступностей хоста")
    raise NetError(f"{host} недоступен ({'; '.join(failures[-3:])})")
