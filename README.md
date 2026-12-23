# Campaña Codylife Sport a clubes deportivos (15 años de Codylife)

Copia del motor de `Codylife/campana-navidad-2026` (asociaciones), con su propio estado cifrado.

- **Remitente:** `Codylife <clubes@codylife.net>`, **alias** del buzón asociaciones@ (Zoho Europa).
  Se entra con la cuenta de asociaciones y una contraseña de aplicación propia («GitHub campaña clubes»).
- **Riesgo sobre las fichas:** ninguno directo: otro dominio, Zoho, otro repositorio. El correo **no
  menciona el dominio de las fichas** (decisión de Juan, 13/12: protege los correos de SOS y de aviso).
- **Promoción de los 15 años (Juan, 16/12/2026):** sustituye a la de Reyes. Válida hasta el 28/02/2027.
- **Calendario:** lun 11/01/2027 desde las 9:00, como mucho 30 al día (Juan, 23/12) y 15 por hora, a los clubes que no
  han recibido nada. **Desde el lun 18/01**, la versión nueva a los 64 que recibieron la de Reyes el 15 y
  el 16/12, salvo quien haya rebotado, pedido BAJA o contestado. Nada después del 29/01 (días de margen).
  A ese ritmo, los nuevos acaban el lun 18 y la segunda ronda, hacia el mié 20.
- **Sin autorización** no sale nada a los clubes, pero se sigue leyendo el buzón y avisando de los pedidos.
- **Asociaciones** (misma cuenta de Zoho): termina el 7/01, así que no coinciden.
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
