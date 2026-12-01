"""
Tests de la consola (backend/cli.py).

Existe porque en una laptop corporativa sin permisos de administrador no se
pudo instalar Node, y sin Node no hay interfaz. Estos tests comprueban que la
versión de texto respeta las MISMAS reglas duras que la web: ningún número sin
fuente, ninguna recomendación incompleta, nada de urgencia, y solo lectura.

No tocan la red: el proveedor de precios se sustituye por un doble.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.datapoint import Source  # noqa: E402
from app.providers.stooq import Bar, PriceSeries  # noqa: E402

TODAY = date.today()


def _cargar_cli():
    """cli.py no es parte del paquete app, así que se carga por ruta."""
    spec = importlib.util.spec_from_file_location("cli_bajo_prueba", BACKEND / "cli.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


cli = _cargar_cli()


@pytest.fixture()
def entorno(tmp_path, monkeypatch, capsys):
    """Base de datos temporal y precios deterministas."""
    db = tmp_path / "cli.db"
    monkeypatch.setattr("app.config.DB_PATH", db)
    monkeypatch.setattr("app.db.DB_PATH", db)

    def precios_falsos(ticker: str, ttl=None) -> PriceSeries:
        cierres = [80.0 + i * 0.1 for i in range(400)]
        inicio = TODAY - timedelta(days=len(cierres))
        barras = [
            Bar(day=inicio + timedelta(days=i), open=c, high=c * 1.01, low=c * 0.99,
                close=c, volume=1000)
            for i, c in enumerate(cierres)
        ]
        return PriceSeries(
            ticker=ticker.upper(), bars=barras,
            source=Source(name="Doble de test", url="https://example.invalid"))

    for destino in ("app.providers.prices.fetch_daily",
                    "app.core.portfolio.prices.fetch_daily",
                    "app.core.recommendation.prices.fetch_daily",
                    "app.core.cheaper.prices.fetch_daily",
                    "app.core.alerts.prices.fetch_daily"):
        monkeypatch.setattr(destino, precios_falsos)
    monkeypatch.setattr("app.core.cheaper.news_rss.fetch_news", lambda *a, **k: [])
    monkeypatch.setattr("app.core.recommendation.news_rss.fetch_news", lambda *a, **k: [])

    from app.providers import edgar
    monkeypatch.setattr(
        "app.core.recommendation.edgar.fetch_fundamentals",
        lambda t, a="accion": edgar.Fundamentals(
            ticker=t, cik=None, company_name=t,
            source=Source(name="SEC EDGAR (doble)", url=""),
            unavailable_reason="Sin red en los tests."),
    )
    return capsys


def ejecutar(*argv) -> int:
    sys.argv = ["cli.py", *argv]
    return cli.main()


def con_perfil():
    from app.db import get_conn, now_iso
    import json

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO profile (id, initial_capital, monthly_contribution,
               risk_tolerance, horizon_years, goals, experience, base_currency,
               emergency_fund_ok, notes, created_at, updated_at)
               VALUES (1,?,?,?,?,?,?,?,?,?,?,?)""",
            (5000, 300, "moderado", 20, json.dumps(["jubilación"]), "principiante",
             "USD", 1, "", now_iso(), now_iso()),
        )


# ---------------------------------------------------------------------------
class TestNoSeMueveNadaSinPerfil:
    def test_a_command_without_a_profile_explains_instead_of_crashing(self, entorno):
        with pytest.raises(SystemExit) as exc:
            ejecutar("cartera")
        assert exc.value.code == 2
        salida = entorno.readouterr()
        assert "perfil" in (salida.err + salida.out).lower()


# ---------------------------------------------------------------------------
class TestRegistrarDatos:
    def test_registering_a_holding_does_not_need_the_network(self, entorno, monkeypatch):
        con_perfil()

        def prohibido(*a, **k):
            raise AssertionError("Registrar una posición pidió un precio; no debe.")

        monkeypatch.setattr("app.core.portfolio.prices.fetch_daily", prohibido)
        assert ejecutar("comprado", "VTI", "--participaciones", "30", "--coste", "240") == 0
        assert ejecutar("efectivo", "2500") == 0
        assert ejecutar("cartera", "--rapido") == 0

    def test_it_says_out_loud_when_the_thesis_is_missing(self, entorno):
        con_perfil()
        ejecutar("comprado", "AAPL", "--participaciones", "10", "--coste", "180")
        salida = entorno.readouterr().out
        assert "no anotaste por qué" in salida.lower()

    def test_updating_a_holding_does_not_erase_its_thesis(self, entorno):
        """Regresión del mismo defecto que ya se corrigió en la web."""
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200",
                 "--tesis", "El mercado entero")
        ejecutar("comprado", "VTI", "--participaciones", "20", "--coste", "210")

        from app.core import thesis as thesis_mod
        from app.db import get_conn

        with get_conn() as conn:
            assert thesis_mod.load(conn, "VTI").text == "El mercado entero"

    def test_the_word_bought_does_not_mean_it_buys(self, entorno):
        """El comando se llama «comprado» en pasado a propósito: registra algo
        que TÚ ya hiciste. La ayuda tiene que dejarlo claro."""
        con_perfil()
        with pytest.raises(SystemExit):
            ejecutar("comprado", "--help")
        assert "no compra nada" in entorno.readouterr().out.lower()


# ---------------------------------------------------------------------------
class TestLasReglasDurasTambienEnTexto:
    def test_an_incomplete_recommendation_is_blocked(self, entorno):
        """El mismo candado que el frontend, en texto.

        Si falta cualquiera de las tres obligatorias, NO se pinta. Mostrarla a
        medias sería peor que no mostrarla.
        """
        base = {
            "ticker": "VOO", "name": "", "asset_type": "etf", "action": "comprar",
            "action_label": "comprar", "thesis": "Un fondo amplio.",
            "risks": ["Puede caer con el mercado."],
            "counter_argument": "El pasado del precio no predice el futuro.",
            "confidence": {"level": "media", "basis": ["Precio reciente citado."]},
            "notices": {"read_only": "", "not_advice": "", "news_are_interpretation": ""},
        }
        assert "BLOQUEADA" not in cli.render_recomendacion(base)

        for campo, valor in (("risks", []),
                             ("counter_argument", "  "),
                             ("confidence", {"level": "media", "basis": []})):
            roto = {**base, campo: valor}
            assert "BLOQUEADA" in cli.render_recomendacion(roto), campo

    def test_every_number_printed_carries_its_source_and_date(self, entorno):
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        ejecutar("analizar", "VOO")
        salida = entorno.readouterr().out

        # Cada cifra citada va acompañada de su procedencia en la línea siguiente.
        assert salida.count("fuente:") >= 5
        assert "dato al" in salida

    def test_a_missing_datum_says_why_instead_of_showing_a_zero(self, entorno):
        faltante = {"kind": "missing", "label": "PER", "reason": "No hay cobertura.",
                    "tried": "Finnhub"}
        texto = cli.dato(faltante)
        assert "no disponible" in texto
        assert "No hay cobertura." in texto
        assert "0" not in texto.replace("PER", "")

    def test_no_pressure_language_in_the_analysis(self, entorno):
        from app.core.guards import assert_no_pressure_language

        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        ejecutar("analizar", "VOO")
        assert_no_pressure_language(entorno.readouterr().out, "salida de la consola")

    def test_the_read_only_promise_is_printed(self, entorno):
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        ejecutar("analizar", "VOO")
        assert "solo lectura" in entorno.readouterr().out.lower()


# ---------------------------------------------------------------------------
class TestPantallasCompletas:
    def test_briefing_runs_end_to_end(self, entorno):
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        assert ejecutar("briefing", "--sin-ideas") == 0
        assert "BRIEFING DIARIO" in entorno.readouterr().out

    def test_cheaper_runs_and_promises_nothing(self, entorno):
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        assert ejecutar("barato", "--sin-noticias") == 0
        salida = entorno.readouterr().out.lower()
        assert "nadie sabe" in salida
        assert "volverá a subir, ni cuándo" in salida or "volvera a subir" in salida

    def test_export_writes_every_table(self, entorno, tmp_path):
        con_perfil()
        ejecutar("comprado", "VTI", "--participaciones", "10", "--coste", "200")
        destino = tmp_path / "export.json"
        assert ejecutar("exportar", "--out", str(destino)) == 0

        import json
        datos = json.loads(destino.read_text(encoding="utf-8"))
        assert datos["tables"]["holdings"]
        assert datos["tables"]["profile"]

    def test_watchlist_round_trip(self, entorno):
        con_perfil()
        assert ejecutar("seguir", "VXUS", "--porque", "diversificar") == 0
        ejecutar("watchlist")
        assert "VXUS" in entorno.readouterr().out

        assert ejecutar("dejar", "VXUS") == 0
        entorno.readouterr()          # descarta el acuse de «quitado»
        ejecutar("watchlist")
        assert "WATCHLIST (0)" in entorno.readouterr().out
