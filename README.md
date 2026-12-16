# Campaña Codylife Sport a clubes deportivos (Navidad 2026)

Copia del motor de `Codylife/campana-navidad-2026` (asociaciones), con su propio estado cifrado.

- **Remitente:** `Codylife <clubes@codylife.net>`, **alias** del buzón asociaciones@ (Zoho Europa).
  Se entra con la cuenta de asociaciones y una contraseña de aplicación propia («GitHub campaña clubes»).
- **Riesgo sobre las fichas:** ninguno directo: otro dominio, Zoho, otro repositorio. El correo **no
  menciona el dominio de las fichas** (decisión de Juan, 13/12: protege los correos de SOS y de aviso).
- **Calendario (Juan, 13/12/2026):** mar 15 → 30 · mié 16 → 60 · jue 17 → 100 · vie 18 → el resto
  (como mucho 165) · **lun 21 → como mucho 30, de 9:00 a 11:00** (primero los originales que queden,
  luego los nuevos). Nada después del 21: el plazo de pedido es el martes 22. 15 por hora como máximo.
  Un día solo sube de escalón si el anterior no tuvo rechazo ni aviso de Zoho.
- **Asociaciones** (misma cuenta de Zoho): en pausa del 15 al 18; el 21 empieza a las 11:00.
- **Versiones:** `ciclista` (ciclismo y triatlón) y `corredor` (el resto). Imágenes incrustadas (cid).
- **Freno (16/12):** un devuelto por spam, bloqueo o reputación, o un aviso de Zoho, para al primero;
  los buzones inexistentes o llenos, si pasan del 10 % del día y son 4 o más; los devueltos que no se
  entienden, al 5 %. Lee la bandeja de entrada, «Notification» y «Correo no deseado».
- **Buzón compartido:** este motor solo atiende lo dirigido a clubes@. Rebote o «BAJA» → no vuelve a
  recibir nada. Cualquier otra respuesta = **posible pedido**: aviso inmediato a `CAMPANA_AVISOS_A`.
  Un aviso de Zoho para las dos campañas (la cuenta es la misma).
- **Lista:** 215 clubes cifrados en `estado/contactos.enc`. Tandas nuevas: `python3 campana.py importar <csv>`.

## Secretos

| Nombre | Valor |
|---|---|
| `ZOHO_APP_PASSWORD` | La contraseña de aplicación «GitHub campaña clubes» (cuenta asociaciones@) |
| `CAMPANA_AVISOS_A` | Dirección donde quieres los avisos y los posibles pedidos |
| `CAMPANA_CLAVE` | La misma clave de cifrado que asociaciones |

## Puesta en marcha

1. Secretos puestos → mail-tester → Actions → «Campaña clubes 2026» → **prueba-avisos** (las dos versiones).
2. Juan las mira en el iPhone y aprueba.
3. Solo entonces `estado/autorizado` pasa a decir `si`. Hasta ese momento no sale nada a ningún club.

Parar a mano: Actions → el workflow → «…» → Disable workflow.
