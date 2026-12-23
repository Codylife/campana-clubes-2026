#!/usr/bin/env python3
"""Pruebas de campana.py (clubes) sin red y con contactos ficticios (@example.org).

    python3 pruebas.py

Comprueban lo que la campaña promete, desde el uso: el cupo de cada día, que nunca se repite
un destinatario, que se para con los rebotes y con los rechazos de Zoho, y cómo se lee el buzón.
"""
import datetime as dt
import email
import email.policy
import os
import sys
import tempfile
import re
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import campana as C  # noqa: E402
# Mismo cifrado con menos vueltas: con las 200.000 de verdad la batería tardaba 14 minutos.
C.OPENSSL = [('1000' if x == '200000' else x) for x in C.OPENSSL]

N_CONTACTOS = 400


def msg(crudo):
    return email.message_from_string(crudo.strip() + '\n', policy=email.policy.default)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['CAMPANA_ESTADO'] = self.tmp.name
        os.environ['CAMPANA_CLAVE'] = 'clave-de-prueba-no-es-la-real'
        os.environ.pop('CAMPANA_GIT_PUSH', None)
        os.environ.pop('CAMPANA_AVISOS_A', None)
        filas = [{'orden': i, 'email': f'club{i}@example.org', 'nombre': f'Club {i}', 'categoria': '',
                  'saludo': f'Hola, equipo de Club {i}:' if i % 5 else '', 'provincia': '',
                  'plantilla': 'ciclista' if i % 7 == 0 else 'corredor', 'fichero': 'x'} for i in range(1, N_CONTACTOS + 1)]
        C.escribir_csv('contactos', filas, C.C_CONTACTOS)
        self.enviados = []
        self.avisos = []
        self._avisar = C.avisar
        C.avisar = lambda a, c: self.avisos.append(a) or True

    def tearDown(self):
        C.avisar = self._avisar
        os.environ.pop('CAMPANA_DIA', None)
        self.tmp.cleanup()

    def autorizar(self, valor='si'):
        with open(os.path.join(self.tmp.name, 'autorizado'), 'w') as f:
            f.write(valor + '\n')

    def enviar(self, destino, plantilla, saludo=''):
        self.enviados.append((destino, plantilla))
        return 'enviado', ''

    def dia(self, fecha, enviar=None, leer=None):
        os.environ['CAMPANA_DIA'] = fecha
        try:
            C.orden_dia(simular=True, enviar=enviar or self.enviar, dormir=lambda s: None,
                        leer=leer or (lambda est: {}))
        except SystemExit:
            pass


class Calendario(Base):
    def test_sin_autorizacion_no_sale_nada(self):
        self.dia('2027-01-11')                  # sin fichero «autorizado»
        for valor in ('no', 'sí', 'SI', ''):    # solo «si» exacto autoriza
            self.autorizar(valor)
            self.dia('2027-01-11')
        self.assertEqual(self.enviados, [])
        self.autorizar('si')
        self.dia('2027-01-11')
        self.assertEqual(len(self.enviados), 30)

    def test_el_calendario_de_enero(self):
        self.autorizar()
        for fecha, n in {'2026-12-16': 0, '2026-12-17': 0, '2026-12-18': 0, '2026-12-21': 0, '2027-01-08': 0,
                         '2027-01-11': 30, '2027-01-12': 30, '2027-01-13': 30, '2027-01-16': 0, '2027-01-17': 0,
                         '2027-01-18': 30, '2027-02-01': 0}.items():
            antes = len(self.enviados)
            self.dia(fecha)
            self.assertEqual(len(self.enviados) - antes, n, fecha)

    def como_esta_de_verdad(self):
        """El estado real del 16/12: 215 clubes, 64 con la versión de Reyes, 2 de ellos rebotados."""
        self.autorizar()
        C.escribir_csv('contactos', C.leer_csv('contactos')[:215], C.C_CONTACTOS)
        est = C.Estado()
        est.registro = [{'fecha_hora': f'2026-12-{15 if i <= 30 else 16}T10:00:00+01:00', 'dia': f'2026-12-{15 if i <= 30 else 16}',
                         'email': f'club{i}@example.org', 'plantilla': 'corredor', 'resultado': 'enviado', 'detalle': ''}
                        for i in range(1, 65)]
        est.control['cupos'] = {'2026-12-15': 30, '2026-12-16': 60}
        for i in (40, 50):
            est.suprimir(f'club{i}@example.org', 'rebote')
        est.guardar()

    def test_30_al_dia_primero_los_151_nuevos_y_despues_los_de_reyes(self):
        self.como_esta_de_verdad()
        est = C.Estado()
        est.suprimir('club1@example.org', 'baja')
        est.control['contestaron'] = ['club2@example.org']
        est.guardar()
        por_dia = {}
        for d in ('11', '12', '13', '14', '15', '18', '19', '20', '21'):
            antes = len(self.enviados)
            self.dia(f'2027-01-{d}')
            por_dia[d] = [x for x, _ in self.enviados[antes:]]
        self.assertEqual({d: len(v) for d, v in por_dia.items()},
                         {'11': 30, '12': 30, '13': 30, '14': 30, '15': 30, '18': 30, '19': 30, '20': 1, '21': 0})
        todos = [x for v in por_dia.values() for x in v]; primera = todos[:151]
        self.assertEqual(primera, [f'club{i}@example.org' for i in range(65, 216)], 'primero, los que no han recibido nada')
        self.assertEqual(set(todos[151:]), {f'club{i}@example.org' for i in range(1, 65) if i not in (1, 2, 40, 50)})
        self.assertEqual(len({d for d, _ in self.enviados}), len(self.enviados), 'nadie recibe dos veces la versión nueva')
        self.assertEqual([a for a in self.avisos if a == 'Campaña terminada'], ['Campaña terminada'], 'una vez y al final')

    def test_si_nadie_contesta_acaba_el_20(self):
        self.como_esta_de_verdad()
        n = []
        for d in ('11', '12', '13', '14', '15', '18', '19', '20', '21'):
            antes = len(self.enviados)
            self.dia(f'2027-01-{d}')
            n.append(len(self.enviados) - antes)
        self.assertEqual(n, [30, 30, 30, 30, 30, 30, 30, 3, 0])

    def test_sin_autorizacion_se_sigue_leyendo_el_buzon(self):
        leido = []
        self.autorizar('no')
        self.dia('2026-12-17', leer=lambda e: leido.append(1) or {})
        self.assertEqual((leido, self.enviados), ([1], []))

    def test_tras_un_rechazo_de_zoho_no_sube(self):
        self.autorizar()

        def rechaza(d, p, s=''):
            raise C.Parada('Zoho rechaza el envío (550)')
        self.dia('2027-01-11', enviar=rechaza)
        C.orden_reanudar(leer=lambda e: {})
        self.dia('2027-01-12')
        self.assertEqual(len(self.enviados), 30, 'se queda en la cifra del día anterior')

    def test_aviso_de_zoho_de_la_noche_para_y_no_sube(self):
        self.autorizar()
        self.dia('2027-01-11')
        self.enviados.clear()
        self.dia('2027-01-12', leer=lambda e: {'zoho': 1})
        self.assertEqual(self.enviados, [])
        self.assertTrue(C.Estado().control['parado'])
        C.orden_reanudar(leer=lambda e: {})
        self.dia('2027-01-13')
        self.assertEqual(len(self.enviados), 30)

    def test_si_el_resumen_no_sale_se_para(self):
        self.autorizar()
        C.avisar = lambda a, c: False
        self.dia('2027-01-11')
        self.assertTrue(C.Estado().control['parado'])

    def test_el_ritmo_no_pasa_de_15_por_hora(self):
        self.assertGreaterEqual(C.PAUSA[0], 240)

    def test_repetir_el_dia_no_reenvia_y_completa_el_cupo(self):
        self.autorizar()
        os.environ['CAMPANA_DIA'] = '2027-01-11'
        C.orden_dia(simular=True, maximo=10, enviar=self.enviar, dormir=lambda s: None, leer=lambda e: {})
        self.dia('2027-01-11')          # segunda tanda del mismo día
        self.dia('2027-01-11')          # tercera: ya no queda cupo
        self.assertEqual(len(self.enviados), 30)
        self.assertEqual(len({d for d, _ in self.enviados}), 30)

    def test_orden_y_plantilla_y_un_solo_destinatario(self):
        self.autorizar()
        self.dia('2027-01-11')
        self.assertEqual([d for d, _ in self.enviados], [f'club{i}@example.org' for i in range(1, 31)])
        self.assertEqual(self.enviados[6][1], 'ciclista')
        self.assertEqual(self.enviados[0][1], 'corredor')

    def test_suprimidos_no_reciben_nada(self):
        self.autorizar()
        est = C.Estado()
        est.suprimir('club1@example.org', 'baja')
        est.suprimir('club2@example.org', 'rebote')
        est.guardar()
        self.dia('2027-01-11')
        destinos = [d for d, _ in self.enviados]
        self.assertNotIn('club1@example.org', destinos)
        self.assertNotIn('club2@example.org', destinos)
        self.assertEqual(len(destinos), 30)


class Paradas(Base):
    def test_cuatro_buzones_inexistentes_y_mas_del_10_por_ciento_paran(self):
        self.autorizar()

        def leer(est):   # a los 5 envíos, 4 rebotes
            for d, _ in self.enviados[:4]:
                est.suprimir(d, 'rebote')
            return {}
        self.dia('2027-01-11', leer=leer)
        self.assertEqual(len(self.enviados), 5)
        self.assertTrue(C.Estado().control['parado'])
        self.assertTrue(any('PARADA' in a for a in self.avisos))
        self.enviados.clear()
        self.dia('2027-01-12')
        self.assertEqual(self.enviados, [], 'parada = no se envía nada al día siguiente')

    def test_un_rebote_con_pocos_envios_no_para(self):
        self.autorizar()

        def leer(est):
            if self.enviados:
                est.suprimir(self.enviados[0][0], 'rebote')
            return {}
        self.dia('2027-01-11', leer=leer)          # 1 de 30 = 3 %, no pasa del 5 %
        self.assertEqual(len(self.enviados), 30)
        self.assertFalse(C.Estado().control['parado'])

    def test_rebotes_que_llegan_tarde_paran_al_dia_siguiente(self):
        self.autorizar()
        self.dia('2027-01-11')                      # 30 enviados sin rebotes a la vista
        hechos = [d for d, _ in self.enviados]
        self.enviados.clear()

        def leer(est):                              # por la noche rebotan 4 de 30 = 13 %
            for d in hechos[:4]:
                est.suprimir(d, 'rebote')
            return {}
        self.dia('2027-01-12', leer=leer)
        self.assertEqual(self.enviados, [])
        self.assertTrue(C.Estado().control['parado'])

    def test_zoho_rechaza_el_inicio_de_sesion(self):
        self.autorizar()

        def enviar(d, p, s=''):
            if len(self.enviados) == 3:
                raise C.Parada('Zoho rechaza el inicio de sesión (535)')
            return self.enviar(d, p)
        self.dia('2027-01-11', enviar=enviar)
        self.assertEqual(len(self.enviados), 3)
        est = C.Estado()
        self.assertTrue(est.control['parado'])
        self.assertEqual(len([r for r in est.registro if r['resultado'] == 'enviado']), 3,
                         'el registro guarda lo enviado antes de la parada')

    def test_dos_destinatarios_rechazados_seguidos_paran(self):
        self.autorizar()

        def enviar(d, p, s=''):
            self.enviados.append((d, p))
            return ('rechazado', '550') if len(self.enviados) in (4, 5) else ('enviado', '')
        self.dia('2027-01-11', enviar=enviar)
        self.assertEqual(len(self.enviados), 5)
        self.assertTrue(C.Estado().control['parado'])

    def test_reanudar(self):
        self.autorizar()
        est = C.Estado()
        est.control['parado'] = True
        est.guardar()
        self.dia('2027-01-11')
        self.assertEqual(self.enviados, [])
        C.orden_reanudar(leer=lambda e: {})
        self.dia('2027-01-11')
        self.assertEqual(len(self.enviados), 30)

    def test_falsa_alarma_reanuda_y_el_cupo_sigue_en_30(self):
        self.autorizar()
        self.dia('2027-01-11')
        self.dia('2027-01-11', leer=lambda e: {'zoho': 1})
        self.assertTrue(C.Estado().control['parado'])
        with self.assertRaises(SystemExit):
            C.orden_falsa_alarma(leer=lambda e: {'zoho': 1})
        self.assertTrue(C.Estado().control['parado'], 'con otro aviso de Zoho no se reanuda')
        C.orden_falsa_alarma(leer=lambda e: {'zoho': 0})
        self.enviados.clear()
        self.dia('2027-01-12')
        self.assertEqual(len(self.enviados), 30)


CONOCIDOS = {'info@asocia.example.org', 'otra@example.org'}


class Buzon(unittest.TestCase):
    def test_dsn_fallido_es_rebote(self):
        m = msg('''From: Mail Delivery Subsystem <mailer-daemon@zoho.eu>
Subject: Undelivered Mail Returned to Sender
Content-Type: multipart/report; report-type=delivery-status; boundary="b"
MIME-Version: 1.0

--b
Content-Type: text/plain

No se pudo entregar.
--b
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.zoho.eu

Final-Recipient: rfc822; info@asocia.example.org
Action: failed
Status: 5.1.1
--b--''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('rebote', ['info@asocia.example.org']))

    def test_dsn_retrasado_no_es_rebote(self):
        m = msg('''From: mailer-daemon@zoho.eu
Subject: Delivery Status Notification (Delay)
Content-Type: multipart/report; report-type=delivery-status; boundary="b"
MIME-Version: 1.0

--b
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.zoho.eu

Final-Recipient: rfc822; info@asocia.example.org
Action: delayed
--b--''')
        self.assertEqual(C.clasificar(m, CONOCIDOS)[0], 'otro')

    def test_rebote_sin_formato_menciona_la_direccion(self):
        m = msg('''From: postmaster@asocia.example.org
Subject: Mensaje no entregado

El buzón info@asocia.example.org no existe.''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('rebote', ['info@asocia.example.org']))

    def test_rebote_de_una_direccion_que_no_es_nuestra_no_cuenta(self):
        m = msg('''From: mailer-daemon@zoho.eu
Subject: Undelivered Mail

desconocido@example.com''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('otro', []))

    def test_fuera_de_oficina_no_es_baja(self):
        m = msg('''From: info@asocia.example.org
Subject: Respuesta automática: ¿Llevan vuestros socios identificación de emergencia?
Auto-Submitted: auto-replied

Estoy de vacaciones. Si quieres darte de baja escribe BAJA.''')
        self.assertEqual(C.clasificar(m, CONOCIDOS)[0], 'automatica')

    def test_fuera_de_oficina_solo_por_asunto(self):
        m = msg('''From: info@asocia.example.org
Subject: Fuera de la oficina

Vuelvo el lunes.''')
        self.assertEqual(C.clasificar(m, CONOCIDOS)[0], 'automatica')

    def test_aviso_de_zoho(self):
        for de, asunto in (('noreply@zohoaccounts.eu', 'Your account has been blocked'),
                           ('mailer-daemon@mail.zoho.eu', 'Outgoing mail rate exceeded')):
            m = msg(f'From: {de}\nSubject: {asunto}\n\ninfo@asocia.example.org')
            self.assertEqual(C.clasificar(m, CONOCIDOS), ('zoho', []))

    def test_avisos_de_seguridad_de_la_cuenta_no_paran(self):
        for asunto in ('Se ha agregado una nueva dirección de correo electrónico a su cuenta',
                       'Se ha generado una contraseña de aplicación', 'New app-specific password generated',
                       'MFA activada en su cuenta', 'Autenticación de dos factores activada'):
            m = msg(f'From: Zoho <noreply@zohoaccounts.eu>\nSubject: {asunto}\n\n'
                    'Si no ha sido usted, cambie la contraseña de su cuenta.')
            self.assertEqual(C.clasificar(m, CONOCIDOS), ('otro', []), asunto)

    def test_accesos_solo_se_ignoran_desde_github(self):
        asunto = 'Your account asociaciones@codylife.net was recently accessed via IMAP'
        gh, fuera = '172.202.76.65', '88.0.0.1'
        vivo = C.redes_github_en_vivo
        C.redes_github_en_vivo = lambda: []
        try:
            for a, cuerpo, espera in (
                    (asunto, f'IP address: {gh}\nLocation: Iowa, US\nTime: 15 Dec 2026 18:01:05', 'otro'),
                    (asunto, f'<b>IP</b>({gh}).', 'otro'),
                    (asunto, f'IP address: {fuera}', 'zoho'),
                    (asunto, f'{gh} y {fuera}', 'zoho'),
                    (asunto, f'{gh} y 2a0c:5a80:1:2::9', 'zoho'),
                    (asunto, 'Sin ninguna IP', 'zoho'),
                    (asunto, f'{gh}. Your account has been blocked.', 'zoho'),
                    ('Suspicious: account accessed via IMAP', gh, 'zoho'),
                    ('New sign-in to your Zoho account', gh, 'otro'),
                    ('Nuevo inicio de sesión en su cuenta', gh, 'otro'),
                    ('New sign-in to your Zoho account', fuera, 'zoho'),
                    ('Nuevo inicio de sesión en su cuenta', fuera, 'zoho'),
                    ('Nuevo inicio de sesión en su cuenta', 'sin IP', 'zoho'),
                    ('Intento de inicio de sesión sospechoso', gh, 'zoho')):
                m = msg(f'From: Zoho <noreply@zohoaccounts.eu>\nSubject: {a}\n\n{cuerpo}')
                self.assertEqual(C.clasificar(m, CONOCIDOS), (espera, []), (a, cuerpo))
            # Una red nueva de GitHub que aún no está en la lista guardada.
            C.redes_github_en_vivo = lambda: ['88.0.0.0/24']
            m = msg(f'From: noreply@zohoaccounts.eu\nSubject: {asunto}\n\n{fuera}')
            self.assertEqual(C.clasificar(m, CONOCIDOS), ('otro', []))
        finally:
            C.redes_github_en_vivo = vivo

    def test_lo_que_no_es_seguridad_clara_sigue_parando(self):
        alias = 'Se ha agregado una nueva dirección de correo electrónico a su cuenta'
        for de, asunto, cuerpo in (
                ('noreply@zoho.eu', 'Su correo saliente está bloqueado', 'x'),
                ('noreply@zohoaccounts.eu', 'Su correo saliente está bloqueado', 'x'),
                ('noreply@zohoaccounts.eu', 'Su cuenta ha sido suspendida', 'x'),
                ('noreply@zohoaccounts.eu', 'Inicio de sesión bloqueado', 'x'),
                ('noreply@zohoaccounts.eu', 'Intento de inicio de sesión sospechoso', 'x'),
                ('noreply@zohoaccounts.eu', 'Ha alcanzado el límite de envío', 'x'),
                ('noreply@zohoaccounts.eu', 'Un asunto que nadie ha visto', 'x'),
                ('noreply@zohoaccounts.eu', alias, 'Su correo saliente está bloqueado.'),
                ('noreply@zohoaccounts.eu', alias, 'Su cuenta ha sido bloqueada.'),
                ('noreply@zoho.eu', alias, 'x')):
            m = msg(f'From: {de}\nSubject: {asunto}\n\n{cuerpo}')
            self.assertEqual(C.clasificar(m, CONOCIDOS), ('zoho', []), (de, asunto, cuerpo))

    def test_baja(self):
        m = msg('''From: Asociación <INFO@asocia.example.org>
Subject: RE: ¿Llevan vuestros socios identificación de emergencia?

baja, gracias''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('baja', ['info@asocia.example.org']))

    def test_baja_por_el_asunto_del_mailto(self):
        m = msg('''From: info@asocia.example.org
Subject: BAJA

''')
        self.assertEqual(C.clasificar(m, CONOCIDOS)[0], 'baja')

    def test_la_baja_citada_de_nuestro_pie_no_cuenta_como_baja_pero_si_suprime(self):
        m = msg('''From: info@asocia.example.org
Subject: RE: ¿Llevan vuestros socios identificación de emergencia?

Nos interesa, ¿nos mandáis la imagen?

El lun, 14 dic 2026, Codylife escribió:
> Si preferís no recibir más correos de Codylife, responded con la palabra BAJA''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('respuesta', ['info@asocia.example.org']))

    def test_responde_otra_direccion_de_la_asociacion(self):
        m = msg('''From: presidenta@gmail.example
Subject: RE: identificación

No nos interesa.

De: Codylife
Para: otra@example.org''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('respuesta', ['otra@example.org']))

    def test_respuesta_es_posible_pedido_avisa_y_no_da_de_baja(self):
        m = msg('''From: info@asocia.example.org
To: Codylife <clubes@codylife.net>
Subject: RE: El regalo de Reyes

Queremos 40 pulseras, 20 rojas y 20 moradas.''')
        avisos = []
        antes = C.avisar
        C.avisar = lambda a, c: avisos.append((a, c)) or True
        try:
            with tempfile.TemporaryDirectory() as d:
                os.environ['CAMPANA_ESTADO'] = d
                os.environ['CAMPANA_CLAVE'] = 'clave-de-prueba-no-es-la-real'
                est = C.Estado()
                cuenta = {'zoho': 0, 'bloqueo': 0, 'rebote': 0, 'baja': 0, 'respuesta': 0, 'automatica': 0, 'otro': 0, 'nuevos_suprimidos': 0}
                C.tratar(est, m, CONOCIDOS, cuenta)
                self.assertEqual(est.supresion, [], 'una respuesta NO es una baja')
                self.assertEqual(len(avisos), 1)
                self.assertEqual(est.control['contestaron'], ['info@asocia.example.org'])
                self.assertIn('POSIBLE PEDIDO', avisos[0][0])
                self.assertIn('info@asocia.example.org', avisos[0][1])
                C.tratar(est, msg('From: info@asocia.example.org\nTo: clubes@codylife.net\nSubject: RE: x\n\nBAJA'), CONOCIDOS, cuenta)
                self.assertEqual([s['motivo'] for s in est.supresion], ['baja'])
                # Lo que va a asociaciones@ (mismo buzón) no es cosa de clubes: ni baja ni aviso.
                C.tratar(est, msg('From: otra@example.org\nTo: asociaciones@codylife.net\nSubject: RE: x\n\nBAJA'), CONOCIDOS, cuenta)
                C.tratar(est, msg('From: otra@example.org\nTo: asociaciones@codylife.net\nSubject: RE: x\n\nNos interesa'), CONOCIDOS, cuenta)
                self.assertEqual([s['email'] for s in est.supresion], ['info@asocia.example.org'])
                self.assertEqual(len(avisos), 1)
                # Un aviso de Zoho vale aunque vaya a asociaciones@: la cuenta es la misma.
                z = msg('From: noreply@zohoaccounts.eu\nTo: asociaciones@codylife.net\nSubject: Your account has been blocked\n\nx')
                C.tratar(est, z, CONOCIDOS, cuenta)
                self.assertEqual(cuenta['zoho'], 1)
        finally:
            C.avisar = antes

    def test_correo_que_no_tiene_que_ver(self):
        m = msg('''From: alguien@example.com
Subject: Factura

Adjunto factura.''')
        self.assertEqual(C.clasificar(m, CONOCIDOS), ('otro', []))


def devuelto(motivo, destino='info@asocia.example.org', de='mailer-daemon@mail.zoho.eu', accion='failed'):
    """Un devuelto como los reales: motivo arriba, informe, y copia de nuestro correo con sus cabeceras."""
    return msg(f'''From: {de}
To: clubes@codylife.net
Subject: Undelivered Mail Returned to Sender
MIME-Version: 1.0
Content-Type: multipart/report; report-type=delivery-status; boundary="b"

--b
Content-Type: text/plain; charset=utf-8

A message that you sent could not be delivered. This is a permanent error.
{destino}, ERROR CODE :{motivo}
--b
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.zohomail.eu

Final-Recipient: rfc822; {destino}
Action: {accion}
Diagnostic-Code: {motivo}
--b
Content-Type: message/rfc822

From: clubes@codylife.net
To: {destino}
Subject: x
Authentication-Results: spf=pass dkim=pass dmarc=pass policy blocked spam

BAJA
--b--''')


class Freno(Base):
    """Decisión de Juan, 16/12/2026."""

    LLENO = '552 5.2.2 Mailbox is full / Blocks limit exceeded / Inode limit exceeded'
    BUZON = [LLENO,
             '550 - 5.5.0 Requested action not taken: mailbox unavailable (S2017062302). [MI3PEPF00008495.eurprd03.prod.outlook.com]',
             '550 5.1.1 <x@y.example>: Recipient address rejected: User unknown (in reply to RCPT TO command)',
             '550-5.1.1 The email account that you tried to reach does not exist.',
             '452 4.2.2 The recipient mailbox is over quota',
             '550 No such user here (mx1.antispam.example)',
             # Los dos rebotes reales del 22/12 (campaña de asociaciones, mismo buzón): direcciones muertas
             'ERROR CODE :554 - 5.7.1 <x@y.example>: Relay access denied',
             '451 4.4.4 Mail received as unauthenticated, incoming to a recipient domain configured in a hosted tenant which has no mail-enabled subscriptions. ATTR5',
             'ERROR CODE :550 - 5.1.1 The email account that you tried to reach does not exist. Please try 5.1.1 double-checking']
    BLOQUEO = ['554 -  5.1.8 Sender Address Blocked',
               '550 5.7.1 Unfortunately, messages from [136.143.169.17] weren\'t sent. Part of their network is on our block list (S3140).',
               '550-5.7.26 This mail is unauthenticated',
               '550 5.7.1 Our system has detected that this message is likely unsolicited mail',
               '554 5.7.1 Service unavailable; Client host blocked using zen.spamhaus.org',
               '550 Message rejected as spam', '550 rejected due to poor reputation', '550 5.4.6 Unusual sending activity',
               '550 mailbox unavailable: blocked by policy',
               # Si además hay señal real de bloqueo, sigue siendo bloqueo
               '554 5.7.1 Relay access denied; client host blocked using zen.spamhaus.org',
               '550 5.1.1 User unknown; message rejected as spam',
               '554 5.7.1 Message refused']
    DUDOSO = ['550 5.0.0 Error', '554 Transaction failed', '550 5.4.1 Recipient address rejected: Access denied']

    def test_que_es_cada_devuelto(self):
        for tipo, casos in (('buzon', self.BUZON), ('bloqueo', self.BLOQUEO), ('dudoso', self.DUDOSO)):
            for caso in casos:
                for de in ('mailer-daemon@mail.zoho.eu', 'MAILER-DAEMON@mx.example.com'):
                    with self.subTest(tipo=tipo, caso=caso, de=de):
                        self.assertEqual(C.tipo_devuelto(devuelto(caso, de=de)), tipo)

    def _tratar(self, *mensajes):
        est = C.Estado()
        cuenta = dict.fromkeys(('zoho', 'bloqueo', 'rebote', 'baja', 'respuesta', 'automatica', 'otro', 'nuevos_suprimidos'), 0)
        for m in mensajes:
            C.tratar(est, m, CONOCIDOS, cuenta)
        return est, cuenta

    def test_lleno_o_inexistente_suprime_y_no_es_aviso_de_zoho(self):
        for caso in self.BUZON:
            with self.subTest(caso=caso):
                est, c = self._tratar(devuelto(caso))
                self.assertEqual([(s['email'], s['motivo']) for s in est.supresion], [('info@asocia.example.org', 'rebote')])
                self.assertEqual((c['zoho'], c['bloqueo']), (0, 0))

    def test_todo_bloqueo_devuelto_se_cuenta_para_parar(self):
        for caso in self.BLOQUEO:
            for de in ('mailer-daemon@mail.zoho.eu', 'MAILER-DAEMON@mx.example.com'):
                with self.subTest(caso=caso, de=de):
                    _, c = self._tratar(devuelto(caso, de=de))
                    self.assertGreaterEqual(c['zoho'] + c['bloqueo'], 1)

    def test_bloqueo_de_la_otra_campana_no_para(self):
        """22/12: el buzón es compartido; el «554 5.7.1» de una asociación paró los clubes y al revés."""
        for caso in self.BLOQUEO:
            with self.subTest(caso=caso):
                est, c = self._tratar(devuelto(caso, destino='ajena@otra-campana.example.net'))
                self.assertEqual(c['bloqueo'], 0)
                self.assertEqual(est.supresion, [])

    def test_bloqueo_propio_sigue_parando(self):
        _, c = self._tratar(devuelto('550 Message rejected as spam'))
        self.assertEqual(c['bloqueo'], 1)

    def test_bloqueo_sin_destinatario_conocido_para_por_si_acaso(self):
        m = msg('''From: MAILER-DAEMON@mx.example.com
Subject: Undelivered Mail Returned to Sender

550 Message rejected as spam''')
        self.assertEqual(C.destinatarios_devuelto(m), set())
        _, c = self._tratar(m)
        self.assertEqual(c['bloqueo'], 1)

    def test_devuelto_de_un_reenvio_ajeno_no_suprime_ni_para(self):
        est, c = self._tratar(devuelto(self.BUZON[2], destino='interno@club.example.com', de='MAILER-DAEMON@mo555.mail-out.ovh.net'))
        self.assertEqual(est.supresion, [])
        self.assertEqual((c['zoho'], c['bloqueo'], c['rebote']), (0, 0, 0))

    def test_un_solo_bloqueo_para_y_no_sube_el_cupo(self):
        self.autorizar()
        self.dia('2027-01-11', leer=lambda e: {'bloqueo': 1 if self.enviados else 0})
        self.assertEqual(len(self.enviados), 5)
        est = C.Estado()
        self.assertTrue(est.control['parado'])
        self.assertIn('2027-01-11', est.control['incidencias'])

    def test_no_se_reanuda_con_algo_sin_revisar(self):
        est = C.Estado()
        est.control['parado'] = True
        est.guardar()
        for clave in ('bloqueo', 'zoho'):
            with self.assertRaises(SystemExit):
                C.orden_reanudar(leer=lambda e: {clave: 1})
            self.assertTrue(C.Estado().control['parado'])

    def test_los_bordes_del_umbral(self):
        self.assertFalse(C.supera_umbral(2, 30), 'el caso del 16/12')
        self.assertFalse(C.supera_umbral(3, 5), 'menos de 4 nunca para')
        self.assertFalse(C.supera_umbral(4, 40), '10 % justo no lo supera')
        self.assertTrue(C.supera_umbral(4, 39))
        self.assertFalse(C.supera_umbral(6, 60))
        self.assertTrue(C.supera_umbral(7, 60))
        self.assertFalse(C.supera_umbral(1, 5, 1), 'un dudoso suelto: como antes')
        self.assertTrue(C.supera_umbral(2, 30, 2), 'dos dudosos de 30: como antes')

    def test_dos_dudosos_paran(self):
        self.autorizar()

        def leer(est):
            for d, _ in self.enviados[:2]:
                est.suprimir(d, 'rebote-dudoso')
            return {}
        self.dia('2027-01-11', leer=leer)
        self.assertEqual(len(self.enviados), 5)
        self.assertTrue(C.Estado().control['parado'])


ZOHO_23_12 = """Delivery failed as the recipient server rejected the email. The recipient server rejected the email. The reason for
rejection can include email policies or restrictions, anti-spam policies, and invalid email address or domain. Learn more
about the reasons for email delivery failure. """


class FraseDeRelleno(unittest.TestCase):
    """23/12: la frase genérica de Zoho paró la campaña por un buzón que no existe."""
    def tipo(self, motivo):
        return C.tipo_devuelto(devuelto(ZOHO_23_12 + motivo))

    def test_manda_lo_que_dice_el_servidor(self):
        self.assertEqual(self.tipo('550 5.5.0 Requested action not taken: mailbox unavailable (S2017062302).'), 'buzon')
        self.assertEqual(self.tipo('550 5.1.1 User unknown in virtual mailbox table'), 'buzon')
        self.assertEqual(self.tipo('554 5.2.2 mailbox full'), 'lleno' if hasattr(C, 'RE_D_LLENO') else 'buzon')
        self.assertEqual(self.tipo('421 4.4.1 Host not reachable'), 'dudoso')

    def test_un_bloqueo_de_verdad_sigue_parando(self):
        for motivo in ('550 5.7.1 Message rejected as spam', '550 5.7.1 Unfortunately, messages from [1.2.3.4] were not sent. block list (S3140)',
                       '554 5.7.1 Service unavailable; Client host blocked using Spamhaus', '421 4.7.0 our system has detected an unusual rate of unsolicited mail',
                       '550 5.7.26 unauthenticated sender, DMARC policy', '550 anti-spam policy violation'):
            self.assertEqual(self.tipo(motivo), 'bloqueo', motivo)


class ImapFalso:
    """Un buzón con carpetas; guarda qué se ha leído."""
    def __init__(self, carpetas):
        self.c, self.leidos = carpetas, []

    def __call__(self, *a, **k):
        return self

    def login(self, *a):
        pass

    logout = login

    def select(self, nombre, readonly=False):
        assert readonly, 'el buzón solo se abre en lectura'
        self.n = nombre.strip('"')
        return ('OK' if self.n in self.c else 'NO'), [b'']

    def response(self, _):
        return 'UIDVALIDITY', [b'1']

    def uid(self, orden, *a):
        if orden == 'search':
            self.criterio = a[1]
            return 'OK', [' '.join(map(str, self.c[self.n])).encode()]
        self.leidos.append((self.n, int(a[0])))
        return 'OK', [(b'', self.c[self.n][int(a[0])].as_bytes())]


class Carpetas(Base):
    def leer(self, carpetas):
        est = C.Estado()
        est.registro = [{'fecha_hora': '', 'dia': '2027-01-11', 'email': 'info@asocia.example.org', 'plantilla': '',
                         'resultado': 'enviado', 'detalle': ''}]
        falso = ImapFalso(carpetas)
        antes, pw = C.imaplib.IMAP4_SSL, C.contrasena_zoho
        C.imaplib.IMAP4_SSL, C.contrasena_zoho = falso, lambda: 'x'
        try:
            primera = C.leer_buzon(est)
            n = len(falso.leidos)
            C.leer_buzon(est)
            self.assertEqual(len(falso.leidos), n, 'nada se trata dos veces')
        finally:
            C.imaplib.IMAP4_SSL, C.contrasena_zoho = antes, pw
        return est, primera

    def test_ve_un_bloqueo_en_cualquiera_de_las_tres(self):
        for carpeta in ('INBOX', 'Notification', 'Correo no deseado', 'Rebotes'):
            with self.subTest(carpeta=carpeta):
                c = {'INBOX': {}, 'Notification': {}, 'Correo no deseado': {}, 'Rebotes': {}}
                c[carpeta] = {7: devuelto('550 5.7.1 blocked', de='MAILER-DAEMON@mx.example.com')}
                _, cuenta = self.leer(c)
                self.assertEqual(cuenta['bloqueo'], 1)

    def test_cada_carpeta_lleva_su_marca(self):
        est, _ = self.leer({'INBOX': {9: devuelto(Freno.LLENO)}, 'Notification': {2: devuelto(Freno.LLENO)}, 'Correo no deseado': {}, 'Rebotes': {}})
        self.assertEqual(est.control['ultimo_uid'], 9)
        self.assertEqual(est.control['carpetas']['Notification']['ultimo_uid'], 2)

    def test_si_falta_una_carpeta_da_error(self):
        with self.assertRaises(C.CarpetaIlegible):
            self.leer({'INBOX': {}, 'Notification': {}})


class Mensaje(unittest.TestCase):
    def test_cabeceras_y_partes(self):
        for p in ('ciclista', 'corredor'):
            m = C.componer('info@club.example.org', p, 'Hola, equipo de Club Ejemplo:')
            self.assertEqual(m.get_all('To'), ['info@club.example.org'])
            self.assertIsNone(m.get('Cc'))
            self.assertIsNone(m.get('Bcc'))
            self.assertEqual(m['From'], 'Codylife <clubes@codylife.net>')
            self.assertEqual(C.CUENTA, 'asociaciones@codylife.net', 'se entra con la cuenta; clubes@ es alias')
            self.assertEqual(m['Subject'], 'Codylife cumple 15 años: precio especial para los socios de vuestro club, desde 5,45\u00a0€')
            self.assertEqual(str(email.message_from_bytes(m.as_bytes(), policy=email.policy.default)['Subject']), m['Subject'])
            self.assertEqual(m['List-Unsubscribe'], '<mailto:clubes@codylife.net?subject=BAJA>')
            tipos = [x.get_content_type() for x in m.walk()]
            self.assertEqual(tipos, ['multipart/alternative', 'text/plain', 'multipart/related', 'text/html',
                                     'image/jpeg', 'image/jpeg', 'image/jpeg'])
            html = m.get_body(('html',)).get_content()
            texto = m.get_body(('plain',)).get_content()
            self.assertIn('Hola, equipo de <strong>Club Ejemplo</strong>:', html)
            self.assertTrue(texto.startswith('Hola, equipo de Club Ejemplo:'))
            for parte in (html, texto):
                self.assertIn('BAJA', parte)
                self.assertIn('Pedido mínimo 10', parte)
                self.assertIn('Se aplica el precio del tramo alcanzado', parte)
                self.assertIn('Promoción válida hasta el 28 de febrero de 2027', re.sub(r'<[^>]+>', '', parte))
                self.assertIn('En 2027 Codylife cumple 15 años protegiendo a personas con un simple QR, y queremos celebrarlo con los clubes deportivos.', parte)
                self.assertIn('Celebramos 15 años con un precio especial para vuestro club: desde 5,45\u00a0€ y envío gratis',
                              re.sub(r'<[^>]+>', '', parte))
                self.assertNotRegex(parte + m['Subject'], r'(?i)reyes|navidad|navide|regal|diciembre|🎁|🎄')
                self.assertIn('8,95\u00a0€', parte)
                self.assertNotRegex(parte, r'\d[ \n]+€', 'ningún precio se puede partir')
                self.assertIn('662 695 679', parte)
                self.assertNotIn('[NOMBRE', parte)
            self.assertIn('href="mailto:clubes@codylife.net?subject=Pedido', html, 'el botón contesta a clubes@')
            # Decisión de Juan (13/12): ni enlace ni texto del dominio de las fichas, que es el que
            # llevan los correos de SOS y de aviso de escaneo. Solo puede aparecer codylife.net.
            dominios = set(re.findall(r'codylife\.[a-z]+', m.as_string().lower()))
            self.assertEqual(dominios, {'codylife.net'})
            self.assertNotRegex(html, r'src="https?:', 'ninguna imagen por enlace externo')
            cids = {x['Content-ID'].strip('<>') for x in m.walk() if x.get_content_maintype() == 'image'}
            self.assertEqual(cids, set(re.findall(r'src="cid:([^"]+)"', html)), 'cada cid tiene su imagen')

    def test_cada_version_lleva_su_cabecera(self):
        def cabecera(p):
            m = C.componer('a@example.org', p)
            return next(x.get_content() for x in m.walk() if x.get('Content-ID') == '<cabecera>')
        self.assertNotEqual(cabecera('ciclista'), cabecera('corredor'))

    def test_sin_nombre_saluda_hola_a_secas(self):
        m = C.componer('a@example.org', 'corredor', '')
        texto = m.get_body(('plain',)).get_content()
        self.assertTrue(texto.startswith('Hola:\n'))
        self.assertNotIn('equipo de', texto)

    def test_el_nombre_no_rompe_el_html(self):
        html = C.componer('a@example.org', 'corredor', 'Hola, equipo de C.D. <Tri> & Co:').get_body(('html',)).get_content()
        self.assertIn('C.D. &lt;Tri&gt; &amp; Co', html)

    def test_correo_ligero(self):
        for p in ('ciclista', 'corredor'):
            self.assertLess(len(C.componer('a@example.org', p).as_bytes()), 400_000)


class MailTester(unittest.TestCase):
    def test_solo_acepta_direcciones_de_mail_tester(self):
        enviados = []
        antes = C.enviar_uno
        C.enviar_uno = lambda d, p, s='': enviados.append(d) or ('enviado', '')
        try:
            for mala in ('info@club.example.org', 'test-abc@srv1.mail-tester.com.example.org',
                         'x@mail-tester.com', 'test@srv1.mail-tester.com, otro@example.org'):
                with self.assertRaises(SystemExit):
                    C.orden_mailtester(mala, 'corredor')
            self.assertEqual(enviados, [])
            C.orden_mailtester('test-abc12@srv1.mail-tester.com', 'ciclista')
            self.assertEqual(enviados, ['test-abc12@srv1.mail-tester.com'])
        finally:
            C.enviar_uno = antes


class Cifrado(Base):
    def test_en_disco_no_hay_direcciones(self):
        for f in os.listdir(self.tmp.name):
            with open(os.path.join(self.tmp.name, f), 'rb') as fh:
                self.assertNotIn(b'example.org', fh.read())


class Textos(unittest.TestCase):
    def test_siempre_identificador_nunca_pulsera(self):
        """Regla de Juan para todo texto a clientes (23/12). También los nombres de las fotos: algunos programas los enseñan."""
        for plantilla in ('ciclista', 'corredor'):
            m = C.componer('info@club.example.org', plantilla)
            textos = [m['Subject']] + [p.get_content() for p in m.walk() if p.get_content_maintype() == 'text'] + [f'{p.get_filename()} {p["Content-ID"]}' for p in m.walk()]
            self.assertGreaterEqual(len(textos), 3)
            for t in textos:
                self.assertNotRegex(t.lower(), r'pulser|brazalet')
                self.assertNotIn('es perfecta', t)          # en femenino hablaba de «la pulsera»

    def test_los_otros_idiomas_estan_preparados_y_no_se_envian(self):
        import glob
        fs = glob.glob(os.path.join(C.AQUI, 'idiomas', '*.txt'))
        self.assertEqual(len(fs), 2)
        for f in fs:
            t = open(f, encoding='utf-8').read()
            self.assertNotRegex(t.lower(), r'pulser|polser|pulseir|bracelet')
            self.assertIn('«BAJA»', t)
        self.assertNotIn('idiomas', open(os.path.join(C.AQUI, 'campana.py'), encoding='utf-8').read())


if __name__ == '__main__':
    unittest.main(verbosity=1)
