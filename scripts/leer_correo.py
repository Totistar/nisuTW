#!/usr/bin/env python3
"""Nisu · lector de correo (IMAP, solo lectura).

Lee las credenciales de ../.env (GMAIL_USER, GMAIL_APP_PASSWORD, IMAP_HOST, IMAP_PORT).
NO marca los correos como leídos (usa BODY.PEEK). No envía nada.

Uso:
    python3 scripts/leer_correo.py            # últimos 10 de INBOX
    python3 scripts/leer_correo.py --no-leidos # solo no leídos
    python3 scripts/leer_correo.py -n 20       # últimos 20
"""
import os
import sys
import imaplib
import email
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from pathlib import Path


def cargar_env(ruta):
    env = {}
    if not ruta.exists():
        sys.exit(f"ERROR: no existe {ruta}. Crea el .env con las credenciales.")
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        env[clave.strip()] = valor.strip().strip('"').strip("'")
    return env


def decodar(valor):
    if not valor:
        return ""
    try:
        return str(make_header(decode_header(valor)))
    except Exception:
        return valor


def main():
    raiz = Path(__file__).resolve().parent.parent
    env = cargar_env(raiz / ".env")

    usuario = env.get("GMAIL_USER")
    clave = env.get("GMAIL_APP_PASSWORD")
    host = env.get("IMAP_HOST", "imap.gmail.com")
    puerto = int(env.get("IMAP_PORT", "993"))
    if not usuario or not clave:
        sys.exit("ERROR: faltan GMAIL_USER o GMAIL_APP_PASSWORD en .env")

    solo_no_leidos = "--no-leidos" in sys.argv
    n = 10
    if "-n" in sys.argv:
        try:
            n = int(sys.argv[sys.argv.index("-n") + 1])
        except (IndexError, ValueError):
            pass

    try:
        M = imaplib.IMAP4_SSL(host, puerto)
        M.login(usuario, clave)
    except imaplib.IMAP4.error as e:
        sys.exit(f"ERROR de login IMAP: {e}\n"
                 "¿App-password correcta (16 chars sin espacios)? ¿2FA activo?")

    M.select("INBOX", readonly=True)  # readonly = nunca marca \Seen
    criterio = "UNSEEN" if solo_no_leidos else "ALL"
    typ, datos = M.search(None, criterio)
    ids = datos[0].split()
    etiqueta = "no leídos" if solo_no_leidos else "en INBOX"
    print(f"=== {len(ids)} correos {etiqueta} · mostrando últimos {min(n, len(ids))} ===\n")

    for num in reversed(ids[-n:]):
        typ, datos = M.fetch(num, "(BODY.PEEK[HEADER])")
        if not datos or not datos[0]:
            continue
        msg = email.message_from_bytes(datos[0][1])
        de = decodar(msg.get("From", ""))
        asunto = decodar(msg.get("Subject", "(sin asunto)"))
        try:
            fecha = parsedate_to_datetime(msg.get("Date", "")).strftime("%d/%m %H:%M")
        except Exception:
            fecha = msg.get("Date", "")
        print(f"[{fecha}] {de}")
        print(f"    {asunto}\n")

    M.logout()


if __name__ == "__main__":
    main()
