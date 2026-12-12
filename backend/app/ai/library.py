"""Guías locales de IOL y del servidor MCP de Wiel, sin acceso a la cuenta."""

import re
from unicodedata import combining, normalize

_HELP = "https://iol.invertironline.com/User/Articulo?articleId="
_GUIDE = "https://agustindiazcano.github.io/dragonfly-iol/mcp/"
_REMOTE = "https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp"
_LOCAL = "http://127.0.0.1:8000/mcp"

# El orden prioriza trámites específicos sobre términos compartidos como «saldo».
_ARTICLES = (
    (
        r"(?:vincul|asoci|agend|registr|alta)\w* .*?(?:cuenta bancaria|cbu|cvu|alias|billetera)|mis cuentas bancarias",
        (
            "En IOL entrá en Mi Cuenta → Ingresar/Retirar Dinero → Mis Cuentas Bancarias. "
            "Ingresá el CBU, CVU o alias de una cuenta propia, elegí la moneda y "
            "confirmá el alta en IOL con el código recibido por correo."
        ),
        "7810359457179",
    ),
    (
        r"no puedo (?:operar|extraer|retirar)|saldo\w* (?:pendiente\w*|bloqueado\w*)",
        (
            "En Mi Cuenta → Estado de Cuenta revisá los importes pendientes y sus plazos "
            "de acreditación. Si el problema continúa, usá Realizar Consulta en IOL."
        ),
        "4417742448795&search=True",
    ),
    (
        r"retir\w*|extraer|extraccion\w*|sacar (?:dinero|plata|fondos)|transferir (?:desde iol|a mi banco)",
        (
            "Para retirar fondos de IOL Argentina, abrí Mi Cuenta → Ingresar/Retirar Dinero "
            "→ Retirar Dinero. En la app usá Mi dinero → Retirar dinero. Revisá el monto, "
            "la moneda y la cuenta bancaria local de la que seas titular o cotitular."
        ),
        "4405692884507",
    ),
    (
        r"deposit\w*|fonde\w*|(?:ingresar|cargar|agregar) (?:dinero|plata|fondos|saldo)|transferir (?:\w+ )*a iol",
        (
            "Para ingresar dinero a IOL Argentina, verificá los datos vigentes de destino "
            "para pesos o dólares en la guía oficial. Transferí desde una cuenta bancaria "
            "o virtual de la que seas titular o cotitular y conservá el comprobante."
        ),
        "37300198617243&search=True",
    ),
    (
        r"saldos?|estado de cuenta|(?:dinero|plata|fondos|efectivo) disponible\w*|(?:ver|consultar|veo|consulto) cuanto (?:dinero |dinero disponible )?tengo",
        (
            "En IOL web abrí Mi Cuenta → Estado de Cuenta. Elegí Argentina o EE. UU. y "
            "revisá el detalle de fondos disponibles y pendientes. El total valorizado "
            "incluye inversiones. En la app consultá Inicio o la tarjeta de Estados Unidos."
        ),
        "4417652784667",
    ),
    (
        r"vend(?:o|er)|ventas?",
        (
            "En IOL abrí Operar → Vender y elegí el título de tu cartera. Revisá el plazo, "
            "la cantidad, el tipo de precio y la vigencia. Wiel solo simula operaciones."
        ),
        "4417742313883",
    ),
    (
        r"compr(?:o|ar|as?)|operar|opero|invertir en iol",
        (
            "Para una compra en IOL entrá en Operar → Comprar. Elegí el símbolo y revisá "
            "plazo, cantidad, precio y vigencia. Wiel solo simula operaciones."
        ),
        "4417744781595&search=True",
    ),
)


def _mcp_help(words: set[str]) -> str:
    if words & {"iol", "invertironline"} and not words & {"wiel", "nuestro"}:
        return (
            "Para vincular tu cuenta, agregá el MCP oficial de IOL en tu cliente y "
            "elegí solo lectura al autorizar desde IOL. Es distinto del MCP de análisis de Wiel.\n"
            "https://mcp.invertironline.com\n"
            f"{_HELP}55920356726555&search=True"
        )
    if words & {"control", "controlar", "bot", "stdio", "privado", "terminal"}:
        return (
            "Para controlar la simulación local iniciá el backend de Wiel en 127.0.0.1:8000. "
            "En tu cliente MCP configurá transporte stdio con directorio backend y comando "
            "python -m app.mcp_server.local_terminal. Revisá y autorizá los pedidos en tu equipo. "
            "La cuenta IOL es de solo lectura. Para análisis público consultá la guía.\n" + _GUIDE
        )
    url = _LOCAL if "local" in words else _REMOTE
    if "chatgpt" in words:
        step = "En ChatGPT abrí Configuración → Apps y conectores. Creá un conector MCP para Wiel con esta URL y guardá."
        url = _REMOTE
    elif {"claude", "desktop"} <= words:
        step = "En Claude Desktop abrí Settings → Connectors → Add custom connector. Nombralo Wiel y guardá esta URL."
        url = _REMOTE
    elif "antigravity" in words:
        step = "En Antigravity abrí MCP Servers y agregá el JSON de la pestaña Antigravity de la guía. Usá esta URL."
    elif words & {"claude", "gemini"}:
        client = "gemini" if "gemini" in words else "claude"
        label = "Gemini CLI" if client == "gemini" else "Claude Code"
        return (
            f"En la terminal ejecutá este comando de {label}.\n"
            f"{client} mcp add --transport http wiel {url}\n"
            f"Probá con «Mostrame el Top 10 por volumen del Merval».\n{_GUIDE}"
        )
    else:
        step = "Abrí la guía de Wiel, elegí tu cliente y copiá el comando o la URL de Streamable HTTP."
    return (
        f"{step}\nProbá con «Mostrame el Top 10 por volumen del Merval». "
        f"El MCP de Wiel permite análisis y simulaciones sin órdenes reales.\n{url}\n{_GUIDE}"
    )


def search_help(query: str) -> str | None:
    """Deja los pedidos de datos personales y acciones para el chat."""
    plain = "".join(c for c in normalize("NFD", query.casefold()) if not combining(c))
    text = " ".join(re.findall(r"[a-z0-9]+", plain))
    words = set(text.split())
    if re.search(
        r"\b(?:decime|mostrame|dime|dame|consulta|cual es|cuanto es) (?:mi |el |mis |los )?saldos?\b",
        text,
    ):
        return None
    how = words & {
        "como",
        "donde",
        "guia",
        "pasos",
        "tutorial",
        "ayuda",
        "instrucciones",
        "manual",
        "explicame",
    }
    if how and words & {"simulador", "simular", "bot", "notificaciones", "alertas"} and "mcp" not in words:
        return (
            "Elegí un activo y escribí una acción por vez en el chat. Probá «comprar», «cerrar posición», "
            "«poner stop loss al 2%», «sacar stop loss», «cambiar estrategia a MACD» o «activar notificaciones». "
            "Revisá la propuesta y confirmá o cancelá. Los stops se ejecutan automáticamente solo con el simulador automático activo. "
            "En el monitor local podés pedir «apagar bot», «vender todo» o «desactivar alertas de Telegram». "
            "Vender todo afecta solo al monitor simulado. No opera en IOL."
        )
    if "mcp" in words and (
        how
        or words
        & {"url", "endpoint", "link", "conectar", "configurar", "instalar", "usar"}
        or "que es" in text
    ):
        return _mcp_help(words)
    if not how and "no puedo" not in text and "por que mi saldo" not in text:
        return None
    if re.search(
        r"\bcomo (?:esta|estan|va|van|viene|quedo|se compone|evoluciono)\b", text
    ):
        return None
    if words & {"saldo", "saldos"} and not words & {
        "ver",
        "veo",
        "consultar",
        "consulto",
        "revisar",
        "reviso",
        "encuentro",
        "encontrar",
        "donde",
        "tutorial",
        "guia",
        "ayuda",
        "pasos",
        "pendiente",
        "bloqueado",
        "retirar",
        "extraer",
        "operar",
        "depositar",
        "cargar",
        "agregar",
        "accedo",
        "saber",
        "chequear",
        "consultarlo",
    }:
        return None
    for pattern, steps, article in _ARTICLES:
        if re.search(rf"\b(?:{pattern})\b", text):
            return f"{steps}\n{_HELP}{article}"
    return None
