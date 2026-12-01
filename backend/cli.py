#!/usr/bin/env python3
"""
La herramienta entera desde la consola, sin interfaz web y sin Node.

POR QUÉ EXISTE
En una laptop corporativa sin permisos de administrador, las descargas de
Node llegaron truncadas (1 MB de los 30 que pesa) dos veces seguidas: un proxy
corporativo las cortaba. Sin Node no hay interfaz, y sin interfaz no había
forma de registrar la cartera — se podía leer el briefing, pero no meter los
datos de los que vive. Esto cierra ese hueco con lo único que esa máquina sí
tenía: Python.

LO QUE NO CAMBIA
Las cuatro reglas duras son las mismas, porque viven en el motor y no en la
pantalla: ningún número sin fuente y fecha, ninguna recomendación sin riesgos
y contra-argumento, nada de urgencia, y SOLO LECTURA — aquí tampoco hay
ninguna ruta que envíe una orden a un bróker.

LO QUE SÍ SE PIERDE, Y CONVIENE SABERLO
El gráfico de precio con su media de 200 días, y poder leer la evidencia a
favor y en contra una al lado de la otra. En texto van una detrás de otra, que
se compara peor. No es equivalente a la interfaz; es lo que se puede tener sin
instalar nada.

    .venv\\Scripts\\python.exe backend\\cli.py --help
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import daily  # noqa: E402  (reutiliza su renderizado del briefing)
from app.core import alerts as alerts_core  # noqa: E402
from app.core import cheaper as cheaper_mod  # noqa: E402
from app.core import thesis as thesis_mod  # noqa: E402
from app.core.briefing import build  # noqa: E402
from app.core.portfolio import load_portfolio, portfolio_dict  # noqa: E402
from app.core.profile import (  # noqa: E402
    EXPERIENCE_LEVELS,
    RISK_LEVELS,
    derive_strategy,
)
from app.core.recommendation import InsufficientData, analyze  # noqa: E402
from app.core.universe import guess_asset_type  # noqa: E402
from app.db import export_all, get_conn, now_iso  # noqa: E402
from app.deps import load_profile, load_user_facts  # noqa: E402

ANCHO = 74


# ---------------------------------------------------------------------------
# Utilidades de presentación
# ---------------------------------------------------------------------------
def regla(c: str = "=") -> str:
    return c * ANCHO


def titulo(texto: str) -> str:
    return f"\n{regla()}\n{texto}\n{regla()}"


def parrafo(texto: str, sangria: str = "  ") -> str:
    """Un párrafo ajustado al ancho. El texto largo sin cortar no se lee."""
    return "\n".join(
        textwrap.fill(linea, width=ANCHO, initial_indent=sangria,
                      subsequent_indent=sangria) or sangria
        for linea in (texto or "").split("\n")
    )


def dinero(v) -> str:
    return "no disponible" if v is None else f"US$ {v:,.2f}"


def pct(v) -> str:
    return "—" if v is None else f"{v:,.1f} %"


def dato(d: dict, sangria: str = "    ") -> str:
    """Un dato CITADO, o su ausencia con el motivo.

    Nunca imprime un valor suelto: o va con su fuente y su fecha, o va dicho
    como que falta. Es la regla dura número uno aplicada a la salida de texto.
    """
    if not d:
        return ""
    if d.get("kind") == "missing":
        intento = f" (se intentó: {d['tried']})" if d.get("tried") else ""
        return f"{sangria}{d['label']}: no disponible — {d['reason']}{intento}"
    viejo = " · DATO VIEJO" if d.get("age_days", 0) > 45 else ""
    return (f"{sangria}{d['label']}: {d['formatted']}\n"
            f"{sangria}  fuente: {d['source_name']}, dato al {d['as_of']}{viejo}")


def lista_datos(datos, sangria: str = "    ") -> str:
    return "\n".join(filter(None, (dato(d, sangria) for d in (datos or []))))


# ---------------------------------------------------------------------------
# Contexto compartido
# ---------------------------------------------------------------------------
def contexto(conn, con_precios: bool = True):
    """Perfil, estrategia y cartera. Sin perfil no se puede hacer nada."""
    perfil = load_profile(conn)
    if perfil is None:
        print(
            "Todavía no has creado tu perfil, y sin él no puedo personalizar nada.\n"
            "Créalo con:  python backend/cli.py perfil --crear",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return perfil, derive_strategy(perfil), load_portfolio(conn, with_prices=con_precios)


def preguntar(texto: str, por_defecto: str = "") -> str:
    sufijo = f" [{por_defecto}]" if por_defecto else ""
    return input(f"  {texto}{sufijo}: ").strip() or por_defecto


def preguntar_numero(texto: str, por_defecto: str = "") -> float:
    while True:
        bruto = preguntar(texto, por_defecto).replace(",", "")
        try:
            return float(bruto)
        except ValueError:
            print("    Eso no es un número. Escribe sólo cifras, por ejemplo 5000.")


def preguntar_opcion(texto: str, opciones, por_defecto: str) -> str:
    print(f"  {texto}")
    for o in opciones:
        print(f"    - {o}")
    while True:
        v = preguntar("Escribe una", por_defecto).lower()
        if v in opciones:
            return v
        print(f"    Tiene que ser una de: {', '.join(opciones)}")


# ---------------------------------------------------------------------------
# perfil
# ---------------------------------------------------------------------------
def cmd_perfil(args) -> int:
    with get_conn() as conn:
        if not args.crear:
            perfil = load_profile(conn)
            if perfil is None:
                print("No hay perfil todavía. Créalo con:  cli.py perfil --crear")
                return 2
            e = derive_strategy(perfil)
            print(titulo("TU PERFIL"))
            print(f"  Capital inicial ....... {dinero(perfil.initial_capital)}")
            print(f"  Aporte mensual ........ {dinero(perfil.monthly_contribution)}")
            print(f"  Tolerancia al riesgo .. {perfil.risk_tolerance}")
            print(f"  Horizonte ............. {perfil.horizon_years} años")
            print(f"  Experiencia ........... {perfil.experience}")
            print(f"  Fondo de emergencia ... {'sí' if perfil.emergency_fund_ok else 'no'}")
            print(f"  Objetivos ............. {', '.join(perfil.goals) or '(ninguno)'}")
            print(titulo("LA ESTRATEGIA QUE SALE DE AHÍ"))
            print(f"  En acciones ........... {pct(e.target_stocks_pct)}")
            print(f"  En bonos .............. {pct(e.target_bonds_pct)}")
            print(f"  Tope por posición ..... {pct(e.max_position_pct)}")
            print(f"  Tope por acción suelta  {pct(e.max_single_stock_pct)}")
            print(f"  Efectivo mínimo ....... {pct(e.min_cash_pct)}")
            print("\n  Por qué estas reglas:")
            for r in e.rationale:
                print(parrafo(f"· {r}", "    "))
            return 0

    print(titulo("CREAR TU PERFIL"))
    print(parrafo(
        "De estas respuestas sale tu estrategia, y de la estrategia salen todas "
        "las ideas y avisos. No hay respuestas correctas: hay las tuyas."))
    print()
    capital = preguntar_numero("¿Cuánto vas a invertir para empezar? (USD)", "1000")
    aporte = preguntar_numero("¿Cuánto podrías aportar cada mes? (USD, 0 si ninguno)", "0")
    riesgo = preguntar_opcion("¿Cómo llevarías una caída del 30 % sin tocar nada?",
                              RISK_LEVELS, "moderado")
    horizonte = int(preguntar_numero("¿En cuántos años pensarías usar este dinero?", "15"))
    experiencia = preguntar_opcion("¿Cuánta experiencia tienes invirtiendo?",
                                   EXPERIENCE_LEVELS, "principiante")
    emergencia = preguntar(
        "¿Tienes ya un fondo de emergencia aparte? (si/no)", "no").lower().startswith("s")
    objetivos = [o.strip() for o in preguntar(
        "¿Para qué inviertes? (separa con comas)", "jubilación").split(",") if o.strip()]

    if not emergencia:
        print()
        print(parrafo(
            "AVISO: sin un fondo de emergencia aparte, una urgencia te puede obligar "
            "a vender en el peor momento. Esto no te impide seguir, pero conviene "
            "que lo sepas antes que después."))

    with get_conn() as conn:
        anterior = conn.execute("SELECT created_at FROM profile WHERE id = 1").fetchone()
        conn.execute(
            """
            INSERT INTO profile (id, initial_capital, monthly_contribution, risk_tolerance,
                                 horizon_years, goals, experience, base_currency,
                                 emergency_fund_ok, notes, created_at, updated_at)
            VALUES (1,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                initial_capital = excluded.initial_capital,
                monthly_contribution = excluded.monthly_contribution,
                risk_tolerance = excluded.risk_tolerance,
                horizon_years = excluded.horizon_years,
                goals = excluded.goals,
                experience = excluded.experience,
                emergency_fund_ok = excluded.emergency_fund_ok,
                updated_at = excluded.updated_at
            """,
            (capital, aporte, riesgo, horizonte, json.dumps(objetivos, ensure_ascii=False),
             experiencia, "USD", int(emergencia), "",
             anterior["created_at"] if anterior else now_iso(), now_iso()),
        )
    print("\n  Perfil guardado. Mira la estrategia con:  cli.py perfil")
    return 0


# ---------------------------------------------------------------------------
# cartera
# ---------------------------------------------------------------------------
def cmd_cartera(args) -> int:
    with get_conn() as conn:
        perfil, estrategia, estado = contexto(conn, con_precios=not args.rapido)
        d = portfolio_dict(estado, perfil, estrategia)
        tesis = thesis_mod.load_all(conn)
        falta_tesis = thesis_mod.missing_thesis_warning(tesis)
        tesis_vieja = thesis_mod.stale_thesis_warning(tesis)

    print(titulo("MI CARTERA"))
    if d["prices_pending"]:
        print("  (modo rápido: sin consultar precios, sólo lo que tienes guardado)\n")
    print(f"  Valor total ....... {dinero(d['total_value'])}")
    print(f"  Invertido ......... {dinero(d['invested_value'])}")
    print(f"  Efectivo .......... {dinero(d['cash'])} ({pct(d['cash_pct'])})")
    print(f"  En acciones ....... {pct(d['stocks_vs_bonds']['acciones'])}")
    print(f"  En bonos .......... {pct(d['stocks_vs_bonds']['bonos'])}")
    print(f"  Acciones sueltas .. {pct(d['individual_stock_pct'])}")

    if d["data_warning"]:
        print(f"\n  AVISO: {d['data_warning']}")

    print(f"\n  POSICIONES ({len(d['positions'])})")
    print(f"  {regla('-')[:ANCHO-2]}")
    if not d["positions"]:
        print("    Todavía no registraste ninguna. Añade una con:")
        print("      cli.py comprado VTI --participaciones 10 --coste 240")
    for p in d["positions"]:
        precio = (p["price"]["formatted"] if p["price"]
                  else ("consultando…" if p["price_pending"] else "sin precio"))
        print(f"    {p['ticker']:<6} {p['shares']:>10,.4f} part.  coste {dinero(p['avg_cost'])}")
        print(f"           precio {precio:<16} valor {dinero(p['market_value'])}")
        print(f"           peso {pct(p['weight_pct']):<10} P/G {dinero(p['unrealized_gain'])}")
        if p["price"]:
            print(f"           fuente: {p['price']['source_name']}, al {p['price']['as_of']}")
        if p["price_error"]:
            print(f"           sin precio: {p['price_error']}")
        print()

    if d["deviations"]:
        print(f"  FRENTE A TU ESTRATEGIA ({len(d['deviations'])})")
        print(f"  {regla('-')[:ANCHO-2]}")
        for dv in d["deviations"]:
            print(parrafo(f"· {dv['message']}", "    "))
            print(lista_datos(dv["numbers"], "      "))
            print()

    if falta_tesis:
        print(parrafo(f"TESIS: {falta_tesis}"))
    if tesis_vieja:
        print(parrafo(f"TESIS: {tesis_vieja}"))
    return 0


def cmd_comprado(args) -> int:
    """Registra una posición que YA tienes. No compra nada."""
    tipo = guess_asset_type(args.ticker, args.tipo)
    with get_conn() as conn:
        anterior = conn.execute(
            "SELECT thesis, invalidation FROM holdings WHERE ticker = ?",
            (args.ticker.upper(),)).fetchone()
        # Actualizar una posición sin repetir la tesis no debe borrarla.
        tesis = args.tesis if args.tesis is not None else (anterior["thesis"] if anterior else "")
        invalid = (args.invalidacion if args.invalidacion is not None
                   else (anterior["invalidation"] if anterior else ""))
        conn.execute(
            """
            INSERT INTO holdings (ticker, shares, avg_cost, asset_type, notes,
                                  thesis, invalidation, updated_at)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(ticker) DO UPDATE SET
                shares = excluded.shares, avg_cost = excluded.avg_cost,
                asset_type = excluded.asset_type, thesis = excluded.thesis,
                invalidation = excluded.invalidation, updated_at = excluded.updated_at
            """,
            (args.ticker.upper(), args.participaciones, args.coste, tipo, "",
             tesis, invalid, now_iso()),
        )
    print(f"  Registrado: {args.ticker.upper()} — {args.participaciones} participaciones "
          f"a {dinero(args.coste)} de coste medio.")
    if not tesis:
        print(parrafo(
            "No anotaste POR QUÉ la compraste. Sin eso, lo único que la herramienta "
            "puede mirar para opinar sobre vender es el precio, que es la peor señal "
            "posible. Añádela con --tesis \"...\" cuando quieras."))
    return 0


def cmd_vendido(args) -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM holdings WHERE ticker = ?", (args.ticker.upper(),))
    if cur.rowcount == 0:
        print(f"  {args.ticker.upper()} no estaba en tu cartera.")
        return 1
    print(f"  Quitado {args.ticker.upper()} de tu cartera.")
    return 0


def cmd_efectivo(args) -> int:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO cash (id, amount, updated_at) VALUES (1,?,?) "
            "ON CONFLICT(id) DO UPDATE SET amount = excluded.amount, "
            "updated_at = excluded.updated_at",
            (args.monto, now_iso()),
        )
    print(f"  Efectivo actualizado: {dinero(args.monto)}")
    return 0


# ---------------------------------------------------------------------------
# watchlist
# ---------------------------------------------------------------------------
def cmd_watchlist(args) -> int:
    with get_conn() as conn:
        filas = conn.execute("SELECT * FROM watchlist ORDER BY created_at DESC").fetchall()
    print(titulo(f"WATCHLIST ({len(filas)})"))
    if not filas:
        print("    Vacía. Añade con:  cli.py seguir VXUS --porque \"diversificar fuera de EEUU\"")
    for f in filas:
        print(f"    {f['ticker']:<6} {f['reason'] or '(sin motivo anotado)'}")
        if f["target_buy_price"]:
            print(f"           aviso si cierra por debajo de {dinero(f['target_buy_price'])}")
        if f["max_drawdown_pct"]:
            print(f"           aviso si cae más de {f['max_drawdown_pct']} % desde su máximo")
    return 0


def cmd_seguir(args) -> int:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO watchlist (ticker, asset_type, reason, target_buy_price,
                                   max_drawdown_pct, created_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(ticker) DO UPDATE SET
                reason = excluded.reason,
                target_buy_price = excluded.target_buy_price,
                max_drawdown_pct = excluded.max_drawdown_pct
            """,
            (args.ticker.upper(), guess_asset_type(args.ticker, None), args.porque or "",
             args.avisar_bajo, args.avisar_caida, now_iso()),
        )
    print(f"  Siguiendo {args.ticker.upper()}.")
    return 0


def cmd_dejar(args) -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM watchlist WHERE ticker = ?", (args.ticker.upper(),))
    print(f"  {'Quitado de' if cur.rowcount else 'No estaba en'} tu watchlist: "
          f"{args.ticker.upper()}.")
    return 0


# ---------------------------------------------------------------------------
# analizar
# ---------------------------------------------------------------------------
def render_recomendacion(r: dict) -> str:
    """La recomendación completa, en texto.

    Mismo candado que la interfaz: si falta cualquiera de las tres cosas
    obligatorias, NO se imprime. Una recomendación incompleta es un defecto del
    programa, y mostrarla a medias sería peor que no mostrarla.
    """
    faltas = []
    if not r.get("risks"):
        faltas.append("no trae riesgos")
    if not (r.get("counter_argument") or "").strip():
        faltas.append("no trae contra-argumento")
    if not r.get("confidence", {}).get("basis"):
        faltas.append("no dice en qué se basa su confianza")
    if faltas:
        return (f"\n  RECOMENDACIÓN BLOQUEADA: {' y '.join(faltas)}.\n"
                "  Una recomendación incompleta es un defecto del programa, así que no "
                "se muestra. No es algo que hayas hecho mal.")

    o = [titulo(f"{r['ticker']} — {r['action_label'].upper()}")]
    if r.get("name"):
        o.append(f"  {r['name']}")
    o.append(f"  Tipo: {'ETF' if r['asset_type'] == 'etf' else 'Acción'}")
    o.append("")
    o.append(parrafo(r["thesis"]))

    rev = r.get("thesis_review") or {}
    if rev:
        o += ["", f"  TU TESIS — {rev.get('headline','')}"]
        if rev.get("has_thesis"):
            o.append(parrafo(f"«{rev.get('thesis','')}»", "    "))
            if rev.get("invalidation"):
                o.append(parrafo(f"Dejarías de creerlo si: {rev['invalidation']}", "    "))
            o.append(parrafo(rev.get("question", ""), "    "))
        else:
            o.append(parrafo(rev.get("explanation", ""), "    "))

    s = r.get("suggested_position") or {}
    o += ["", "  TAMAÑO SUGERIDO"]
    if s.get("applies"):
        linea = f"    {dinero(s.get('amount_usd'))}"
        if s.get("pct_of_portfolio") is not None:
            linea += f"  ({pct(s['pct_of_portfolio'])} de tu cartera)"
        if s.get("approx_shares"):
            linea += f"  ≈ {s['approx_shares']} participaciones"
        o.append(linea)
    o.append(parrafo(s.get("explanation", ""), "    "))

    if r.get("beginner_warnings"):
        o += ["", "  ANTES DE SEGUIR"]
        for w in r["beginner_warnings"]:
            o.append(parrafo(f"· {w}", "    "))

    o += ["", "  EVIDENCIA", f"  {regla('-')[:ANCHO-2]}"]
    for ev in r.get("evidence", []):
        o.append(parrafo(f"[{ev['kind']}] {ev['claim']}", "    "))
        datos = lista_datos(ev.get("data"), "      ")
        if datos:
            o.append(datos)
        o.append("")

    o += ["  RIESGOS CONCRETOS", f"  {regla('-')[:ANCHO-2]}"]
    for x in r["risks"]:
        o.append(parrafo(f"· {x}", "    "))

    o += ["", "  EL ARGUMENTO MÁS FUERTE EN CONTRA", f"  {regla('-')[:ANCHO-2]}"]
    o.append(parrafo(r["counter_argument"], "    "))

    o += ["", "  CÓMO ENCAJA CON TU CARTERA", f"  {regla('-')[:ANCHO-2]}"]
    o.append(parrafo(r.get("portfolio_fit", ""), "    "))
    datos = lista_datos(r.get("portfolio_fit_data"), "      ")
    if datos:
        o.append(datos)

    c = r["confidence"]
    o += ["", f"  CONFIANZA: {c['level'].upper()}", f"  {regla('-')[:ANCHO-2]}", "    Se basa en:"]
    for b in c["basis"]:
        o.append(parrafo(f"· {b}", "      "))
    if c.get("data_gaps"):
        o.append("    Qué le falta o es incierto:")
        for g in c["data_gaps"]:
            o.append(parrafo(f"· {g}", "      "))

    o += ["", "  CÓMO SE LLEGÓ A ESTA IDEA", f"  {regla('-')[:ANCHO-2]}"]
    for b in r.get("score_breakdown", []):
        o.append(f"    {b['points']:>+6.1f}  {b['factor']}")
        o.append(parrafo(b["note"], "            "))

    if r.get("news"):
        o += ["", "  NOTICIAS RECIENTES", f"  {regla('-')[:ANCHO-2]}"]
        o.append(parrafo(r["notices"]["news_are_interpretation"], "    "))
        for n in r["news"][:6]:
            o.append(parrafo(f"· {n['title']}", "    "))
            o.append(f"      {n['source_name']}, {n.get('published') or 'sin fecha'}")
            o.append(f"      {n['url']}")

    o += ["", regla(), parrafo(r["notices"]["read_only"]), "",
          parrafo(r["notices"]["not_advice"]), regla()]
    return "\n".join(o)


def cmd_analizar(args) -> int:
    with get_conn() as conn:
        perfil, estrategia, estado = contexto(conn)
        try:
            rec = analyze(
                args.ticker, perfil, estrategia, estado,
                asset_type_hint=args.tipo,
                user_facts=load_user_facts(conn, args.ticker),
                position_thesis=thesis_mod.load(conn, args.ticker),
            )
        except InsufficientData as exc:
            print(f"\n  No puedo analizar {args.ticker.upper()}: {exc.detail}", file=sys.stderr)
            print("  No me invento un análisis sin datos.", file=sys.stderr)
            return 1
    print(render_recomendacion(rec.to_dict()))
    return 0


# ---------------------------------------------------------------------------
# barato
# ---------------------------------------------------------------------------
def cmd_barato(args) -> int:
    with get_conn() as conn:
        perfil, estrategia, estado = contexto(conn)
        d = cheaper_mod.find(conn, perfil, estrategia, estado, with_news=not args.sin_noticias)

    print(titulo("MÁS BARATO QUE HACE POCO"))
    print(parrafo(d["no_forecast_notice"]))
    print()
    print(parrafo(d["scope_notice"]))

    for clave, encabezado in (("broad", "FONDOS AMPLIOS"), ("individual", "ACCIONES SUELTAS")):
        items = d[clave]
        print(f"\n  {encabezado} ({len(items)})")
        print(f"  {regla('-')[:ANCHO-2]}")
        if not items:
            print("    Nada por aquí.")
        for it in items:
            nombre = f" {it['name']}" if it["name"] else ""
            tengo = "  [ya la tienes]" if it["held"] else ""
            print(f"    {it['ticker']}{nombre}{tengo}")
            print(f"      {it['drawdown']['formatted']} desde su máximo de 52 semanas")
            print(f"      {it['drawdown']['source_name']}, al {it['drawdown']['as_of']}")
            print(parrafo(it["reading"], "      "))
            for w in it["warnings"]:
                print(parrafo(f"· {w}", "        "))
            for n in (it["news"] or [])[:3]:
                print(f"        noticia: {n['title']}")
            print()

    if not d["broad"] and not d["individual"]:
        print(parrafo(d["empty_notice"]))
    for p in d["problems"]:
        print(parrafo(f"No se pudo mirar — {p}"))
    return 0


# ---------------------------------------------------------------------------
# briefing / alertas / exportar
# ---------------------------------------------------------------------------
def cmd_briefing(args) -> int:
    with get_conn() as conn:
        perfil, estrategia, estado = contexto(conn)
        refresco = alerts_core.generate_and_store(conn, perfil, estrategia, estado)
        b = build(conn, perfil, estrategia, estado, include_ideas=not args.sin_ideas)
    print(daily.render(b, refresco))
    return 0


def cmd_alertas(args) -> int:
    with get_conn() as conn:
        items = alerts_core.list_alerts(conn, only_unread=args.sin_leer, limit=50)
        if args.marcar_leidas:
            conn.execute("UPDATE alerts SET read_at = ? WHERE read_at IS NULL", (now_iso(),))
    print(titulo(f"ALERTAS ({len(items)})"))
    print(parrafo("Señalan cosas que vale la pena mirar. Ninguna pide que actúes hoy."))
    print()
    if not items:
        print("    Nada pendiente. Un día tranquilo es una buena noticia.")
    for a in items:
        leida = "" if not a.get("read_at") else "  (leída)"
        print(f"    [{a['kind']}] {a['title']}{leida}")
        print(parrafo(a["body"], "      "))
        print(lista_datos(a.get("evidence"), "      "))
        print()
    if args.marcar_leidas:
        print("  Todas marcadas como leídas.")
    return 0


def cmd_exportar(args) -> int:
    """Tus datos son tuyos, y en una máquina que no controlas esto importa más."""
    destino = Path(args.out or f"mis-datos-inversion-{date.today().isoformat()}.json")
    destino.write_text(
        json.dumps(export_all(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  Exportado a: {destino.resolve()}")
    print(parrafo(
        "Guarda una copia fuera de esta máquina. Si es una laptop del trabajo, el día "
        "que la reinstalen o cambies de empleo te quedas sin ella y sin aviso."))
    return 0


# ---------------------------------------------------------------------------
def main() -> int:
    p = argparse.ArgumentParser(
        prog="cli.py",
        description="Tu herramienta de inversión, desde la consola. SOLO LECTURA: "
                    "sugiere y explica, nunca envía órdenes a un bróker.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""
            Ejemplos:
              cli.py perfil --crear
              cli.py comprado VTI --participaciones 30 --coste 240 --tesis "el mercado entero"
              cli.py efectivo 2500
              cli.py briefing
              cli.py analizar VOO
              cli.py barato
              cli.py exportar
        """),
    )
    sub = p.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("perfil", help="Ver tu perfil y tu estrategia, o crearlo.")
    s.add_argument("--crear", action="store_true", help="Crear o rehacer el perfil.")
    s.set_defaults(func=cmd_perfil)

    s = sub.add_parser("cartera", help="Tus posiciones, valoradas con precios reales.")
    s.add_argument("--rapido", action="store_true",
                   help="Sin consultar precios: sólo lo guardado. Instantáneo.")
    s.set_defaults(func=cmd_cartera)

    s = sub.add_parser(
        "comprado",
        help="Registrar algo que YA compraste (no compra nada).",
        description=(
            "Registra en tu bitácora una posición que YA tienes. NO compra nada: "
            "esta herramienta no se conecta a ningún bróker. El verbo va en pasado "
            "a propósito — tú operas a mano y luego lo anotas aquí."
        ),
    )
    s.add_argument("ticker")
    s.add_argument("--participaciones", type=float, required=True)
    s.add_argument("--coste", type=float, required=True, help="Coste medio por participación.")
    s.add_argument("--tipo", choices=("accion", "etf"), default=None)
    s.add_argument("--tesis", default=None, help="Por qué la compraste.")
    s.add_argument("--invalidacion", default=None, help="Qué te haría dejar de creerlo.")
    s.set_defaults(func=cmd_comprado)

    s = sub.add_parser("vendido", help="Quitar una posición de tu cartera.")
    s.add_argument("ticker")
    s.set_defaults(func=cmd_vendido)

    s = sub.add_parser("efectivo", help="Fijar cuánto efectivo sin invertir tienes.")
    s.add_argument("monto", type=float)
    s.set_defaults(func=cmd_efectivo)

    s = sub.add_parser("watchlist", help="Lo que sigues.")
    s.set_defaults(func=cmd_watchlist)

    s = sub.add_parser("seguir", help="Añadir un símbolo a tu watchlist.")
    s.add_argument("ticker")
    s.add_argument("--porque", default="", help="Por qué lo sigues.")
    s.add_argument("--avisar-bajo", type=float, default=None, help="Avísame si cierra bajo X USD.")
    s.add_argument("--avisar-caida", type=float, default=None, help="Avísame si cae X %% desde máximos.")
    s.set_defaults(func=cmd_seguir)

    s = sub.add_parser("dejar", help="Quitar un símbolo de tu watchlist.")
    s.add_argument("ticker")
    s.set_defaults(func=cmd_dejar)

    s = sub.add_parser("analizar", help="Recomendación completa de un símbolo.")
    s.add_argument("ticker")
    s.add_argument("--tipo", choices=("accion", "etf"), default=None)
    s.set_defaults(func=cmd_analizar)

    s = sub.add_parser("barato", help="Lo tuyo que cotiza por debajo de su máximo.")
    s.add_argument("--sin-noticias", action="store_true", help="Más rápido: sin titulares.")
    s.set_defaults(func=cmd_barato)

    s = sub.add_parser("briefing", help="Tu resumen del día.")
    s.add_argument("--sin-ideas", action="store_true", help="Más rápido: sin analizar candidatos.")
    s.set_defaults(func=cmd_briefing)

    s = sub.add_parser("alertas", help="Lo que vale la pena mirar.")
    s.add_argument("--sin-leer", action="store_true", help="Sólo las no leídas.")
    s.add_argument("--marcar-leidas", action="store_true")
    s.set_defaults(func=cmd_alertas)

    s = sub.add_parser("exportar", help="Volcar TODOS tus datos a un JSON.")
    s.add_argument("--out", default="", help="Ruta del archivo.")
    s.set_defaults(func=cmd_exportar)

    args = p.parse_args()
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n  Cancelado. No se ha cambiado nada.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
