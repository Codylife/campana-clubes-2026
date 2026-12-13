# Campaña Codylife Sport a clubes deportivos (Navidad 2026)

Copia del motor de `Codylife/campana-navidad-2026` (asociaciones), con su propio buzón
**Codylife <clubes@codylife.net>** (Zoho Europa), su propio estado cifrado y sus propios secretos.

- **Riesgo sobre las fichas:** ninguno directo: otro dominio (`codylife.net`), Zoho, otro repositorio.
- **Calendario (Juan, 13/12/2026):** mar 15 → 30 · mié 16 → 60 · jue 17 → 100 · vie 18 → el resto
  (como mucho 165). De 9:00 a 20:00 de España, 15 por hora como máximo. Un día solo sube de escalón
  si el anterior no tuvo rechazo ni aviso de Zoho. **Nada después del 18/12** (el plazo de pedido es el 21).
- Durante esos días la campaña de asociaciones está **en pausa** (decisión de Juan): el dominio
  nunca pasa de 15 por hora.
- **Versiones:** `ciclista` (ciclismo y triatlón) y `corredor` (el resto). Imágenes incrustadas (cid).
- **Saludo:** «Hola, equipo de <club>:»; «Hola:» a secas si el nombre no es fiable.
- **Buzón:** rebote o «BAJA» → no vuelve a recibir nada. **Cualquier otra respuesta = posible pedido**:
  aviso inmediato a `CAMPANA_AVISOS_A`, sin dar de baja a nadie.
- **Lista:** 215 clubes (sin motor ni hípica; buzones gratuitos solo si llevan el nombre o las
  siglas del club). Vive cifrada en `estado/contactos.enc`. Las tandas nuevas se añaden con
  `python3 campana.py importar <csv>` en local; no repite a nadie ya en cola ni suprimido.

## Secretos (en el navegador, nunca por el chat)

| Nombre | Valor |
|---|---|
| `ZOHO_APP_PASSWORD` | Contraseña de aplicación de clubes@codylife.net |
| `CAMPANA_AVISOS_A` | Dirección donde quieres los avisos y los posibles pedidos |
| `CAMPANA_CLAVE` | La misma clave de cifrado que asociaciones |

## Puesta en marcha

1. Secretos puestos → Actions → «Campaña clubes 2026» → **prueba-avisos**: llegan las dos versiones.
2. Juan las mira en el iPhone y aprueba.
3. Solo entonces `estado/autorizado` pasa a decir `si`. Hasta ese momento no sale nada a ningún club.

Parar a mano: Actions → el workflow → «…» → Disable workflow.
