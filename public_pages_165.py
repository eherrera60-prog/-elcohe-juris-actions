
from html import escape
from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, PlainTextResponse

router = APIRouter(include_in_schema=False)
BASE = Path(__file__).resolve().parent

def render_page(filename):
    content = (BASE / filename).read_text(encoding="utf-8")
    body = []
    for line in content.splitlines():
        if line.startswith("# "):
            body.append("<h1>" + escape(line[2:]) + "</h1>")
        elif line.startswith("## "):
            body.append("<h2>" + escape(line[3:]) + "</h2>")
        elif line.strip():
            body.append("<div>" + escape(line) + "</div>")
        else:
            body.append("<br>")

    return HTMLResponse(
        '<!doctype html><html lang="es"><head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>ELCOHE-JURIS RD</title>'
        '<style>body{font:17px/1.6 system-ui,sans-serif;'
        'max-width:850px;margin:40px auto;padding:24px;'
        'color:#10243e}h1,h2{color:#10243e}'
        'nav a{margin-right:18px;color:#245b91}</style>'
        '</head><body><nav>'
        '<a href="/about">Inicio</a>'
        '<a href="/privacy">Privacidad</a>'
        '<a href="/terms">Términos</a>'
        '<a href="/support">Soporte</a>'
        '</nav><main>' + "".join(body) +
        '</main></body></html>',
        headers={
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy":
                "default-src 'none'; style-src 'unsafe-inline'; "
                "base-uri 'none'; frame-ancestors 'none'"
        }
    )

@router.get("/about")
def about():
    return render_page("ABOUT.md")

@router.get("/privacy")
def privacy():
    return render_page("PRIVACY.md")

@router.get("/terms")
def terms():
    return render_page("TERMS.md")

@router.get("/support")
def support():
    return render_page("SUPPORT.md")


@router.get("/.well-known/openai-apps-challenge", response_class=PlainTextResponse)
def openai_apps_challenge():
    return PlainTextResponse("1XISU4OBI1iJkr8ZTcZQRdNcA8p9PMvHWJ0wgsyXnwo")
