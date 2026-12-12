# Última cartera local en Windows

Wiel puede guardar una copia cifrada de la última consulta correcta de cada país. El guardado está desactivado por defecto. La opción se aplica al proceso local de FastAPI. Cada consulta a `GET /portfolio` sigue pidiendo datos a IOL. Si IOL falla, el endpoint devuelve el error aunque exista una copia anterior. La copia no se sirve por HTTP, MCP ni chat.

## Activar

En PowerShell, desde `backend/`, con el entorno de Python activo, ejecutá estos comandos para iniciar el backend local.

```powershell
$env:WIEL_SAVE_PORTFOLIO = "true"
python -m uvicorn app.local:app --host 127.0.0.1 --port 8000
```

Al consultar una cartera autorizada, el servidor reemplaza el archivo correspondiente en `%LOCALAPPDATA%\Wiel\cartera\`. La marca `saved_at` es la hora de guardado en UTC. La copia contiene el país, la moneda, el tipo de cambio, la valuación, los saldos y las posiciones. Excluye las credenciales y el modo de acceso. No guarda historial.

El cifrado usa DPAPI del usuario actual de Windows. Cada perfil de Windows debe pertenecer a una sola persona. Quien ejecute programas con ese mismo perfil puede leer las copias. El identificador de archivo distingue países, no cuentas de IOL. Antes de cambiar de cuenta de IOL en un mismo perfil, borrá ambas copias. En equipos compartidos usá perfiles separados.

En Cloud Run, en otros sistemas operativos o si falta el perfil local de Windows, Wiel omite el guardado. Si falla el cifrado o la escritura, la respuesta de IOL sigue disponible y puede quedar una copia anterior. Verificá la fecha.

## Consultar desde el mismo perfil

Desde `backend/`, elegí el país. El comando muestra la copia guardada en la consola sin consultar IOL. Evitá ejecutarlo mientras compartís pantalla o si la terminal registra su salida.

```powershell
python -m app.portfolio_local argentina
python -m app.portfolio_local estados_Unidos
```

## Desactivar y borrar

Detené el backend y quitá la variable en la consola donde lo iniciás. Si la definiste también en otro lugar, retirala de esa configuración. Desactivar el guardado conserva los archivos previos. Para borrarlos ejecutá las dos últimas líneas.

```powershell
Remove-Item Env:WIEL_SAVE_PORTFOLIO -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "$env:LOCALAPPDATA\Wiel\cartera\argentina.dpapi"
Remove-Item -LiteralPath "$env:LOCALAPPDATA\Wiel\cartera\estados_Unidos.dpapi"
```
