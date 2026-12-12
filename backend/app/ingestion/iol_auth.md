# Autenticación de IOL API v2

La API v2 de la planificación usa un formulario OAuth2 en `POST /token`. Los recursos autenticados de esa API viven bajo `/api/v2/`. La plataforma nueva ofrece su propio endpoint JSON `POST /auth/token` en otro dominio. [Colección oficial de la API v2](https://developers.invertironline.com/) · [Autenticación de la plataforma nueva](https://developers.iolinversiones.com/docs/auth).

Instalá las dependencias del conector desde la raíz del repositorio.

~~~sh
python -m pip install -r backend/requirements-iol.txt
~~~

Creá una instancia de `IOLAuth` por cuenta y bucle de eventos. El código que la configura debe obtener las credenciales desde Secret Manager o variables de entorno inyectadas. El siguiente ejemplo carga una cuenta de sandbox.

```python
import os

from app.ingestion.iol_auth import IOLAuth

auth = IOLAuth(os.environ["IOL_USERNAME"], os.environ["IOL_PASSWORD"])
```

Pedí `await auth.authorization_headers()` antes de cada solicitud a `auth.base_url`. El encabezado contiene el token en claro para enviarlo a IOL. Evitá registrarlo y enviar solicitudes autenticadas a otros orígenes. La selección explícita `sandbox=False` apunta al origen de producción de la API v2.

La primera llamada inicia sesión. Después, la instancia mantiene el par de tokens en memoria y serializa las renovaciones concurrentes. Renueva antes de que se cumpla `expires_in` y reemplaza el par cuando IOL devuelve uno nuevo. Si IOL responde HTTP 401 o `invalid_grant` en HTTP 400 al renovar, vuelve a iniciar sesión una vez en esa llamada. Los demás errores de autenticación devuelven `IOLAuthError` sin el cuerpo de la respuesta.
