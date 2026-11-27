#!/usr/bin/env python3
"""Nisu · lector de agenda (solo lectura), horas en Europe/Madrid.

Dos vías, en este orden de preferencia:
  1) CAL_ICS_URL  -> dirección secreta iCal de Google Calendar (recomendado).
  2) CalDAV       -> CALDAV_URL/USER/PASSWORD o GMAIL_* (si el dominio lo permite).

Expande eventos recurrentes (DAILY/WEEKLY/MONTHLY/YEARLY) dentro de la ventana.
No crea ni modifica nada.

Uso:
    python3 scripts/leer_agenda.py          # hoy + mañana
    python3 scripts/leer_agenda.py -d 7      # próximos 7 días
"""
import sys
import re
from pathlib import Path
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import requests

MADRID = ZoneInfo("Europe/Madrid")
UTC = timezone.utc
DIAS_SEM = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def cargar_env(ruta):
    env = {}
    if not ruta.exists():
        sys.exit(f"ERROR: no existe {ruta}")
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        k, _, v = linea.partition("=")
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def desplegar(ics):
    out = []
    for linea in ics.splitlines():
        if linea[:1] in (" ", "\t") and out:
            out[-1] += linea[1:]
        else:
            out.append(linea)
    return out


def parse_dt(valor, params):
    """(datetime aware|date, es_todo_el_dia)."""
    if "VALUE=DATE" in params:
        return datetime.strptime(valor, "%Y%m%d").date(), True
    if valor.endswith("Z"):
        return datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC), False
    try:
        dt = datetime.strptime(valor, "%Y%m%dT%H%M%S")
    except ValueError:
        return None, False
    tz = MADRID
    m = re.search(r"TZID=([^;:]+)", params)
    if m:
        try:
            tz = ZoneInfo(m.group(1))
        except Exception:
            tz = MADRID
    return dt.replace(tzinfo=tz), False


def como_dt(x):
    if isinstance(x, datetime):
        return x
    if isinstance(x, date):
        return datetime(x.year, x.month, x.day, tzinfo=MADRID)
    return None


def parse_rrule(valor):
    d = {}
    for parte in valor.split(";"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            d[k.upper()] = v
    return d


def expandir(ev, ini, fin):
    """Devuelve lista de (inicio_dt, allday) dentro de [ini, fin)."""
    start = ev.get("start")
    if start is None:
        return []
    allday = ev.get("allday", False)
    base = como_dt(start)
    occs = []

    rrule = ev.get("rrule")
    if not rrule:
        if ini <= base < fin:
            occs.append((start, allday))
        return occs

    r = parse_rrule(rrule)
    freq = r.get("FREQ", "")
    interval = int(r.get("INTERVAL", "1") or "1")
    count = int(r["COUNT"]) if "COUNT" in r else None
    until = None
    if "UNTIL" in r:
        u = r["UNTIL"]
        try:
            until = (datetime.strptime(u, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                     if u.endswith("Z") else
                     datetime.strptime(u[:8], "%Y%m%d").replace(tzinfo=MADRID))
        except ValueError:
            until = None
    byday = [DIAS_SEM[x[-2:]] for x in r.get("BYDAY", "").split(",") if x[-2:] in DIAS_SEM]
    exdates = ev.get("exdates", set())

    cur = base
    emitidos = 0
    for _ in range(1000):  # tope de seguridad
        if cur >= fin:
            break
        if until and cur > until:
            break
        if count is not None and emitidos >= count:
            break
        emit_set = []
        if freq == "WEEKLY" and byday:
            lunes = cur - timedelta(days=cur.weekday())
            for wd in byday:
                emit_set.append(lunes + timedelta(days=wd))
        else:
            emit_set.append(cur)
        for cand in emit_set:
            if count is not None and emitidos >= count:
                break
            if cand < base:
                continue
            emitidos += 1
            clave_ex = cand.strftime("%Y%m%d")
            if clave_ex in exdates:
                continue
            if ini <= cand < fin:
                occs.append((cand if not allday else cand.date(), allday))
        # avanzar
        if freq == "DAILY":
            cur += timedelta(days=interval)
        elif freq == "WEEKLY":
            cur += timedelta(weeks=interval)
        elif freq == "MONTHLY":
            mes = cur.month - 1 + interval
            cur = cur.replace(year=cur.year + mes // 12, month=mes % 12 + 1)
        elif freq == "YEARLY":
            cur = cur.replace(year=cur.year + interval)
        else:
            break
    return occs


def eventos_de(ics):
    evs = []
    cur = None
    for linea in desplegar(ics):
        if linea == "BEGIN:VEVENT":
            cur = {"exdates": set()}
        elif linea == "END:VEVENT":
            if cur is not None:
                evs.append(cur)
            cur = None
        elif cur is not None and ":" in linea:
            clave, _, valor = linea.partition(":")
            nombre = clave.split(";")[0]
            if nombre == "SUMMARY":
                cur["summary"] = valor
            elif nombre == "DTSTART":
                cur["start"], cur["allday"] = parse_dt(valor, clave)
            elif nombre == "DTEND":
                cur["end"], _ = parse_dt(valor, clave)
            elif nombre == "LOCATION":
                cur["loc"] = valor
            elif nombre == "RRULE":
                cur["rrule"] = valor
            elif nombre == "EXDATE":
                for v in valor.split(","):
                    cur["exdates"].add(v[:8])
    return evs


def obtener_ics(env):
    url = env.get("CAL_ICS_URL")
    if url:
        r = requests.get(url, timeout=30)
        if r.status_code >= 400:
            sys.exit(f"ERROR ICS {r.status_code}: revisa CAL_ICS_URL")
        return [r.text]
    # fallback CalDAV
    usuario = env.get("CALDAV_USER") or env.get("GMAIL_USER")
    clave = env.get("CALDAV_PASSWORD") or env.get("GMAIL_APP_PASSWORD")
    cal = env.get("CALDAV_URL") or (
        f"https://apidata.googleusercontent.com/caldav/v2/{usuario}/events" if usuario else None)
    if not (usuario and clave and cal):
        sys.exit("ERROR: define CAL_ICS_URL en .env (recomendado) o credenciales CalDAV")
    ahora = datetime.now(MADRID)
    s = ahora.astimezone(UTC).strftime("%Y%m%dT000000Z")
    e = (ahora + timedelta(days=31)).astimezone(UTC).strftime("%Y%m%dT000000Z")
    body = (f'<?xml version="1.0" encoding="utf-8"?><c:calendar-query '
            f'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
            f'<c:calendar-data/></d:prop><c:filter><c:comp-filter name="VCALENDAR">'
            f'<c:comp-filter name="VEVENT"><c:time-range start="{s}" end="{e}"/>'
            f'</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    r = requests.request("REPORT", cal, data=body.encode(),
                        headers={"Depth": "1", "Content-Type": "application/xml"},
                        auth=(usuario, clave), timeout=30)
    if r.status_code == 401:
        sys.exit("ERROR 401 CalDAV: el dominio no permite CalDAV. Usa CAL_ICS_URL.")
    if r.status_code >= 400:
        sys.exit(f"ERROR CalDAV {r.status_code}: {r.text[:200]}")
    return re.findall(r"BEGIN:VCALENDAR.*?END:VCALENDAR", r.text, re.S)


def main():
    raiz = Path(__file__).resolve().parent.parent
    env = cargar_env(raiz / ".env")

    dias = 2
    if "-d" in sys.argv:
        try:
            dias = int(sys.argv[sys.argv.index("-d") + 1])
        except (IndexError, ValueError):
            pass

    ahora = datetime.now(MADRID)
    ini = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    fin = ini + timedelta(days=dias)

    crudos = []
    for bloque in obtener_ics(env):
        crudos.extend(eventos_de(bloque))

    salida = []
    for ev in crudos:
        for inicio, allday in expandir(ev, ini, fin):
            salida.append({"start": inicio, "allday": allday,
                           "summary": ev.get("summary", "(sin título)"), "loc": ev.get("loc")})

    salida.sort(key=lambda e: como_dt(e["start"]))

    etiqueta = "hoy y mañana" if dias == 2 else f"próximos {dias} días"
    print(f"=== Agenda · {etiqueta} (Europe/Madrid) · {len(salida)} eventos ===\n")
    if not salida:
        print("(sin eventos)")
        return
    for ev in salida:
        st = ev["start"]
        cuando = (como_dt(st).strftime("%d/%m") + " (todo el día)" if ev["allday"]
                  else como_dt(st).astimezone(MADRID).strftime("%d/%m %H:%M"))
        linea = f"[{cuando}] {ev['summary']}"
        if ev.get("loc"):
            linea += f"  · {ev['loc']}"
        print(linea)


if __name__ == "__main__":
    main()
