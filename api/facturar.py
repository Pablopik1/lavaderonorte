"""
Función serverless de Vercel: emisión de Factura Electrónica AFIP/ARCA.

Reemplaza al puente local (afip-facturacion-main/scripts/server.py) para el
flujo de Facturación del ADMINISTRADOR: una sola cuenta AFIP (un CUIT fijo),
con credenciales guardadas como variables de entorno de Vercel — nunca en
el repo ni en el navegador.

Variables de entorno requeridas (Vercel → Project → Settings → Environment
Variables):

  AFIP_ENV                 "prod" o "homo" (default: prod)
  AFIP_CUIT                CUIT del emisor, solo números (ej: 20111111112)
  AFIP_PUNTO_VENTA         punto de venta habilitado para Web Services (ej: 3)
  AFIP_RAZON_SOCIAL
  AFIP_DOMICILIO
  AFIP_CONDICION_IVA       ej: "IVA Responsable Inscripto"
  AFIP_INGRESOS_BRUTOS
  AFIP_INICIO_ACTIVIDADES  DD/MM/YYYY
  AFIP_PRIVATE_KEY         contenido completo de private_key.key (PEM), tal cual
  AFIP_CERTIFICATE         contenido completo de certificate.crt (PEM), tal cual

Opcionales, para dejar un registro de auditoría en Supabase (mismo proyecto
que ya usa la app; si no se setean se usan las mismas credenciales públicas
—de solo lectura/escritura anónima— que ya están en gestion-textil.html):

  SUPABASE_URL
  SUPABASE_ANON_KEY
"""
import base64
import datetime
import json
import os
import ssl
import time
from http.server import BaseHTTPRequestHandler
from io import BytesIO

import qrcode
import requests
import zeep
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509 import load_pem_x509_certificate
from lxml import etree
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from requests.adapters import HTTPAdapter
from urllib3.util.ssl_ import create_urllib3_context
from zeep.transports import Transport


# ---------------------------------------------------------------------------
# Configuración (variables de entorno)
# ---------------------------------------------------------------------------
def _env(name, default=""):
    return os.environ.get(name, default) or default


AFIP_ENV = _env("AFIP_ENV", "prod").lower()
if AFIP_ENV in ("homo", "homologacion", "test"):
    WSAA_URL = "https://wsaahomo.afip.gov.ar/ws/services/LoginCms?WSDL"
    WSFE_URL = "https://wswhomo.afip.gov.ar/wsfev1/service.asmx?WSDL"
else:
    WSAA_URL = "https://wsaa.afip.gov.ar/ws/services/LoginCms?WSDL"
    WSFE_URL = "https://servicios1.afip.gov.ar/wsfev1/service.asmx?WSDL"

CUIT = int(str(_env("AFIP_CUIT", "0")).replace("-", "") or "0")
PUNTO_VENTA = int(_env("AFIP_PUNTO_VENTA", "1") or "1")
PRIVATE_KEY_PEM = _env("AFIP_PRIVATE_KEY").encode("utf-8")
CERTIFICATE_PEM = _env("AFIP_CERTIFICATE").encode("utf-8")

EMISOR = {
    "razon_social": _env("AFIP_RAZON_SOCIAL"),
    "cuit": str(_env("AFIP_CUIT")),
    "condicion_iva": _env("AFIP_CONDICION_IVA", "IVA Responsable Inscripto"),
    "domicilio": _env("AFIP_DOMICILIO"),
    "ingresos_brutos": _env("AFIP_INGRESOS_BRUTOS"),
    "inicio_actividades": _env("AFIP_INICIO_ACTIVIDADES"),
}

# Mismos valores públicos (clave anónima) que ya están embebidos en
# gestion-textil.html — no es un dato nuevo ni más sensible que eso.
SUPABASE_URL = _env("SUPABASE_URL", "https://ydiwmodwhfnibsbeepgq.supabase.co")
SUPABASE_ANON_KEY = _env(
    "SUPABASE_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InlkaXdtb2R3aGZuaWJzYmVlcGdxIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODU5NDgyOTQsImV4cCI6MjEwMTUyNDI5NH0.4JwpwqDb6BZpHg-ju5Ub9SkQ84iEhzwseLz8BYYYOWc",
)

TIPOS_CBTE = {
    "factura_a": 1, "nota_debito_a": 2, "nota_credito_a": 3,
    "factura_c": 11, "nota_debito_c": 12, "nota_credito_c": 13,
}
TIPOS_CBTE_A = {1, 2, 3}
DOC_CONSUMIDOR_FINAL = 99
DOC_CUIT = 80
ALICUOTAS_IVA = {0: 3, 10.5: 4, 21: 5, 27: 6, 5: 8, 2.5: 9}

TIPOS_CBTE_NOMBRE = {1: "FACTURA", 2: "NOTA DE DEBITO", 3: "NOTA DE CREDITO",
                     11: "FACTURA", 12: "NOTA DE DEBITO", 13: "NOTA DE CREDITO"}
TIPOS_CBTE_LETRA = {1: "A", 2: "A", 3: "A", 11: "C", 12: "C", 13: "C"}


# ---------------------------------------------------------------------------
# SSL fix — AFIP usa cifrados DH que OpenSSL moderno rechaza por default.
# ---------------------------------------------------------------------------
class AFIPSSLAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = create_urllib3_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def get_afip_session():
    session = requests.Session()
    session.mount("https://", AFIPSSLAdapter())
    return session


# ---------------------------------------------------------------------------
# WSAA (autenticación). Sin cache de token entre invocaciones: cada request
# serverless es efímera, así que se pide un token nuevo cada vez.
# ---------------------------------------------------------------------------
def crear_tra(service="wsfe"):
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3)))
    unique_id = str(int(time.time()))
    generation = now.strftime("%Y-%m-%dT%H:%M:%S-03:00")
    expiration = (now + datetime.timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S-03:00")

    tra = etree.Element("loginTicketRequest", version="1.0")
    header = etree.SubElement(tra, "header")
    etree.SubElement(header, "uniqueId").text = unique_id
    etree.SubElement(header, "generationTime").text = generation
    etree.SubElement(header, "expirationTime").text = expiration
    etree.SubElement(tra, "service").text = service

    return etree.tostring(tra, xml_declaration=True, encoding="UTF-8")


def firmar_tra(tra_xml):
    private_key = serialization.load_pem_private_key(PRIVATE_KEY_PEM, password=None)
    certificate = load_pem_x509_certificate(CERTIFICATE_PEM)
    signed = pkcs7.PKCS7SignatureBuilder().set_data(tra_xml).add_signer(
        certificate, private_key, hashes.SHA256()
    ).sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary])
    return base64.b64encode(signed).decode("utf-8")


def login_cms(signed_tra):
    session = get_afip_session()
    transport = Transport(session=session)
    client = zeep.Client(wsdl=WSAA_URL, transport=transport)
    response = client.service.loginCms(in0=signed_tra)
    root = etree.fromstring(response.encode("utf-8"))
    token = root.find(".//token").text
    sign = root.find(".//sign").text
    return token, sign


def obtener_credenciales():
    tra_xml = crear_tra("wsfe")
    signed_tra = firmar_tra(tra_xml)
    return login_cms(signed_tra)


# ---------------------------------------------------------------------------
# WSFE (facturación)
# ---------------------------------------------------------------------------
def conectar_wsfe(token, sign):
    session = get_afip_session()
    transport = Transport(session=session)
    client = zeep.Client(wsdl=WSFE_URL, transport=transport)
    auth = {"Token": token, "Sign": sign, "Cuit": CUIT}
    return client, auth


def ultimo_comprobante(client, auth, tipo_cbte, punto_venta=None):
    pv = punto_venta or PUNTO_VENTA
    response = client.service.FECompUltimoAutorizado(Auth=auth, PtoVta=pv, CbteTipo=tipo_cbte)
    if response.Errors:
        raise Exception("; ".join(f"{e.Code}: {e.Msg}" for e in response.Errors.Err))
    return response.CbteNro


def crear_factura(client, auth, monto, concepto=1, fecha_desde=None, fecha_hasta=None,
                  tipo_cbte=11, punto_venta=None, receptor_cuit=None,
                  receptor_razon_social="", receptor_domicilio="",
                  receptor_iva="IVA Responsable Inscripto", alicuota=21.0, neto=None,
                  condicion_venta="Contado"):
    pv = punto_venta or PUNTO_VENTA
    last = ultimo_comprobante(client, auth, tipo_cbte, pv)
    next_num = last + 1
    today = datetime.datetime.now().strftime("%Y%m%d")

    es_factura_a = tipo_cbte in TIPOS_CBTE_A

    if es_factura_a:
        if not receptor_cuit:
            raise ValueError("Factura A requiere receptor_cuit")
        doc_tipo = DOC_CUIT
        doc_nro = int(str(receptor_cuit).replace("-", ""))
        if alicuota not in ALICUOTAS_IVA:
            raise ValueError(f"Alícuota {alicuota} no soportada")
        iva_id = ALICUOTAS_IVA[alicuota]
        if neto is not None:
            imp_neto = round(float(neto), 2)
            imp_iva = round(imp_neto * alicuota / 100, 2)
            imp_total = round(imp_neto + imp_iva, 2)
        else:
            imp_total = round(float(monto), 2)
            imp_neto = round(imp_total / (1 + alicuota / 100), 2)
            imp_iva = round(imp_total - imp_neto, 2)
    else:
        doc_tipo = DOC_CONSUMIDOR_FINAL
        doc_nro = 0
        imp_total = round(float(monto), 2)
        imp_neto = imp_total
        imp_iva = 0

    detalle = {
        "Concepto": concepto, "DocTipo": doc_tipo, "DocNro": doc_nro,
        "CbteDesde": next_num, "CbteHasta": next_num, "CbteFch": today,
        "ImpTotal": imp_total, "ImpTotConc": 0, "ImpNeto": imp_neto,
        "ImpOpEx": 0, "ImpIVA": imp_iva, "ImpTrib": 0, "MonId": "PES", "MonCotiz": 1,
    }
    if es_factura_a:
        detalle["Iva"] = {"AlicIva": [{"Id": iva_id, "BaseImp": imp_neto, "Importe": imp_iva}]}
    if concepto in (2, 3):
        if not fecha_desde or not fecha_hasta:
            raise ValueError("Para servicios hace falta fecha_desde y fecha_hasta")
        detalle["FchServDesde"] = str(fecha_desde).replace("-", "")
        detalle["FchServHasta"] = str(fecha_hasta).replace("-", "")
        detalle["FchVtoPago"] = today

    request = {"FeCabReq": {"CantReg": 1, "PtoVta": pv, "CbteTipo": tipo_cbte},
               "FeDetReq": {"FECAEDetRequest": [detalle]}}
    response = client.service.FECAESolicitar(Auth=auth, FeCAEReq=request)

    resultado = {
        "punto_venta": pv, "tipo_cbte": tipo_cbte, "numero": next_num, "fecha": today,
        "monto": imp_total, "neto": imp_neto, "iva": imp_iva, "alicuota": alicuota,
        "doc_tipo": doc_tipo, "doc_nro": doc_nro, "receptor_nombre": receptor_razon_social,
        "receptor_domicilio": receptor_domicilio,
        "receptor_iva": receptor_iva if es_factura_a else "Consumidor Final",
        "condicion_venta": condicion_venta,
    }
    if response.Errors:
        resultado["estado"] = "ERROR"
        resultado["errores"] = [f"{e.Code}: {e.Msg}" for e in response.Errors.Err]
        return resultado

    det = response.FeDetResp.FECAEDetResponse[0]
    resultado["cae"] = det.CAE
    resultado["cae_vencimiento"] = det.CAEFchVto
    resultado["estado"] = det.Resultado
    if det.Observaciones:
        resultado["observaciones"] = [f"{o.Code}: {o.Msg}" for o in det.Observaciones.Obs]
    return resultado


# ---------------------------------------------------------------------------
# PDF — mismo layout oficial ARCA que la versión local, pero devuelve bytes
# en memoria (no hay disco persistente en una función serverless).
# ---------------------------------------------------------------------------
def generar_qr_afip(datos_factura):
    fecha = datos_factura["fecha"]
    if len(fecha) == 8:
        fecha = f"{fecha[:4]}-{fecha[4:6]}-{fecha[6:8]}"
    qr_data = {
        "ver": 1, "fecha": fecha, "cuit": CUIT, "ptoVta": datos_factura["punto_venta"],
        "tipoCmp": datos_factura["tipo_cbte"], "nroCmp": datos_factura["numero"],
        "importe": datos_factura["monto"], "moneda": "PES", "ctz": 1,
        "tipoDocRec": datos_factura.get("doc_tipo", 99), "nroDocRec": datos_factura.get("doc_nro", 0),
        "tipoCodAut": "E", "codAut": int(datos_factura["cae"]),
    }
    json_str = json.dumps(qr_data)
    b64 = base64.b64encode(json_str.encode()).decode()
    url = f"https://www.afip.gob.ar/fe/qr/?p={b64}"
    qr = qrcode.QRCode(version=1, box_size=4, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def formatear_fecha(fecha_str):
    if len(fecha_str) == 8:
        return f"{fecha_str[6:8]}/{fecha_str[4:6]}/{fecha_str[:4]}"
    return fecha_str


def generar_pdf_bytes(datos_factura):
    tipo_cbte = datos_factura["tipo_cbte"]
    tipo_nombre = TIPOS_CBTE_NOMBRE.get(tipo_cbte, f"COMPROBANTE {tipo_cbte}")
    letra = TIPOS_CBTE_LETRA.get(tipo_cbte, "C")
    emisor = EMISOR

    w, h = A4
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    margin_x = 15 * mm
    content_w = w - 2 * margin_x

    y_original = h - 18 * mm
    c.setFillColor(colors.black)
    c.rect(margin_x, y_original - 2 * mm, content_w, 10 * mm, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(w / 2, y_original, "ORIGINAL")
    c.setFillColor(colors.black)

    y_header_top = y_original - 2 * mm
    header_height = 57 * mm
    y_header_bottom = y_header_top - header_height

    c.setLineWidth(1)
    c.rect(margin_x, y_header_bottom, content_w, header_height)

    center_x = w / 2
    c.line(center_x, y_header_top, center_x, y_header_bottom)

    box_w = 22 * mm
    box_h = 22 * mm
    box_x = center_x - box_w / 2
    box_y = y_header_top - box_h - 1 * mm
    c.setLineWidth(1.5)
    c.setFillColor(colors.white)
    c.rect(box_x, box_y, box_w, box_h, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 28)
    c.drawCentredString(center_x, box_y + 7 * mm, letra)
    c.setFont("Helvetica", 7)
    c.drawCentredString(center_x, box_y + 2 * mm, f"COD. 0{tipo_cbte}")

    left_max_x = box_x - 3 * mm
    right_start_x = box_x + box_w + 3 * mm

    lx = margin_x + 5 * mm
    ly = y_header_top - 10 * mm

    c.setFont("Helvetica-Bold", 13)
    c.drawString(lx, ly, emisor["razon_social"])

    ly -= 7 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx, ly, "Razon Social: ")
    c.setFont("Helvetica", 8)
    c.drawString(lx + 42 * mm, ly, emisor["razon_social"])

    ly -= 5 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx, ly, "Domicilio Comercial: ")
    c.setFont("Helvetica", 7.5)
    c.drawString(lx, ly - 4 * mm, emisor["domicilio"])

    ly -= 12 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx, ly, "Condicion frente al IVA:   ")
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx + 45 * mm, ly, emisor["condicion_iva"])

    rx = right_start_x
    ry = y_header_top - 8 * mm

    c.setFont("Helvetica-Bold", 20)
    c.drawString(rx, ry, tipo_nombre)

    ry -= 9 * mm
    pv = datos_factura["punto_venta"]
    num = datos_factura["numero"]
    rx_end = w - margin_x - 3 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(rx, ry, "Punto de Venta:")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(rx + 28 * mm, ry, f"{pv:05d}")
    c.setFont("Helvetica-Bold", 9)
    c.drawString(rx + 45 * mm, ry, "Comp. Nro:")
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(rx_end, ry, f"{num:08d}")

    ry -= 6 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry, "Fecha de Emision:  ")
    c.setFont("Helvetica", 8)
    c.drawString(rx + 33 * mm, ry, formatear_fecha(datos_factura["fecha"]))

    ry -= 6 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry, "CUIT: ")
    c.setFont("Helvetica", 8)
    c.drawString(rx + 14 * mm, ry, emisor["cuit"])

    ry -= 5 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry, "Ingresos Brutos:  ")
    c.setFont("Helvetica", 8)
    c.drawString(rx + 30 * mm, ry, emisor["ingresos_brutos"])

    ry -= 5 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry, "Fecha de Inicio de Actividades:   ")
    c.setFont("Helvetica", 8)
    c.drawString(rx + 57 * mm, ry, emisor["inicio_actividades"])

    concepto = datos_factura.get("concepto", 1)
    y_cursor = y_header_bottom

    if concepto in (2, 3):
        periodo_h = 8 * mm
        y_periodo = y_cursor - periodo_h
        c.setFillColor(colors.Color(0.85, 0.85, 0.85))
        c.rect(margin_x, y_periodo, content_w, periodo_h, fill=1, stroke=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 8)
        fecha_desde = datos_factura.get("fecha_desde", "")
        fecha_hasta = datos_factura.get("fecha_hasta", "")
        fecha_vto_pago = formatear_fecha(datos_factura["fecha"])
        if fecha_desde and len(fecha_desde) == 8:
            fecha_desde = formatear_fecha(fecha_desde)
        if fecha_hasta and len(fecha_hasta) == 8:
            fecha_hasta = formatear_fecha(fecha_hasta)
        c.drawString(lx, y_periodo + 2.5 * mm,
                     f"Periodo Facturado Desde:   {fecha_desde}        "
                     f"Hasta:   {fecha_hasta}        "
                     f"Fecha de Vto. para el pago:   {fecha_vto_pago}")
        y_cursor = y_periodo

    receptor_h = 20 * mm
    y_receptor_top = y_cursor
    y_receptor_bottom = y_receptor_top - receptor_h
    c.setLineWidth(0.5)
    c.rect(margin_x, y_receptor_bottom, content_w, receptor_h)

    ry2 = y_receptor_top - 5 * mm
    c.setFont("Helvetica-Bold", 8)

    doc_tipo = datos_factura.get("doc_tipo", 99)
    doc_nro = datos_factura.get("doc_nro", 0)
    receptor_nombre = datos_factura.get("receptor_nombre", "")
    receptor_iva = datos_factura.get("receptor_iva", "Consumidor Final")
    receptor_domicilio = datos_factura.get("receptor_domicilio", "")
    receptor_condicion_venta = datos_factura.get("condicion_venta", "Contado")

    doc_label = "CUIT:" if doc_tipo in (80, 96) or True else "CUIT:"

    c.drawString(lx, ry2, doc_label)
    c.setFont("Helvetica", 8)
    doc_nro_str = str(doc_nro) if doc_nro else ""
    c.drawString(lx + 15 * mm, ry2, doc_nro_str)

    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx + 45 * mm, ry2, "Apellido y Nombre / Razon Social:")
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx + 105 * mm, ry2, receptor_nombre)

    ry2 -= 5 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx, ry2, "Condicion frente al IVA:")
    c.setFont("Helvetica", 8)
    c.drawString(lx + 42 * mm, ry2, receptor_iva)

    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry2, "Domicilio:")
    c.setFont("Helvetica", 7)
    c.drawString(rx + 20 * mm, ry2, receptor_domicilio)

    ry2 -= 5 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(lx, ry2, "Condicion de venta:")
    c.setFont("Helvetica", 8)
    c.drawString(lx + 35 * mm, ry2, receptor_condicion_venta)

    y_table_top = y_receptor_bottom

    table_header_h = 7 * mm
    y_th = y_table_top - table_header_h
    c.setFillColor(colors.Color(0.2, 0.2, 0.2))
    c.rect(margin_x, y_th, content_w, table_header_h, fill=1, stroke=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 7)

    right_edge = w - margin_x
    col_sep_1 = margin_x + 15 * mm
    col_sep_2 = margin_x + 90 * mm
    col_sep_3 = margin_x + 108 * mm
    col_sep_4 = margin_x + 125 * mm
    col_sep_5 = margin_x + 145 * mm
    col_sep_6 = margin_x + 158 * mm
    col_sep_7 = margin_x + 172 * mm

    thy = y_th + 2 * mm
    c.setFont("Helvetica-Bold", 6.5)
    c.drawCentredString((margin_x + col_sep_1) / 2, thy, "Codigo")
    c.drawCentredString((col_sep_1 + col_sep_2) / 2, thy, "Producto / Servicio")
    c.drawCentredString((col_sep_2 + col_sep_3) / 2, thy, "Cantidad")
    c.drawCentredString((col_sep_3 + col_sep_4) / 2, thy, "U. Medida")
    c.drawCentredString((col_sep_4 + col_sep_5) / 2, thy, "Precio Unit.")
    c.drawCentredString((col_sep_5 + col_sep_6) / 2, thy, "% Bonif")
    c.drawCentredString((col_sep_6 + col_sep_7) / 2, thy, "Imp. Bonif.")
    c.drawCentredString((col_sep_7 + right_edge) / 2, thy, "Subtotal")

    c.setFillColor(colors.black)

    y_row = y_th - 6 * mm
    c.setFont("Helvetica", 7.5)

    descripcion = datos_factura.get("descripcion", "Servicio profesional")
    monto = datos_factura["monto"]
    neto = datos_factura.get("neto", monto)
    iva = datos_factura.get("iva", 0)
    cantidad = datos_factura.get("cantidad", 1)
    u_medida = datos_factura.get("u_medida", "unidades")
    precio_unit = neto / cantidad if cantidad else neto

    c.drawCentredString((col_sep_1 + col_sep_2) / 2, y_row, descripcion)
    c.drawRightString(col_sep_3 - 2 * mm, y_row, f"{cantidad:.2f}")
    c.drawCentredString((col_sep_3 + col_sep_4) / 2, y_row, u_medida)
    c.drawRightString(col_sep_5 - 2 * mm, y_row, f"{precio_unit:,.2f}")
    c.drawRightString(col_sep_6 - 2 * mm, y_row, "0,00")
    c.drawRightString(col_sep_7 - 2 * mm, y_row, "0,00")
    c.drawRightString(right_edge - 2 * mm, y_row, f"{neto:,.2f}")

    y_detail_bottom = y_th - 120 * mm
    c.setLineWidth(0.5)
    c.rect(margin_x, y_detail_bottom, content_w, y_table_top - y_detail_bottom)

    for col_line_x in [col_sep_1, col_sep_2, col_sep_3, col_sep_4,
                       col_sep_5, col_sep_6, col_sep_7]:
        c.line(col_line_x, y_table_top, col_line_x, y_th)

    y_totals = y_detail_bottom + 5 * mm

    c.setFont("Helvetica-Bold", 9)
    label_x = w - margin_x - 80 * mm
    val_x = w - margin_x - 5 * mm

    if letra == "A" and iva:
        alicuota = datos_factura.get("alicuota", 21)
        c.drawRightString(label_x + 45 * mm, y_totals + 18 * mm, "Importe Neto Gravado: $")
        c.setFont("Helvetica", 9)
        c.drawRightString(val_x, y_totals + 18 * mm, f"{neto:,.2f}")

        c.setFont("Helvetica-Bold", 9)
        alicuota_str = f"{alicuota:g}"
        c.drawRightString(label_x + 45 * mm, y_totals + 12 * mm, f"IVA {alicuota_str}%: $")
        c.setFont("Helvetica", 9)
        c.drawRightString(val_x, y_totals + 12 * mm, f"{iva:,.2f}")
    else:
        c.drawRightString(label_x + 45 * mm, y_totals + 18 * mm, "Subtotal: $")
        c.setFont("Helvetica", 9)
        c.drawRightString(val_x, y_totals + 18 * mm, f"{monto:,.2f}")

        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(label_x + 45 * mm, y_totals + 12 * mm, "Importe Otros Tributos: $")
        c.setFont("Helvetica", 9)
        c.drawRightString(val_x, y_totals + 12 * mm, "0,00")

    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(label_x + 45 * mm, y_totals + 4 * mm, "Importe Total: $")
    c.drawRightString(val_x, y_totals + 4 * mm, f"{monto:,.2f}")

    y_footer_top = y_detail_bottom
    y_footer = y_footer_top - 5 * mm
    c.setLineWidth(0.5)

    qr_buf = generar_qr_afip(datos_factura)
    qr_img = ImageReader(qr_buf)
    qr_size = 28 * mm
    c.drawImage(qr_img, margin_x + 2 * mm, y_footer - qr_size - 5 * mm,
                width=qr_size, height=qr_size)

    arca_x = margin_x + 40 * mm
    c.setFont("Helvetica-Bold", 16)
    c.drawString(arca_x, y_footer - 8 * mm, "ARCA")
    c.setFont("Helvetica", 5.5)
    c.drawString(arca_x, y_footer - 12 * mm, "AGENCIA DE RECAUDACION")
    c.drawString(arca_x, y_footer - 15 * mm, "Y CONTROL ADUANERO")

    c.setFont("Helvetica", 8)
    c.drawCentredString(w / 2, y_footer - 8 * mm, "Pag. 1/1")

    cae_x = w - margin_x - 5 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawRightString(cae_x, y_footer - 5 * mm, f"CAE N°: {datos_factura['cae']}")
    c.drawRightString(cae_x, y_footer - 11 * mm,
                      f"Fecha de Vto. de CAE: {formatear_fecha(datos_factura['cae_vencimiento'])}")

    y_auth = y_footer - qr_size - 8 * mm
    c.setFont("Helvetica-BoldOblique", 8)
    c.drawString(arca_x, y_auth, "Comprobante Autorizado")

    c.setFont("Helvetica-Oblique", 6)
    c.drawString(arca_x, y_auth - 5 * mm,
                 "Esta Agencia no se responsabiliza por los datos ingresados en el detalle de la operacion")

    c.save()
    buffer.seek(0)
    return buffer.read()


# ---------------------------------------------------------------------------
# Auditoría best-effort en Supabase (no bloquea la respuesta si falla)
# ---------------------------------------------------------------------------
def _log_a_supabase(resultado, payload):
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        return
    try:
        requests.post(
            f"{SUPABASE_URL}/rest/v1/afip_invoices",
            headers={
                "apikey": SUPABASE_ANON_KEY,
                "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
                "Content-Type": "application/json",
                "Prefer": "return=minimal",
            },
            json={
                "punto_venta": resultado.get("punto_venta"),
                "tipo_cbte": resultado.get("tipo_cbte"),
                "numero": resultado.get("numero"),
                "cae": resultado.get("cae"),
                "cae_vencimiento": resultado.get("cae_vencimiento"),
                "monto": resultado.get("monto"),
                "receptor_cuit": resultado.get("doc_nro"),
                "receptor_nombre": resultado.get("receptor_nombre"),
                "group_id": payload.get("group_id"),
                "client_id": payload.get("client_id"),
                "descripcion": resultado.get("descripcion"),
            },
            timeout=8,
        )
    except Exception as exc:  # best-effort: nunca romper la emisión por esto
        print("No se pudo loguear la factura en Supabase:", exc)


# ---------------------------------------------------------------------------
# Handler HTTP (convención de Vercel para funciones Python)
# ---------------------------------------------------------------------------
class handler(BaseHTTPRequestHandler):
    def _json(self, status, data):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._json(200, {"ok": True, "afip_env": AFIP_ENV, "cuit_configurado": CUIT != 0})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._json(400, {"estado": "ERROR", "errores": ["JSON inválido"]})
            return

        if CUIT == 0 or not PRIVATE_KEY_PEM or not CERTIFICATE_PEM:
            self._json(500, {"estado": "ERROR", "errores": [
                "Faltan variables de entorno de AFIP en Vercel "
                "(AFIP_CUIT / AFIP_PRIVATE_KEY / AFIP_CERTIFICATE)."]})
            return

        tipo = payload.get("tipo", "factura_c")
        if tipo not in TIPOS_CBTE:
            self._json(400, {"estado": "ERROR", "errores": [f"Tipo desconocido: {tipo}"]})
            return
        tipo_cbte = TIPOS_CBTE[tipo]
        if tipo_cbte in TIPOS_CBTE_A and not payload.get("receptor_cuit"):
            self._json(400, {"estado": "ERROR", "errores": ["Factura A requiere receptor_cuit."]})
            return

        try:
            token, sign = obtener_credenciales()
            client, auth = conectar_wsfe(token, sign)
            resultado = crear_factura(
                client, auth, monto=payload.get("monto", 0), concepto=payload.get("concepto", 1),
                fecha_desde=payload.get("desde"), fecha_hasta=payload.get("hasta"),
                tipo_cbte=tipo_cbte, punto_venta=payload.get("punto_venta"),
                receptor_cuit=payload.get("receptor_cuit"),
                receptor_razon_social=payload.get("receptor_razon_social", ""),
                receptor_domicilio=payload.get("receptor_domicilio", ""),
                receptor_iva=payload.get("receptor_iva", "IVA Responsable Inscripto"),
                alicuota=payload.get("alicuota", 21.0), neto=payload.get("neto"),
                condicion_venta=payload.get("condicion_venta", "Contado"),
            )
        except Exception as exc:
            self._json(500, {"estado": "ERROR", "errores": [str(exc)]})
            return

        resultado["descripcion"] = payload.get("descripcion", "Servicio")
        resultado["concepto"] = payload.get("concepto", 1)
        if payload.get("desde"):
            resultado["fecha_desde"] = str(payload["desde"]).replace("-", "")
        if payload.get("hasta"):
            resultado["fecha_hasta"] = str(payload["hasta"]).replace("-", "")

        resultado["pdf_base64"] = None
        if resultado.get("estado") == "A":
            try:
                pdf_bytes = generar_pdf_bytes(resultado)
                resultado["pdf_base64"] = base64.b64encode(pdf_bytes).decode("ascii")
            except Exception as exc:
                resultado["pdf_error"] = str(exc)
            _log_a_supabase(resultado, payload)

        status = 200 if resultado.get("estado") == "A" else 422
        self._json(status, resultado)
