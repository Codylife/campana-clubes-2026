#!/usr/bin/env python3
"""Campaña Codylife Sport a clubes deportivos (15 años de Codylife, enero de 2027), desde clubes@codylife.net (Zoho Europa).

Copia del motor de campana-navidad-2026 (asociaciones) con estos cambios:
  · Calendario: desde el lun 11/01/2027, 30 al día como mucho; desde el lun 18/01, segunda ronda.
  · Saludo con el nombre del club («Hola:» a secas si no hay nombre fiable).
  · Dos versiones: «ciclista» (ciclismo y triatlón) y «corredor» (el resto). Imágenes incrustadas.
  · Solo «BAJA» es baja. Cualquier otra respuesta de una persona es un POSIBLE PEDIDO: avisa al
    momento a CAMPANA_AVISOS_A y no da de baja a nadie.

Ver README.md. Resumen de las órdenes:

  importar <fichero_csv>   Añade a contactos.csv.enc los clubes nuevos del CSV (solo en local; no repite).
  prueba <plantilla> <destino>...   Envía un correo de prueba a direcciones dadas (no toca el estado).
  mailtester <dir> [plantilla]   Un correo a una dirección de mail-tester (solo esas).
  prueba-avisos            Las DOS versiones a CAMPANA_AVISOS_A y lectura del buzón (nunca a clubes).
  dia                      El envío del día: cupo según el calendario, pausas, buzón y paradas.
  buzon                    Solo lee el buzón y actualiza rebotes/bajas.
  estado                   Recuentos (nunca direcciones).
  reanudar                 Quita una parada automática (decisión del responsable).
  falsa-alarma             Igual, y ese día no cuenta como incidencia (el cupo sube).
  revisar                  Enumera los avisos de Zoho del buzón, sin guardar nada.

Reglas que este fichero garantiza:
  · Un correo por club, con un solo destinatario en el To. Nunca copia oculta.
  · Nada a clubes si el fichero `autorizado` del estado no dice exactamente «si».
  · Rebotes y bajas no vuelven a recibir nada (lista de supresión). Nadie recibe dos veces.
  · Se para sola, y avisa, si los buzones inexistentes o llenos pasan del 10 % del día (y son 4 o
    más), o al primer rechazo por spam o bloqueo, o si Zoho rechaza envíos.
  · La contraseña y la clave nunca se imprimen; los contactos y el registro solo existen
    cifrados en disco (se descifran en memoria).
  · En la salida (logs de GitHub Actions) solo hay recuentos, nunca direcciones.

La dirección que recibe los avisos NO está escrita aquí: se lee de CAMPANA_AVISOS_A.
"""
import csv
import datetime as dt
import email
import email.policy
import imaplib
import io
import ipaddress
import json
import os
import random
import re
import smtplib
import ssl
import subprocess
import sys
import time
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from zoneinfo import ZoneInfo

AQUI = os.path.dirname(os.path.abspath(__file__))
# clubes@ es un ALIAS gratuito del buzón asociaciones@ (decisión de Juan, 13/12/2026): se entra
# con la cuenta de asociaciones y se envía con el «De» de clubes. Mismo buzón para las respuestas:
# este motor solo atiende lo que va dirigido a clubes@ (y los avisos de Zoho, que son de la cuenta).
REMITE = 'clubes@codylife.net'
CUENTA = 'asociaciones@codylife.net'
DE = 'Codylife <clubes@codylife.net>'
ASUNTO = 'Codylife cumple 15 años: precio especial para los socios de vuestro club, desde 5,45\u00a0€'
ETIQUETA = '[Campaña clubes]'
SMTP_HOST, SMTP_PUERTO = 'smtppro.zoho.eu', 465
IMAP_HOST, IMAP_PUERTO = 'imappro.zoho.eu', 993
TZ = ZoneInfo('Europe/Madrid')

# Ritmo del 11/12/2026, tras el bloqueo de Zoho por velocidad (50 en menos de una hora).
# Laborables de 9:00 a 20:00 de España y nunca más de 15 por hora (pausa mínima de 240 s).
# El cupo sube un escalón por día SOLO si el anterior no tuvo rechazos ni avisos de Zoho.
# Promoción de los 15 años (decisión de Juan, 16/12/2026), desde el lunes 11/01/2027. Como mucho 30
# al día, sin subir (Juan, 23/12/2026: antes eran 60; Zoho Mail no admite envíos en serie). Primero los clubes que no han recibido nada. Desde el lunes 18/01, la segunda ronda:
# la versión nueva a quienes recibieron la de Reyes (15 y 16/12), salvo rebotes, BAJA o contestados.
# Los días de margen hasta el 29/01 son solo por si una parada retrasa el calendario.
ESCALA = [30]
PRIMER_DIA = dt.date(2027, 1, 11)
SEGUNDA_RONDA = dt.date(2027, 1, 18)
ULTIMO_DIA = dt.date(2027, 1, 29)
CORREO_NUEVO_DESDE = dt.date(2027, 1, 1)     # lo enviado antes de esta fecha era la versión de Reyes
INICIO_LECTURA = dt.date(2026, 12, 15)       # el buzón se lee desde el primer envío, no desde enero
HORA_INICIO = dt.time(9, 0)
HORA_TOPE = dt.time(20, 0)             # no se empieza un correo después de esta hora
PAUSA = (240, 255)                     # segundos, aleatoria entre correos: 14-15 por hora
LIMITE_TANDA_MIN = 305                 # el trabajo de Actions muere a las 6 h
# Freno por rebotes (decisión de Juan, 16/12/2026). Buzón inexistente o lleno: para si supera el 10 %
# del día Y son al menos 4. Devuelto que no se entiende: el límite de antes, el 5 %.
# Spam, bloqueo, reputación o aviso de Zoho: para al primero (ver tipo_devuelto).
UMBRAL_BUZON = 0.10
MINIMO_BUZON = 4
UMBRAL_DUDOSOS = 0.05
MINIMO_DENOMINADOR = 20                # con pocos envíos, 1 dudoso no es un 50 %
CADA_N_BUZON = 5                       # leer el buzón cada N envíos (unos 20 minutos)
FESTIVOS = set()

EN_ACTIONS = os.environ.get('GITHUB_ACTIONS') == 'true'


class Parada(Exception):
    """Algo exige parar la campaña entera hasta que se reanude a mano."""


# ─── Secretos y cifrado ────────────────────────────────────────────────────────────────────

def contrasena_zoho():
    v = os.environ.get('ZOHO_APP_PASSWORD')
    if v:
        return v.strip()
    ruta = os.path.expanduser(os.environ.get('ZOHO_PW_FILE', '~/.pw/zoho'))
    with open(ruta, encoding='utf-8') as f:
        return f.read().strip()


def _clave_env():
    """openssl lee la clave de una variable de entorno: nunca va en la línea de órdenes."""
    if not os.environ.get('CAMPANA_CLAVE'):
        ruta = os.path.expanduser(os.environ.get('CAMPANA_CLAVE_FILE', '~/.pw/campana-asociaciones'))
        with open(ruta, encoding='utf-8') as f:
            os.environ['CAMPANA_CLAVE'] = f.read().strip()
    return os.environ


OPENSSL = ['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-iter', '200000', '-pass', 'env:CAMPANA_CLAVE']


def dir_estado():
    return os.environ.get('CAMPANA_ESTADO', os.path.join(AQUI, 'estado'))


def leer_cifrado(nombre):
    ruta = os.path.join(dir_estado(), nombre + '.enc')
    if not os.path.exists(ruta):
        return None
    r = subprocess.run(OPENSSL + ['-d', '-in', ruta], capture_output=True, env=_clave_env())
    if r.returncode != 0:
        raise SystemExit(f'No se pudo descifrar {nombre}.enc (¿clave equivocada?)')
    return r.stdout.decode('utf-8')


def escribir_cifrado(nombre, texto):
    os.makedirs(dir_estado(), exist_ok=True)
    ruta = os.path.join(dir_estado(), nombre + '.enc')
    tmp = ruta + '.tmp'
    r = subprocess.run(OPENSSL + ['-salt', '-out', tmp], input=texto.encode('utf-8'),
                       capture_output=True, env=_clave_env())
    if r.returncode != 0:
        raise SystemExit(f'No se pudo cifrar {nombre}')
    os.replace(tmp, ruta)


def leer_csv(nombre):
    t = leer_cifrado(nombre)
    return list(csv.DictReader(io.StringIO(t))) if t else []


def escribir_csv(nombre, filas, campos):
    b = io.StringIO()
    w = csv.DictWriter(b, fieldnames=campos, lineterminator='\n')
    w.writeheader()
    w.writerows(filas)
    escribir_cifrado(nombre, b.getvalue())


C_CONTACTOS = ['orden', 'email', 'nombre', 'saludo', 'categoria', 'provincia', 'plantilla', 'fichero']
PLANTILLAS = ('ciclista', 'corredor')
C_REGISTRO = ['fecha_hora', 'dia', 'email', 'plantilla', 'resultado', 'detalle']
C_SUPRESION = ['email', 'motivo', 'fecha_hora']

MOTIVOS_REBOTE = ('rebote', 'rechazo', 'rebote-dudoso', 'bloqueo')


class Estado:
    def __init__(self):
        self.contactos = leer_csv('contactos')
        self.registro = leer_csv('registro')
        self.supresion = leer_csv('supresion')
        t = leer_cifrado('control')
        self.control = json.loads(t) if t else {'parado': False, 'motivo': '', 'uidvalidity': None,
                                                 'ultimo_uid': 0, 'automaticas': 0}

    def guardar(self):
        escribir_csv('registro', self.registro, C_REGISTRO)
        escribir_csv('supresion', self.supresion, C_SUPRESION)
        escribir_cifrado('control', json.dumps(self.control, ensure_ascii=False, indent=1))
        persistir()

    def suprimidos(self):
        return {s['email'] for s in self.supresion}

    def suprimir(self, correo, motivo):
        correo = correo.lower()
        if correo not in self.suprimidos():
            self.supresion.append({'email': correo, 'motivo': motivo, 'fecha_hora': ahora().isoformat(timespec='seconds')})
            return True
        return False

    def ya_tratados(self):
        """Direcciones a las que ya se intentó enviar (enviado o rechazado): no se repiten nunca."""
        return {r['email'] for r in self.registro if r['resultado'] in ('enviado', 'rechazado')}

    def enviados(self):
        return {r['email']: r['dia'] for r in self.registro if r['resultado'] in ('enviado', 'rechazado')}

    def segunda_ronda(self):
        """Quienes recibieron la versión de Reyes y aún no la nueva: sin rebotes, BAJA ni contestados."""
        corte = CORREO_NUEVO_DESDE.isoformat()
        antes = {r['email'] for r in self.registro if r['resultado'] == 'enviado' and r['dia'] < corte}
        ya = {r['email'] for r in self.registro if r['resultado'] in ('enviado', 'rechazado') and r['dia'] >= corte}
        quitar = ya | self.suprimidos() | set(self.control.get('contestaron', []))
        return [c for c in sorted(self.contactos, key=lambda c: int(c['orden']))
                if c['email'] in antes and c['email'] not in quitar]

    def pendientes(self, dia=None):
        """Primero los que no han recibido nada; desde SEGUNDA_RONDA, además, los de la versión de Reyes."""
        quitar = self.ya_tratados() | self.suprimidos()
        nuevos = [c for c in sorted(self.contactos, key=lambda c: int(c['orden'])) if c['email'] not in quitar]
        return nuevos + (self.segunda_ronda() if (dia or fecha_hoy()) >= SEGUNDA_RONDA else [])

    def hechos_hoy(self, dia):
        return sum(1 for r in self.registro if r['dia'] == dia.isoformat() and r['resultado'] in ('enviado', 'rechazado'))

    def rebotes_de(self, dia):
        """Rebotes (por buzón o rechazados por Zoho) de los envíos de ese día, y cuántos se intentaron."""
        d = dia.isoformat()
        intentados = {r['email'] for r in self.registro if r['dia'] == d and r['resultado'] in ('enviado', 'rechazado')}
        rebotes = {s['email'] for s in self.supresion if s['motivo'] in MOTIVOS_REBOTE} & intentados
        return len(rebotes), len(intentados)

    def dudosos_de(self, dia):
        d = dia.isoformat()
        return len({s['email'] for s in self.supresion if s['motivo'] == 'rebote-dudoso'}
                   & {r['email'] for r in self.registro if r['dia'] == d})


def persistir():
    """En Actions, sube el estado cifrado a su rama para que un corte no provoque reenvíos."""
    if os.environ.get('CAMPANA_GIT_PUSH') != '1':
        return
    d = dir_estado()

    def run(*a):
        return subprocess.run(['git', '-C', d, *a], capture_output=True)
    run('add', '-A', '.')
    if run('diff', '--cached', '--quiet').returncode != 0:
        run('commit', '-q', '-m', f'estado {ahora():%Y-%m-%d %H:%M}')
    for _ in range(3):
        if run('push', '-q').returncode == 0:
            return
        time.sleep(5)
    print('AVISO: no se pudo subir el estado a GitHub (se reintenta al final).')


def ahora():
    return dt.datetime.now(TZ)


def fecha_hoy():
    return dt.date.fromisoformat(os.environ['CAMPANA_DIA']) if os.environ.get('CAMPANA_DIA') else ahora().date()


# ─── Composición y envío ───────────────────────────────────────────────────────────────────

ALT_CABECERA = {
    'ciclista': 'Ciclista en el suelo junto a su bicicleta, con su identificador Codylife Sport',
    'corredor': 'Corredor en el suelo con su identificador Codylife Sport',
}
IMAGENES = (('cabecera', 'cabecera-{plantilla}.jpg'), ('identificadores', 'identificadores.jpg'), ('ficha', 'ficha.jpg'))


def saludo_de(contacto_saludo):
    """El saludo ya viene decidido en el contacto; vacío = «Hola:» a secas."""
    s = (contacto_saludo or '').strip()
    return s if s else 'Hola:'


def componer(destino, plantilla, saludo=''):
    if plantilla not in PLANTILLAS:
        raise ValueError(f'plantilla desconocida: {plantilla}')
    import html as _html
    s = saludo_de(saludo)
    html = open(os.path.join(AQUI, 'correo.html'), encoding='utf-8').read()
    texto = open(os.path.join(AQUI, 'correo.txt'), encoding='utf-8').read()
    pre = 'Hola, equipo de '
    if s.startswith(pre) and s.endswith(':'):          # el nombre del club va en negrita, como en el diseño
        s_html = pre + '<strong>' + _html.escape(s[len(pre):-1]) + '</strong>:'
    else:
        s_html = _html.escape(s)
    html = html.replace('{SALUDO}', s_html).replace('{ALT_CABECERA}', ALT_CABECERA[plantilla])
    texto = texto.replace('{SALUDO}', s)
    if '{' in re.sub(r'<style.*?</style>', '', html, flags=re.S) or '{' in texto:
        raise ValueError('queda un marcador sin rellenar en la plantilla')
    m = EmailMessage()
    m['From'] = DE
    m['To'] = destino                     # un único destinatario, siempre
    m['Reply-To'] = REMITE
    m['Subject'] = ASUNTO
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain='codylife.net')
    m['List-Unsubscribe'] = f'<mailto:{REMITE}?subject=BAJA>'
    m.set_content(texto)
    m.add_alternative(html, subtype='html')
    parte_html = m.get_payload()[1]
    for cid, fichero in IMAGENES:
        with open(os.path.join(AQUI, 'imagenes', fichero.format(plantilla=plantilla)), 'rb') as f:
            parte_html.add_related(f.read(), 'image', 'jpeg', cid=f'<{cid}>',
                                   disposition='inline', filename=f'{cid}.jpg')
    return m


def conectar_smtp():
    s = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PUERTO, timeout=60, context=ssl.create_default_context())
    s.login(CUENTA, contrasena_zoho())
    return s


def enviar_uno(destino, plantilla, saludo=''):
    """Devuelve ('enviado'|'rechazado', detalle). Lanza Parada si Zoho no deja enviar."""
    m = componer(destino, plantilla, saludo)
    ultimo = None
    for intento in (1, 2):
        try:
            with conectar_smtp() as s:
                s.send_message(m, from_addr=REMITE, to_addrs=[destino])
            return 'enviado', ''
        except smtplib.SMTPRecipientsRefused as e:
            codigo, texto = next(iter(e.recipients.values())) if e.recipients else (0, b'')
            # 5.1.7 y 5.1.8 son bloqueo del REMITENTE; sin 5.1.x, límite o bloqueo: no es el destinatario
            if not re.search(rb'\b5\.1\.(?![78]\b)\d', texto or b'') or re.search(rb'\bblocked\b|spam', texto, re.I):
                raise Parada(f'Zoho rechaza el envío ({codigo})')
            return 'rechazado', f'destinatario rechazado {codigo}'
        except smtplib.SMTPAuthenticationError as e:
            raise Parada(f'Zoho rechaza el inicio de sesión ({e.smtp_code})')
        except smtplib.SMTPSenderRefused as e:
            raise Parada(f'Zoho rechaza el remitente ({e.smtp_code})')
        except smtplib.SMTPResponseException as e:
            raise Parada(f'Zoho rechaza el envío ({e.smtp_code})')     # sin reintentos
        except (smtplib.SMTPException, OSError) as e:
            ultimo = f'fallo de conexión con Zoho ({type(e).__name__})'
        if intento == 1:
            time.sleep(30)
    raise Parada(ultimo)


def avisar(asunto, cuerpo):
    """Aviso al responsable. Si ni eso se puede mandar, el proceso acaba en error y GitHub avisa."""
    destino = os.environ.get('CAMPANA_AVISOS_A', '').strip()
    if not destino:
        print(f'SIN DESTINO DE AVISOS (CAMPANA_AVISOS_A vacía): {asunto}')
        return False
    m = EmailMessage()
    m['From'] = DE
    m['To'] = destino
    m['Subject'] = f'{ETIQUETA} {asunto}'
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain='codylife.net')
    m.set_content(cuerpo + '\n\n— campana-clubes-2026/campana.py')
    try:
        with conectar_smtp() as s:
            s.send_message(m)
        print(f'Aviso enviado: {asunto}')
        return True
    except Exception as e:  # noqa: BLE001
        print(f'NO SE PUDO ENVIAR EL AVISO ({type(e).__name__}): {asunto}')
        return False


# ─── Lectura del buzón ─────────────────────────────────────────────────────────────────────

RE_AUTO_ASUNTO = re.compile(
    r'fuera de (la )?oficina|out of (the )?office|auto.?reply|autorespuesta|respuesta autom[aá]tica|'
    r'automatic reply|r[ée]ponse automatique|resposta autom[aàá]tica|'
    r'vacaciones|ausente|absent|abwesenheit|automatische antwort', re.I)
RE_REBOTE_ASUNTO = re.compile(
    r'undeliver|delivery status notification \(failure\)|delivery failure|'
    r'mail delivery (failed|failure|subsystem)|returned mail|failure notice|no se (ha )?pod(i|í)do entregar|'
    r'no entregado|error de entrega|non remis|nicht zustellbar', re.I)
RE_RETRASO = re.compile(r'delay|retras|warning', re.I)
RE_CORREO = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
RE_CITA = re.compile(r'^(>|-{2,}\s*(original|mensaje original)|_{5,}|el .{0,80} escribi[oó]|on .{0,80} wrote|'
                     r'de:\s|from:\s|enviado el:|sent:\s)', re.I)


def _contenido(p):
    try:
        c = p.get_content()
    except Exception:  # noqa: BLE001
        c = (p.get_payload(decode=True) or b'').decode('utf-8', 'replace')
    if isinstance(c, bytes):
        c = c.decode('utf-8', 'replace')
    return str(c)


def texto_de(msg):
    partes = []
    for p in msg.walk():
        ct = p.get_content_type()
        if p.get_content_maintype() == 'multipart' or ct == 'message/rfc822':
            continue
        if ct == 'message/delivery-status':
            partes.append(str(p))
        elif ct in ('text/plain', 'text/html', 'text/rfc822-headers'):
            c = _contenido(p)
            partes.append(re.sub(r'<[^>]+>', ' ', c) if ct == 'text/html' else c)
    for p in msg.walk():
        if p.get_content_type() == 'message/rfc822':
            partes.append(str(p))
    return '\n'.join(partes)


def texto_propio(msg):
    """Lo que escribió quien responde, sin la cita de nuestro correo (que también dice BAJA)."""
    cuerpo = None
    for p in msg.walk():
        if p.get_content_type() == 'text/plain':
            cuerpo = _contenido(p)
            break
    if cuerpo is None:
        for p in msg.walk():
            if p.get_content_type() == 'text/html':
                cuerpo = re.sub(r'<br\s*/?>|</p>|</div>', '\n', _contenido(p), flags=re.I)
                cuerpo = re.sub(r'<blockquote.*', '', cuerpo, flags=re.S | re.I)
                cuerpo = re.sub(r'<[^>]+>', ' ', cuerpo)
                break
    lineas = []
    for l in str(cuerpo or '').splitlines():
        if RE_CITA.match(l.strip()):
            break
        lineas.append(l)
    return '\n'.join(lineas)


RE_DE_ZOHO = re.compile(r'@([a-z0-9\-]+\.)*(zoho|zohocorp|zohoaccounts|zohomail)\.(com|eu|in)$')
RE_BLOQUEO = re.compile(r'5\.4\.6|rate (limit )?exceed|limit exceed|unblock|outgoing[^\n]{0,40}block', re.I)

# Avisos de seguridad de la cuenta que NO paran (decisión de Juan, 14/12/2026: el alta del alias
# clubes@ paró la campaña). Lista cerrada: solo este remitente y solo estos asuntos. Cualquier otro
# aviso de Zoho, o uno de estos que hable de bloqueo, límite o algo sospechoso, sigue parando.
SEGURIDAD_DE = 'noreply@zohoaccounts.eu'
RE_SEGURIDAD = re.compile(
    r'(agregado|añadido|added)\b.{0,40}(direcci[oó]n de correo|email address|alias)'
    r'|contraseñas? (espec[ií]ficas? )?de (la )?aplicaci[oó]n|app(lication)?[- ](specific )?password'
    r'|\bMFA\b|multi-?factor|dos factores|dos pasos|two-?(factor|step)', re.I)
RE_SEGURIDAD_NO = re.compile(
    r'bloque|block|suspen|restring|restric|l[ií]mit|sospech|suspicious|unusual|inusual|inhabitual'
    r'|desactiv|deshabilit|inhabilit|disabl|deactiv|saliente|outgoing|rechaz|reject|fallid|fail'
    r'|intento|attempt|spam|elimin|delet|cerrad|closed', re.I)
RE_CUERPO_NO = re.compile(
    r'saliente[^\n]{0,40}bloque'
    r'|(cuenta|correo|env[ií]o)s?[^\n.]{0,40}(est[aá]n?|sido|queda(do)?) (temporalmente )?(bloquead|suspendid|restringid)'
    r'|(account|mail|sending)[^\n.]{0,40}(is|are|been|was) (temporarily )?(block|suspend|restrict)', re.I)


def es_aviso_de_seguridad(de, asunto, texto):
    return (de == SEGURIDAD_DE and RE_SEGURIDAD.search(asunto) is not None
            and not RE_SEGURIDAD_NO.search(asunto) and not RE_CUERPO_NO.search(texto))


# Accesos a la cuenta: «… was recently accessed via IMAP» e inicios de sesión (decisión de Juan,
# 15/12/2026). Suele ser este motor leyendo el buzón desde GitHub Actions. Solo se ignoran si TODAS
# las IP del aviso son de GitHub Actions (que vive en Azure); con una IP de fuera, sin IP o si no se
# puede comprobar, paran como cualquier otro aviso de Zoho.
RE_ACCESO = re.compile(r'\baccess(ed)?\b.{0,40}\bIMAP\b|\bIMAP\b.{0,40}\baccess'
                       r'|\bacce(so|dido|di[oó])\b.{0,60}\bIMAP\b'
                       r'|inici(o|ado|ó) (de )?sesi[oó]n|\bsign(ed)?[- ]?in\b|\blog(ged)?[- ]?in\b', re.I)


def ips_de(texto):
    ips = set()
    for t in re.findall(r'[0-9a-fA-F:.]+', texto):
        t = t.strip('.') if t.count(':') >= 3 else t.strip('.:')
        if t.count('.') == 3 or t.count(':') >= 3:
            try:
                ips.add(ipaddress.ip_address(t))
            except ValueError:
                pass
    return ips


def _en_redes(ip, redes):
    return any(ip in ipaddress.ip_network(r) for r in redes)


def redes_github_guardadas():
    try:
        with open(os.path.join(AQUI, 'ips-github-actions.txt'), encoding='utf-8') as f:
            return f.read().split()
    except OSError:
        return []


def redes_github_en_vivo():
    try:
        with urllib.request.urlopen('https://api.github.com/meta', timeout=15) as r:
            return json.load(r)['actions']
    except Exception:  # noqa: BLE001
        return []


def son_de_github(ips):
    """Primero la lista guardada (la API limita por IP y los runners la comparten); si no, la de hoy."""
    if not ips:
        return False
    fuera = [ip for ip in ips if not _en_redes(ip, redes_github_guardadas())]
    if not fuera:
        return True
    vivas = redes_github_en_vivo()
    return all(_en_redes(ip, vivas) for ip in fuera)


# ─── Qué dice cada correo devuelto (decisión de Juan, 16/12/2026) ──────────────────────────
# «buzon»: no existe o está lleno. «bloqueo»: spam, reputación o bloqueo; para al primero.
# «dudoso»: no se entiende; conserva el límite de antes. Si hay señales de las dos cosas, es bloqueo.
RE_D_BLOQUEO = re.compile(
    r'\b5\.7\.\d+|\b5\.1\.[78]\b|\b5\.4\.6\b|\b550[- ]+SC-00\d')
RE_D_BLOQUEO_PALABRAS = re.compile(
    r'\bspam|\bjunk\b|black ?list|block ?list|\bunblock|\bblock(ed|ing)?\b|\bbloque(o|ad[oa])\b|reputa[tc]i[oó]?n?'
    r'|unsolicited|\bbulk\b|\bpolicy\b|\bpol[ií]tica\b|\b(rate|sending|hourly|daily) limit|too many|throttl|\babus'
    r'|\bRBL\b|DNSBL|\bSPF\b|\bDKIM\b|\bDMARC\b|unauthenticated|suspicious|\bvirus|\bmalware|\bphish'
    r'|content (was )?reject|\bbanned\b|\bsuspended sender|\bS31[45]0\b', re.I)
RE_D_LISTAS = re.compile(r'spamhaus|spamcop', re.I)
# Microsoft 365 cuando el dominio del destinatario no tiene ningún buzón dado de alta (22/12, paró
# asociaciones): dice «unauthenticated», pero es un destino muerto, no un bloqueo de nuestro envío.
RE_D_SIN_BUZONES = re.compile(r'no mail-enabled subscriptions', re.I)
RE_D_BUZON = re.compile(
    r'\b5\.1\.(1|10)\b|\b5\.2\.2\b'
    r'|user unknown|unknown (user|recipient|mailbox|address)|(user|recipient|mailbox|address) unknown'
    r'|no such (user|recipient|mailbox|address|person)|no mailbox here|invalid (recipient|mailbox)'
    r'|\b(user|mailbox|address|account|recipient)\b[^\n]{0,80}?\b(not found|does ?n.?t exist|does not exist|'
    r'unavailable|couldn.t be found|could not be found|is disabled|is inactive)'
    r'|(mailbox|inbox|buz[oó]n)( is| est[aá])? (full|lleno)|over ?quota|quota (is )?exceeded|exceeded[^\n]{0,30}quota'
    r'|out of storage|(buz[oó]n|usuario|direcci[oó]n|cuenta)\b[^\n]{0,60}\bno existe'
    r'|relay access denied|relaying denied|relay not permitted', re.I)
RE_D_COPIA = re.compile(r'^\s*-{3,}.*(copy|copia|original|returned|header|message).*$|^(return-path|received):'
                       r'|original message headers:', re.I | re.M)     # Microsoft 365 pega ahí NUESTRAS cabeceras (23/12)
# Zoho antepone a CUALQUIER rechazo una frase de relleno: «The reason for rejection can include email policies or
# restrictions, anti-spam policies, and invalid email address or domain». No dice nada de este correo, y paró la
# campaña el 23/12 por un buzón de Hotmail que no existe. Se quita: manda lo que dijo el servidor del destinatario.
RE_D_GENERICO = re.compile(r'(the )?reasons? for (the )?(rejection|delay|failure|delivery failure) (can|may|could|might) (include|be)\b[^.]*\.', re.I)
RE_D_SERVIDOR = re.compile(r'\b[\w\-]+(\.[\w\-]+)*\.[a-z]{2,}\b', re.I)


def diagnostico_de(msg):
    """Solo el motivo de la devolución: nunca la copia de nuestro correo, que habla de SPF y DKIM."""
    partes = []

    def ver(p):
        ct = p.get_content_type()
        if ct in ('message/rfc822', 'text/rfc822-headers'):
            return
        if ct == 'message/delivery-status':
            partes.append(re.split('original message headers:', str(p), maxsplit=1, flags=re.I)[0])
        elif p.is_multipart():
            for h in p.get_payload():
                ver(h)
        elif ct in ('text/plain', 'text/html'):
            c = _contenido(p)
            partes.append(RE_D_COPIA.split(re.sub(r'<[^>@]+>', ' ', c) if ct == 'text/html' else c, maxsplit=1)[0])
    ver(msg)
    return RE_D_GENERICO.sub(' ', re.sub(r'\s+', ' ', ' '.join(partes)))


def es_devuelto(msg):
    de = parseaddr(str(msg.get('From', '')))[1].lower()
    return (msg.get_content_type() == 'multipart/report'
            and 'delivery-status' in str(msg.get('Content-Type', '')).lower()) \
        or re.match(r'(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@', de) is not None \
        or RE_REBOTE_ASUNTO.search(str(msg.get('Subject', ''))) is not None


def tipo_devuelto(msg):
    """'buzon' | 'bloqueo' | 'dudoso' de un correo devuelto."""
    t = diagnostico_de(msg)
    if RE_D_LISTAS.search(t):
        return 'bloqueo'
    if RE_D_SIN_BUZONES.search(t):
        return 'buzon'
    t = RE_D_SERVIDOR.sub(' ', RE_CORREO.sub(' ', t))     # «mx.antispam.example» no es un rechazo por spam
    # Orden (22/12, como en la campaña de asociaciones): primero las PALABRAS de bloqueo; luego la
    # dirección muerta; y solo al final los códigos sueltos (un «554 5.7.1 Relay access denied» es un
    # servidor que no acepta esa dirección, no un bloqueo de nuestro envío).
    if RE_D_BLOQUEO_PALABRAS.search(t):
        return 'bloqueo'
    if RE_D_BUZON.search(t):
        return 'buzon'
    return 'bloqueo' if RE_D_BLOQUEO.search(t) else 'dudoso'


MOTIVO_DEVUELTO = {'buzon': 'rebote', 'dudoso': 'rebote-dudoso', 'bloqueo': 'bloqueo'}


def clasificar(msg, conocidos):
    """('rebote'|'automatica'|'baja'|'respuesta'|'otro', [correos])

    `conocidos` = direcciones a las que se ha intentado enviar: solo esas cuentan.
    """
    de = parseaddr(str(msg.get('From', '')))[1].lower()
    asunto = str(msg.get('Subject', ''))
    es_dsn = msg.get_content_type() == 'multipart/report' and \
        'delivery-status' in str(msg.get('Content-Type', '')).lower()
    de_sistema = re.match(r'(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@', de) is not None

    de_zoho = RE_DE_ZOHO.search(de) is not None and de not in conocidos
    # «Mailbox is full / Blocks limit exceeded» es un buzón lleno, no un límite de Zoho.
    buzon = es_devuelto(msg) and tipo_devuelto(msg) == 'buzon'
    if de_zoho and not buzon and RE_BLOQUEO.search(asunto + '\n' + texto_de(msg)):
        return 'zoho', []
    if de_zoho and RE_ACCESO.search(asunto):
        texto = texto_de(msg)
        propio_motor = (not RE_SEGURIDAD_NO.search(asunto) and not RE_CUERPO_NO.search(texto)
                        and son_de_github(ips_de(texto)))
        return ('otro' if propio_motor else 'zoho'), []
    if de_zoho and es_aviso_de_seguridad(de, asunto, texto_de(msg)):
        return 'otro', []
    if de_zoho and not (es_dsn or de_sistema):
        return 'zoho', []

    if es_dsn or de_sistema or RE_REBOTE_ASUNTO.search(asunto):
        fallidos, retrasados = set(), False
        if es_dsn:
            for p in msg.walk():
                if p.get_content_type() == 'message/delivery-status':
                    bloques = p.get_payload() if isinstance(p.get_payload(), list) else []
                    for b in bloques:
                        accion = str(b.get('Action', '')).lower()
                        rcpt = str(b.get('Final-Recipient', '') or b.get('Original-Recipient', ''))
                        if accion.startswith('failed'):
                            fallidos |= {x.lower() for x in RE_CORREO.findall(rcpt)}
                        elif accion.startswith('delayed'):
                            retrasados = True
            if not fallidos and retrasados:
                return 'otro', []
        for h in msg.get_all('X-Failed-Recipients', []) or []:
            fallidos |= {x.lower() for x in RE_CORREO.findall(str(h))}
        if not fallidos:
            if RE_RETRASO.search(asunto) and not RE_REBOTE_ASUNTO.search(asunto):
                return 'otro', []
            fallidos = {x.lower() for x in RE_CORREO.findall(texto_de(msg))}
        fallidos &= conocidos
        return ('rebote', sorted(fallidos)) if fallidos else ('otro', [])

    auto = str(msg.get('Auto-Submitted', 'no')).strip().lower()
    if auto not in ('', 'no') or msg.get('X-Autoreply') or msg.get('X-Autorespond') \
            or str(msg.get('Precedence', '')).strip().lower() in ('auto_reply', 'bulk', 'junk', 'list') \
            or RE_AUTO_ASUNTO.search(asunto):
        return 'automatica', []

    if de in conocidos:
        quien = [de]
    else:
        # Responde otra dirección del club: se busca la nuestra en lo que cita.
        quien = sorted({x.lower() for x in RE_CORREO.findall(texto_de(msg))} & conocidos)
        if not quien:
            return 'otro', []
    propio = texto_propio(msg) + '\n' + asunto
    if re.search(r'\bbaja\b', propio, re.I):
        return 'baja', quien
    return 'respuesta', quien   # posible pedido: NO es baja (decisión de Juan, 13/12/2026)


def avisar_pedido(est, quienes, msg):
    """Una respuesta de una persona es un posible pedido: aviso al momento, sin dar de baja a nadie.

    El aviso va a CAMPANA_AVISOS_A (el buzón del responsable), nunca a los logs."""
    nombres = {c['email']: c['nombre'] for c in est.contactos}
    clubes = ', '.join(f'{nombres.get(q, "") or "(sin nombre)"} <{q}>' for q in quienes)
    est.control['respuestas'] = est.control.get('respuestas', 0) + 1
    est.control['contestaron'] = sorted(set(est.control.get('contestaron', [])) | set(quienes))   # sin segunda ronda
    if not avisar('POSIBLE PEDIDO: ha respondido un club',
                  f'Ha respondido: {clubes}\nAsunto de su correo: {msg.get("Subject", "")}\n\n'
                  'Léelo en el buzón de clubes@codylife.net. No se le ha dado de baja.'):
        print('NO SE PUDO AVISAR DE UNA RESPUESTA (posible pedido): revisa el buzón de clubes@.')


def para_clubes(msg):
    """¿Va dirigido a clubes@? (el buzón es compartido con asociaciones)."""
    cab = ' '.join(str(msg.get(h, '')) for h in ('To', 'Cc', 'Delivered-To', 'X-Original-To', 'Envelope-To'))
    return REMITE in cab.lower()


def destinatarios_devuelto(msg):
    """A quién iba el correo devuelto: el informe DSN o X-Failed-Recipients; si no, el motivo. Vacío si no se sabe."""
    d = set()
    for p in msg.walk():
        if p.get_content_type() == 'message/delivery-status':
            for b in (p.get_payload() if isinstance(p.get_payload(), list) else []):
                d |= {x.lower() for x in RE_CORREO.findall(
                    str(b.get('Final-Recipient', '') or b.get('Original-Recipient', '')))}
    for h in msg.get_all('X-Failed-Recipients', []) or []:
        d |= {x.lower() for x in RE_CORREO.findall(str(h))}
    if not d:
        d = {x.lower() for x in RE_CORREO.findall(diagnostico_de(msg))}
    return {x for x in d if not re.search(r'@(codylife\.(net|com)|([\w-]+\.)*zoho\.\w+)$', x)
            and not re.match(r'(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@', x)}


def es_de_mi_lista(est, msg, conocidos):
    """El buzón es COMPARTIDO entre clubes y asociaciones (dos paradas falsas, 22/12): un rebote solo
    cuenta para parar si iba a alguien de la lista de ESTA campaña. Si no se sabe a quién iba, cuenta."""
    dest = destinatarios_devuelto(msg)
    lista = ({x.lower() for x in conocidos} | {c['email'].lower() for c in est.contactos}
             | {s['email'].lower() for s in est.supresion})
    return not dest or bool(dest & lista)


def tratar(est, msg, conocidos, cuenta):
    """Aplica lo que dice un correo del buzón: rebote y BAJA suprimen; una respuesta avisa.

    Los avisos de Zoho valen siempre (la cuenta es la misma); todo lo demás, solo si va a clubes@.
    """
    clase, quienes = clasificar(msg, conocidos)
    if clase != 'zoho' and not para_clubes(msg):
        clase, quienes = 'otro', []
    cuenta[clase] += 1
    motivo = {'rebote': 'rebote', 'baja': 'baja'}.get(clase)
    if clase != 'zoho' and es_devuelto(msg):
        tipo = tipo_devuelto(msg)
        cuenta['bloqueo'] += tipo == 'bloqueo' and es_de_mi_lista(est, msg, conocidos)
        if clase == 'rebote':
            motivo = MOTIVO_DEVUELTO[tipo]
    for q in quienes:
        if motivo and est.suprimir(q, motivo):
            cuenta['nuevos_suprimidos'] += 1
    if clase == 'respuesta':
        avisar_pedido(est, quienes, msg)


class CarpetaIlegible(Exception):
    """No se pudo abrir una carpeta del buzón: se para en error, nunca se da por vacía."""


# Zoho reparte los devueltos; desde el 23/12 un filtro de Juan los lleva a «Rebotes».
CARPETAS = ('INBOX', 'Notification', 'Correo no deseado', 'Rebotes')


def leer_buzon(est):
    """Procesa los correos nuevos (en solo lectura: no los marca como leídos). Devuelve recuentos."""
    conocidos = set(est.enviados())
    cuenta = {'zoho': 0, 'bloqueo': 0, 'rebote': 0, 'baja': 0, 'respuesta': 0, 'automatica': 0, 'otro': 0,
              'nuevos_suprimidos': 0}
    im = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PUERTO, ssl_context=ssl.create_default_context())
    try:
        im.login(CUENTA, contrasena_zoho())
        for carpeta in CARPETAS:
            # INBOX conserva su marca de siempre; las demás, cada una la suya.
            marca = est.control if carpeta == 'INBOX' else \
                est.control.setdefault('carpetas', {}).setdefault(carpeta, {'uidvalidity': None, 'ultimo_uid': 0})
            if im.select(f'"{carpeta}"', readonly=True)[0] != 'OK':
                raise CarpetaIlegible(carpeta)
            _, v = im.response('UIDVALIDITY')
            uidvalidity = v[0].decode() if v and v[0] else None
            if marca.get('uidvalidity') != uidvalidity:
                marca['ultimo_uid'] = 0
            desde = marca.get('ultimo_uid', 0)
            # La primera vez que se abre una carpeta nueva, solo lo llegado desde que empezó la campaña.
            criterio = f'UID {desde + 1}:*' if desde or carpeta == 'INBOX' else f'SINCE {INICIO_LECTURA:%d-%b-%Y}'
            ok, datos = im.uid('search', None, criterio)
            if ok != 'OK':
                raise CarpetaIlegible(carpeta)
            for uid in sorted(int(u) for u in (datos[0] or b'').split() if int(u) > desde):
                _, d = im.uid('fetch', str(uid), '(BODY.PEEK[])')
                crudo = next((x[1] for x in d if isinstance(x, tuple)), None)
                if crudo:
                    tratar(est, email.message_from_bytes(crudo, policy=email.policy.default), conocidos, cuenta)
                marca['ultimo_uid'] = max(marca.get('ultimo_uid', 0), uid)
            marca['uidvalidity'] = uidvalidity
        est.control['automaticas'] = est.control.get('automaticas', 0) + cuenta['automatica']
    finally:
        try:
            im.logout()
        except Exception:  # noqa: BLE001
            pass
    return cuenta


# ─── Calendario ────────────────────────────────────────────────────────────────────────────

def cupo(dia, control):
    """Cupo del día según la escala y lo que pasó el último día de envío."""
    if dia.weekday() >= 5 or dia in FESTIVOS or not PRIMER_DIA <= dia <= ULTIMO_DIA:
        return 0
    cupos = control.get('cupos', {})
    if dia.isoformat() in cupos:
        return cupos[dia.isoformat()]
    previos = sorted(d for d in cupos if d < dia.isoformat())
    if not previos:
        return ESCALA[0]
    previo = cupos[previos[-1]]
    nivel = ESCALA.index(previo) if previo in ESCALA else len(ESCALA) - 1
    if previos[-1] not in control.get('incidencias', []):
        nivel = min(nivel + 1, len(ESCALA) - 1)
    return ESCALA[nivel]


def ultimo_dia_con_envios(est, antes_de):
    dias = sorted({r['dia'] for r in est.registro
                   if r['resultado'] in ('enviado', 'rechazado') and r['dia'] < antes_de.isoformat()})
    return dt.date.fromisoformat(dias[-1]) if dias else None


def supera_umbral(reb, total, dudosos=0):
    """`reb` son todos los rebotes del día; `dudosos`, los que no se entienden (incluidos en `reb`)."""
    buzon = reb - dudosos
    return (buzon >= MINIMO_BUZON and buzon / max(total, 1) > UMBRAL_BUZON) \
        or dudosos / max(total, MINIMO_DENOMINADOR) > UMBRAL_DUDOSOS


# ─── Órdenes ───────────────────────────────────────────────────────────────────────────────

def parar(est, motivo, resumen='', zoho=False, avisar_correo=True):
    est.control['parado'] = True
    est.control['motivo'] = motivo
    est.control['parado_el'] = ahora().isoformat(timespec='seconds')
    if zoho and est.control.get('cupos'):      # ese día de envío no cuenta para subir de escalón
        est.control.setdefault('incidencias', []).append(max(est.control['cupos']))
    est.guardar()
    ok = avisar_correo and avisar(
        'PARADA: ' + motivo,
        f'La campaña se ha parado sola.\n\nMotivo: {motivo}\n\n{resumen}\n\n'
        'No se enviará nada más hasta que se reanude a mano (orden «reanudar»).\n'
        'Revisa el buzón de clubes@codylife.net.')
    print(f'PARADA: {motivo}')
    # Sin correo posible, el proceso acaba en error y es GitHub quien avisa.
    raise SystemExit(0 if ok else 2)


def autorizado():
    ruta = os.path.join(dir_estado(), 'autorizado')
    return os.path.exists(ruta) and open(ruta, encoding='utf-8').read().strip() == 'si'


def orden_dia(simular=False, maximo=None, enviar=None, dormir=time.sleep, leer=None):
    """`enviar`, `dormir` y `leer` se sustituyen solo en las pruebas (pruebas.py)."""
    enviar = enviar or enviar_uno
    leer = leer or leer_buzon
    est = Estado()
    hoy = fecha_hoy()
    if est.control.get('parado'):
        print(f'Campaña parada desde {est.control.get("parado_el")}: {est.control.get("motivo")}. No se envía nada.')
        return
    def revisar_buzon():
        c = leer(est)
        est.guardar()
        if c.get('zoho'):
            parar(est, 'ha llegado un aviso de Zoho al buzón', resumen_texto(est), zoho=True)
        if c.get('bloqueo'):
            parar(est, 'un correo devuelto por spam o bloqueo', resumen_texto(est), zoho=True)
        return c

    # Sin autorización no sale nada a los clubes, pero el buzón se sigue leyendo: los que ya recibieron
    # el correo pueden contestar con un pedido, y el aviso al responsable no puede esperar a enero.
    print('Buzón:', json.dumps(revisar_buzon(), ensure_ascii=False))
    if not autorizado():
        print('Campaña NO autorizada (el fichero «autorizado» no dice «si»): no se envía nada.')
        return
    objetivo = cupo(hoy, est.control)
    falta = max(0, objetivo - est.hechos_hoy(hoy))
    if maximo is not None:
        falta = min(falta, maximo)
    print(f'Día {hoy}: cupo {objetivo}, ya hechos {est.hechos_hoy(hoy)}, a enviar ahora {falta}.')
    previo = ultimo_dia_con_envios(est, hoy)
    if previo:
        reb, tot = est.rebotes_de(previo)
        if supera_umbral(reb, tot, est.dudosos_de(previo)):
            parar(est, f'rebotes del {previo:%d/%m}: {reb} de {tot}', resumen_texto(est))
    if falta == 0:
        return

    pend = est.pendientes(hoy)
    if not pend and hoy < SEGUNDA_RONDA and est.segunda_ronda():
        print(f'Primera ronda terminada: la segunda empieza el {SEGUNDA_RONDA:%d/%m}.')
        return
    if not pend:
        print('No quedan contactos pendientes: la campaña ha terminado.')
        if not est.control.get('fin_avisado'):
            est.control['fin_avisado'] = True
            est.guardar()
            avisar('Campaña terminada', resumen_texto(est))
        return

    est.control.setdefault('cupos', {})[hoy.isoformat()] = objetivo
    if not simular and ahora().time() < HORA_INICIO:      # el cron va en UTC: nunca antes de las 9:00
        espera = (dt.datetime.combine(hoy, HORA_INICIO, TZ) - ahora()).total_seconds()
        if espera > 3600:
            print('Demasiado pronto: no se envía.')
            return
        dormir(max(0, espera))

    inicio = time.monotonic()
    enviados_ahora = rechazos_seguidos = 0
    lote = pend[:falta]
    for i, c in enumerate(lote, 1):
        if not simular and (ahora().time() >= HORA_TOPE or (time.monotonic() - inicio) / 60 > LIMITE_TANDA_MIN):
            print('Fin de tanda por hora o duración: lo sigue la tanda siguiente.')
            break
        if not simular and est.registro:       # entre tandas también se respeta la pausa mínima
            hace = (ahora() - dt.datetime.fromisoformat(est.registro[-1]['fecha_hora'])).total_seconds()
            dormir(max(0, PAUSA[0] - hace))
        try:
            res, det = enviar(c['email'], c['plantilla'], c.get('saludo', ''))
        except Parada as p:
            parar(est, str(p), resumen_texto(est, hoy), zoho=True)
        est.registro.append({'fecha_hora': ahora().isoformat(timespec='seconds'), 'dia': hoy.isoformat(),
                             'email': c['email'], 'plantilla': c['plantilla'], 'resultado': res, 'detalle': det})
        if res == 'rechazado':
            est.suprimir(c['email'], 'rechazo')
            rechazos_seguidos += 1
            if rechazos_seguidos >= 2:
                parar(est, 'Zoho rechaza destinatarios seguidos (2)', resumen_texto(est, hoy))
        else:
            rechazos_seguidos = 0
            enviados_ahora += 1
        est.guardar()                          # tras CADA envío: un corte no puede provocar repetidos
        if i % CADA_N_BUZON == 0 or i == len(lote):
            revisar_buzon()
            reb, tot = est.rebotes_de(hoy)
            print(f'  {tot} intentados hoy, {reb} rebotes')
            if supera_umbral(reb, tot, est.dudosos_de(hoy)):
                parar(est, f'rebotes de hoy: {reb} de {tot}', resumen_texto(est, hoy))
        if i < len(lote):
            dormir(random.uniform(*PAUSA))
    est.guardar()
    print(f'Tanda terminada: {enviados_ahora} enviados ahora.')
    if est.hechos_hoy(hoy) >= objetivo or not est.pendientes(hoy):
        if not simular:
            dormir(PAUSA[0])                   # el resumen también cuenta para el ritmo
        if not avisar(f'Resumen del {hoy:%d/%m}', resumen_texto(est, hoy)):
            parar(est, 'no se pudo enviar el resumen por Zoho', zoho=True, avisar_correo=False)


def resumen_texto(est, dia=None):
    motivos = {}
    for s in est.supresion:
        motivos[s['motivo']] = motivos.get(s['motivo'], 0) + 1
    lineas = []
    if dia:
        reb, tot = est.rebotes_de(dia)
        lineas.append(f'Hoy ({dia:%d/%m}): {tot} intentados, {reb} rebotes conocidos por ahora.')
    lineas += [f'Total enviados: {sum(1 for r in est.registro if r["resultado"] == "enviado")} de {len(est.contactos)} contactos.',
               f'Pendientes: {len(est.pendientes(dia))}. Recibieron la versión de Reyes y les toca la nueva desde el '
               f'{SEGUNDA_RONDA:%d/%m}: {len(est.segunda_ronda())}.',
               f'Rebotes: {sum(motivos.get(m, 0) for m in MOTIVOS_REBOTE)} · Bajas (BAJA): {motivos.get("baja", 0)} · '
               f'Respuestas de clubes (posibles pedidos, avisadas una a una): {est.control.get("respuestas", 0)}.',
               f'Respuestas automáticas (no cuentan como baja): {est.control.get("automaticas", 0)}.']
    return '\n'.join(lineas)


def orden_buzon():
    est = Estado()
    c = leer_buzon(est)
    est.guardar()
    print('Buzón:', json.dumps(c, ensure_ascii=False))


def orden_estado():
    est = Estado()
    print(resumen_texto(est, ahora().date()))
    print('Autorizada:', autorizado(), '· Parada:', est.control.get('parado'), est.control.get('motivo', ''))
    dias = {}
    for r in est.registro:
        dias.setdefault(r['dia'], {}).setdefault(r['resultado'], 0)
        dias[r['dia']][r['resultado']] += 1
    for d in sorted(dias):
        print(' ', d, dias[d])


def orden_reanudar(leer=None):
    est = Estado()
    c = (leer or leer_buzon)(est)
    if c.get('zoho') or c.get('bloqueo'):      # algo nuevo que nadie ha mirado: primero, la orden «buzon»
        raise SystemExit('Hay un aviso de Zoho o un bloqueo sin revisar: no se reanuda ni se guarda nada.')
    print('Buzón:', json.dumps(c, ensure_ascii=False))
    est.control.update(parado=False, motivo='', reanudado_el=ahora().isoformat(timespec='seconds'))
    est.guardar()
    print('Campaña reanudada.')


def orden_falsa_alarma(leer=None):
    """Reanuda tras un aviso que no era de envío: además de quitar la parada, ese día deja de contar
    como incidencia (la escalera sube). Si al releer el buzón hay otro aviso de Zoho, no reanuda."""
    est = Estado()
    if not est.control.get('parado') or 'aviso de Zoho' not in (est.control.get('motivo') or ''):
        raise SystemExit('No hay una parada por aviso de Zoho: no se cambia nada.')
    c = (leer or leer_buzon)(est)
    if c.get('zoho') or c.get('bloqueo'):
        raise SystemExit('Hay OTRO aviso de Zoho sin revisar: no se reanuda ni se guarda nada.')
    dia = max(est.control.get('cupos') or [''])
    est.control['incidencias'] = [d for d in est.control.get('incidencias') or [] if d != dia]
    est.control.update(parado=False, motivo='', reanudado_el=ahora().isoformat(timespec='seconds'))
    est.guardar()
    print('Falsa alarma: campaña reanudada, sin incidencia.')
    orden_estado()


def orden_revisar():
    """Enumera los avisos de Zoho y del sistema desde el 14/12, en TODAS las carpetas. No guarda nada.

    El log es público: asuntos sin direcciones y, de las IP, solo si son de GitHub."""
    conocidos = set(Estado().enviados())
    im = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PUERTO, ssl_context=ssl.create_default_context())
    try:
        im.login(CUENTA, contrasena_zoho())
        _, carpetas = im.list()
        for c in carpetas:
            nombre = re.search(r'("(?:[^"\\\\]|\\\\.)*"|\S+)\s*$', c.decode()).group(1)
            ok, _ = im.select(nombre, readonly=True)
            if ok != 'OK':
                print(f'{nombre}: NO SE PUDO ABRIR')
                continue
            _, d = im.uid('search', None, 'SINCE 14-Dec-2026')
            uids = d[0].split() if d and d[0] else []
            print(f'{nombre}: {len(uids)} correos desde el 14/12')
            for u in uids:
                _, x = im.uid('fetch', u.decode(), '(BODY.PEEK[])')
                crudo = next((y[1] for y in x if isinstance(y, tuple)), None)
                if not crudo:
                    print('  un correo NO SE PUDO LEER')
                    continue
                m = email.message_from_bytes(crudo, policy=email.policy.default)
                de = parseaddr(str(m.get('From', '')))[1].lower()
                sistema = re.match(r'(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@', de)
                if not (sistema or RE_DE_ZOHO.search(de)):
                    continue
                ips = ips_de(texto_de(m)) if not sistema else set()
                origen = 'sin IP' if not ips else 'IP de GitHub' if son_de_github(ips) else 'IP DE FUERA'
                asunto = RE_CORREO.findall(str(m.get('Subject', ''))) and re.sub(
                    r'\S+@\S+', '(dirección)', str(m.get('Subject', ''))) or str(m.get('Subject', ''))
                print(f'  {m.get("Date", "")} | {"sistema" if sistema else de} | {asunto} | {origen}'
                      f' | {clasificar(m, conocidos)[0]}')
    finally:
        try:
            im.logout()
        except Exception:  # noqa: BLE001
            pass


def huella_correo(correo):
    """Huella de una dirección para el log público: HMAC con la clave de la campaña, 12 caracteres.
    Solo quien tiene la clave puede cruzarla con las listas; la dirección no sale nunca."""
    import hmac
    import hashlib
    return hmac.new(_clave_env()['CAMPANA_CLAVE'].encode(), correo.lower().encode(), hashlib.sha256).hexdigest()[:12]


def orden_devueltos():
    """Solo lectura: el motivo de cada correo devuelto desde el 14/12, para leerlo en el log PÚBLICO.

    Direcciones y servidores tapados; del servidor solo se dice el proveedor si es uno conocido."""
    proveedores = ('google', 'outlook', 'hotmail', 'microsoft', 'yahoo', 'zoho', 'serviciodecorreo', 'ionos',
                   '1and1', 'ovh', 'arsys', 'dinahosting', 'cdmon', 'hostinger', 'webempresa', 'raiolanetworks',
                   'telefonica', 'movistar', 'orange', 'vodafone', 'gmx', 'icloud', 'apple', 'proofpoint',
                   'mimecast', 'barracuda', 'spamhaus', 'spamcop')
    im = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PUERTO, ssl_context=ssl.create_default_context())
    try:
        im.login(CUENTA, contrasena_zoho())
        for carpeta in CARPETAS:
            if im.select(f'"{carpeta}"', readonly=True)[0] != 'OK':
                print(f'{carpeta}: NO SE PUDO ABRIR')
                continue
            _, d = im.uid('search', None, 'SINCE 14-Dec-2026')
            for u in (d[0].split() if d and d[0] else []):
                _, x = im.uid('fetch', u.decode(), '(BODY.PEEK[])')
                crudo = next((y[1] for y in x if isinstance(y, tuple)), None)
                if not crudo:
                    print(f'{carpeta}: un correo NO SE PUDO LEER')
                    continue
                m = email.message_from_bytes(crudo, policy=email.policy.default)
                if not es_devuelto(m):
                    continue
                t = diagnostico_de(m)
                prov = sorted({p for p in proveedores if p in t.lower()})
                t = RE_CORREO.sub('(dirección)', t)
                t = re.sub(r'\b\d{1,3}(\.\d{1,3}){3}\b', '(IP)', RE_D_SERVIDOR.sub('(servidor)', t))
                huellas = ', '.join(huella_correo(x) for x in sorted(destinatarios_devuelto(m))) or 'ninguno'
                print(f'== {m.get("Date", "")} | {carpeta} | para clubes@: {para_clubes(m)}'
                      f' | destinatario (huella): {huellas}'
                      f' | clasificado: {tipo_devuelto(m)} | proveedores nombrados: {", ".join(prov) or "ninguno"}')
                print('   ' + t[:2500])
    finally:
        try:
            im.logout()
        except Exception:  # noqa: BLE001
            pass


def orden_importar(fichero):
    """Añade los clubes de un CSV ya filtrado (email,nombre,saludo,categoria,provincia,plantilla).

    Sirve para la lista inicial y para las tandas nuevas: los que ya están (o están suprimidos)
    no se tocan ni se repiten, y los nuevos van al final de la cola.
    """
    est = Estado()
    vistos = {c['email'] for c in est.contactos} | est.suprimidos()
    filas = list(est.contactos)
    nuevos = repetidos = 0
    with open(fichero, encoding='utf-8') as fh:
        for n, r in enumerate(csv.DictReader(fh), 2):
            e = r['email'].strip().lower()
            if not RE_CORREO.fullmatch(e):
                raise SystemExit(f'{os.path.basename(fichero)}: dirección inválida en la línea {n}')
            if r['plantilla'] not in PLANTILLAS:
                raise SystemExit(f'{os.path.basename(fichero)}: plantilla desconocida en la línea {n}')
            if e in vistos:
                repetidos += 1
                continue
            vistos.add(e)
            filas.append({'orden': len(filas) + 1, 'email': e, 'nombre': r.get('nombre', ''),
                          'saludo': r.get('saludo', ''), 'categoria': r.get('categoria', ''),
                          'provincia': r.get('provincia', ''), 'plantilla': r['plantilla'],
                          'fichero': os.path.basename(fichero)})
            nuevos += 1
    escribir_csv('contactos', filas, C_CONTACTOS)
    por = {}
    for r in filas:
        por[r['plantilla']] = por.get(r['plantilla'], 0) + 1
    print(f'{nuevos} clubes nuevos, {repetidos} ya estaban. Total en cola: {len(filas)}', por)


def orden_prueba(destinos):
    """Las dos versiones a las direcciones dadas (no toca el estado)."""
    for d in destinos:
        for plantilla in PLANTILLAS:
            res, det = enviar_uno(d, plantilla, 'Hola, equipo de Club de Prueba:')
            print(f'destino {destinos.index(d) + 1}, {plantilla}: {res} {det}'.strip())
            time.sleep(PAUSA[0] if not os.environ.get('CAMPANA_PRUEBA_RAPIDA') else 3)


RE_MAILTESTER = re.compile(r'^[a-z0-9.\-]+@srv\d+\.mail-tester\.com$')


def orden_mailtester(destino, plantilla):
    """UN correo a una dirección de mail-tester (y a ninguna otra): para la nota antes de la prueba."""
    destino = destino.strip().lower()
    if not RE_MAILTESTER.fullmatch(destino):
        raise SystemExit('Solo se admite una dirección de mail-tester (…@srvN.mail-tester.com). No se envía nada.')
    if plantilla not in PLANTILLAS:
        raise SystemExit(f'Plantilla desconocida: {plantilla}')
    try:
        res, det = enviar_uno(destino, plantilla, 'Hola, equipo de Club de Prueba:')
    except Parada as p:
        raise SystemExit(f'ENVÍO FALLIDO: {p}')
    print(f'mail-tester «{plantilla}»: {res} {det}'.strip())


def orden_prueba_avisos():
    """Las DOS versiones a CAMPANA_AVISOS_A y lectura del buzón. Nunca a clubes."""
    destino = os.environ.get('CAMPANA_AVISOS_A', '').strip()
    if not destino:
        raise SystemExit('Falta CAMPANA_AVISOS_A: no se envía nada.')
    for plantilla in PLANTILLAS:
        try:
            res, det = enviar_uno(destino, plantilla, 'Hola, equipo de Club de Prueba:')
        except Parada as p:
            raise SystemExit(f'ENVÍO FALLIDO: {p}')
        print(f'Prueba «{plantilla}» a CAMPANA_AVISOS_A: {res} {det}'.strip())
        if res != 'enviado':
            raise SystemExit(1)
        time.sleep(30)
    est = Estado()
    c = leer_buzon(est)
    est.guardar()
    print('Buzón leído por IMAP:', json.dumps(c, ensure_ascii=False))


def main(a):
    if not a:
        print(__doc__)
        return
    o = a[0]
    if o == 'importar':
        orden_importar(a[1])
    elif o == 'prueba':
        orden_prueba(a[1:])
    elif o == 'dia':
        orden_dia(maximo=int(a[a.index('--max') + 1]) if '--max' in a else None)
    elif o == 'buzon':
        orden_buzon()
    elif o == 'mailtester':
        orden_mailtester(a[1], a[2] if len(a) > 2 else 'corredor')
    elif o == 'prueba-avisos':
        orden_prueba_avisos()
    elif o == 'estado':
        orden_estado()
    elif o == 'falsa-alarma':
        orden_falsa_alarma()
    elif o == 'revisar':
        orden_revisar()
    elif o == 'devueltos':
        orden_devueltos()
    elif o == 'reanudar':
        orden_reanudar()
    else:
        raise SystemExit(f'Orden desconocida: {o}')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        # En los logs nunca el mensaje de una excepción (puede llevar direcciones): solo el tipo.
        print(f'ERROR {type(e).__name__}' + ('' if EN_ACTIONS else f': {e}'))
        if EN_ACTIONS:
            avisar('ERROR en la campaña', f'El proceso ha fallado con {type(e).__name__}. Mira el log de Actions.')
        raise SystemExit(1)
