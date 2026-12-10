"""
Función serverless de Vercel: envío por email del remito firmado (PDF) al cliente.

Se llama desde la app del chofer apenas se confirma una entrega/retiro.
El PDF lo genera el navegador (con la firma) y llega en base64. El destinatario NO lo
elige el navegador: se busca en Supabase el email del cliente del movimiento, así el
endpoint no se puede usar para mandar correo a direcciones arbitrarias.

Variables de entorno (Vercel → Project → Settings → Environment Variables):

  GMAIL_USER           cuenta de Gmail desde la que se envía (ej: remitos@gmail.com)
  GMAIL_APP_PASSWORD   contraseña de aplicación de esa cuenta (16 letras, sin espacios)
  REMITO_CC            (opcional) correo(s) con copia, separados por coma (respaldo)
  REMITO_FROM_NAME     (opcional) nombre visible del remitente (default: EasyClean)

Opcionales (por defecto usa el mismo Supabase público que la app):
  SUPABASE_URL, SUPABASE_ANON_KEY
"""
import base64
import datetime
import json
import os
import smtplib
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler

import requests


def _env(name, default=""):
    return os.environ.get(name, default) or default


SUPABASE_URL = _env("SUPABASE_URL", "https://ydiwmodwhfnibsbeepgq.supabase.co")
SUPABASE_ANON_KEY = _env(
    "SUPABASE_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InlkaXdtb2R3aGZuaWJzYmVlcGdxIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODU5NDgyOTQsImV4cCI6MjEwMTUyNDI5NH0.4JwpwqDb6BZpHg-ju5Ub9SkQ84iEhzwseLz8BYYYOWc",
)
MAX_PDF_BYTES = 3 * 1024 * 1024  # el límite de cuerpo de Vercel es ~4.5 MB
MAX_AGE_HOURS = 24  # solo se pueden enviar remitos recientes


def _sb_get(path, params):
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/{path}",
        params=params,
        headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {SUPABASE_ANON_KEY}"},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def _split_emails(raw):
    out = []
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if part and "@" in part and part not in out:
            out.append(part)
    return out


def enviar_remito(movement_id, pdf_bytes):
    gmail_user = _env("GMAIL_USER")
    gmail_pass = _env("GMAIL_APP_PASSWORD").replace(" ", "")
    if not gmail_user or not gmail_pass:
        return 500, {"sent": False, "reason": "config", "detail": "Falta configurar GMAIL_USER / GMAIL_APP_PASSWORD en Vercel."}

    movs = _sb_get("movements", {"id": f"eq.{movement_id}", "select": "id,type,client_id,remito_number,timestamp,deleted_at"})
    if not movs or movs[0].get("deleted_at"):
        return 404, {"sent": False, "reason": "movimiento", "detail": "No se encontró el movimiento."}
    mov = movs[0]
    if mov.get("type") != "entrega_retiro" or not mov.get("client_id"):
        return 400, {"sent": False, "reason": "movimiento", "detail": "El movimiento no es una entrega/retiro."}
    try:
        ts = datetime.datetime.fromisoformat(str(mov["timestamp"]).replace("Z", "+00:00"))
        age = datetime.datetime.now(datetime.timezone.utc) - ts
        if age > datetime.timedelta(hours=MAX_AGE_HOURS):
            return 400, {"sent": False, "reason": "antiguo", "detail": "El remito es demasiado antiguo para enviarlo."}
    except Exception:
        pass

    clients = _sb_get("clients", {"id": f"eq.{mov['client_id']}", "select": "id,name,email"})
    if not clients:
        return 404, {"sent": False, "reason": "cliente", "detail": "No se encontró el cliente."}
    client = clients[0]
    to_list = _split_emails(client.get("email"))
    if not to_list:
        return 200, {"sent": False, "reason": "sin_email", "detail": "El cliente no tiene email cargado.", "client": client.get("name")}

    remito = mov.get("remito_number")
    from_name = _env("REMITO_FROM_NAME", "EasyClean")
    msg = EmailMessage()
    msg["From"] = f"{from_name} <{gmail_user}>"
    msg["To"] = ", ".join(to_list)
    cc = _split_emails(_env("REMITO_CC"))
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = f"Remito N° {remito} - {from_name}"
    msg.set_content(
        f"Hola,\n\n"
        f"Adjuntamos el remito N° {remito} de la entrega/retiro realizado, con la firma de recepción.\n\n"
        f"Saludos,\n{from_name}"
    )
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=f"remito-{remito}.pdf")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
        smtp.login(gmail_user, gmail_pass)
        smtp.send_message(msg, to_addrs=to_list + cc)
    return 200, {"sent": True, "to": to_list, "client": client.get("name")}


class handler(BaseHTTPRequestHandler):
    def _json(self, status, data):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            data = json.loads(self.rfile.read(length) or b"{}")
            movement_id = str(data.get("movement_id") or "")
            pdf_bytes = base64.b64decode(data.get("pdf_base64") or "")
            if not movement_id or not pdf_bytes.startswith(b"%PDF"):
                return self._json(400, {"sent": False, "reason": "datos", "detail": "Faltan datos o el PDF no es válido."})
            if len(pdf_bytes) > MAX_PDF_BYTES:
                return self._json(400, {"sent": False, "reason": "tamano", "detail": "El PDF es demasiado grande."})
            status, payload = enviar_remito(movement_id, pdf_bytes)
            return self._json(status, payload)
        except smtplib.SMTPAuthenticationError:
            return self._json(500, {"sent": False, "reason": "auth", "detail": "Gmail rechazó el usuario o la contraseña de aplicación."})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"sent": False, "reason": "error", "detail": str(e)})
