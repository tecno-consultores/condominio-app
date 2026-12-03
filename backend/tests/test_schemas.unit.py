import inspect
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from src import schemas as schemas_module
from src.routers.auth import LoginData
from src.schemas import (
    CierreMensualRequest,
    ComplementoFinancieroResumen,
    ComunicadoCreate,
    EgresoCreate,
    MaleteroCreate,
    MaleteroResponse,
    MaleteroUpdate,
    PagoRechazo,
    PagoReportar,
    PaseVisitaCreate,
    PuestoEstacionamientoCreate,
    PuestoEstacionamientoUpdate,
    ReciboCreate,
    TasaCambioCreate,
    UnidadResponse,
    UsuarioCreate,
    UsuarioResponse,
)


def test_usuario_schema_valido() -> None:
    """Valida que Pydantic acepta un payload de registro correcto con los nuevos campos"""
    user = UsuarioCreate(
        nombre="Juan Perez",
        cedula="V-12345678",
        correo="juan@example.com",
        telefono="+584121234567",
        password="SecurePassword123!",
        unidad_solicitada_id=1,
        tipo_ocupante_solicitado="PROPIETARIO",
    )
    assert user.nombre == "Juan Perez"
    assert user.password == "SecurePassword123!"
    assert user.unidad_solicitada_id == 1
    assert user.tipo_ocupante_solicitado == "PROPIETARIO"


def test_usuario_schema_correo_invalido() -> None:
    """Valida que Pydantic rechaza correos malformados de acuerdo a EmailStr"""
    with pytest.raises(ValidationError) as exc_info:
        UsuarioCreate(
            nombre="Maria Lopez",
            cedula="V-87654321",
            correo="maria-correo-falso",
            telefono="+584129876543",
            password="SecurePassword123!",
            unidad_solicitada_id=1,
            tipo_ocupante_solicitado="INQUILINO",
        )

    assert "correo" in str(exc_info.value)


def test_usuario_response_from_attributes() -> None:
    """Valida que UsuarioResponse construye correctamente el modelo a partir de atributos"""

    class MockUsuario:
        id: int = 10
        nombre: str = "Ana Morales"
        cedula: str = "V-20000000"
        correo: str = "ana@example.com"
        telefono: str = "+584140000000"
        es_activo: bool = False
        rol: str = "FANTASMA"

    response = UsuarioResponse.model_validate(MockUsuario())
    assert response.id == 10
    assert response.nombre == "Ana Morales"
    assert response.es_activo is False
    assert response.rol == "FANTASMA"


def test_pago_reportar_schema_valido() -> None:
    pago = PagoReportar(recibo_id=1, monto=Decimal("100.00"), moneda="USD", metodo_pago="EFECTIVO")
    assert pago.moneda == "USD"
    assert pago.numero_referencia is None
    assert pago.url_comprobante is None


def test_pago_reportar_moneda_invalida() -> None:
    with pytest.raises(ValidationError):
        PagoReportar.model_validate({"recibo_id": 1, "monto": "100.00", "moneda": "EUR", "metodo_pago": "EFECTIVO"})


def test_pago_reportar_monto_no_positivo() -> None:
    with pytest.raises(ValidationError):
        PagoReportar(recibo_id=1, monto=Decimal(0), moneda="USD", metodo_pago="EFECTIVO")


def test_pago_rechazo_motivo_vacio_invalido() -> None:
    with pytest.raises(ValidationError):
        PagoRechazo(motivo="")


def test_pago_rechazo_motivo_valido() -> None:
    assert PagoRechazo(motivo="Sin comprobante").motivo == "Sin comprobante"


def test_tasa_cambio_schema_tasa_no_positiva() -> None:
    with pytest.raises(ValidationError):
        TasaCambioCreate(tasa_usd_ves=Decimal(0))


def test_tasa_cambio_schema_fecha_opcional() -> None:
    tasa = TasaCambioCreate(tasa_usd_ves=Decimal("36.5000"))
    assert tasa.fecha is None


def test_recibo_schema_periodo_invalido() -> None:
    with pytest.raises(ValidationError):
        ReciboCreate(unidad_id=1, periodo="2026/10", monto_usd=Decimal("100.00"))


def test_recibo_schema_valido() -> None:
    recibo = ReciboCreate(unidad_id=1, periodo="2026-10", monto_usd=Decimal("100.00"))
    assert recibo.periodo == "2026-10"


def test_egreso_create_schema_valido() -> None:
    egreso = EgresoCreate(
        periodo="2026-10",
        categoria="LIMPIEZA",
        descripcion="Insumos",
        monto=Decimal("50.00"),
        moneda="VES",
    )
    assert egreso.categoria == "LIMPIEZA"


def test_cierre_mensual_request_valido() -> None:
    assert CierreMensualRequest(periodo="2026-10").periodo == "2026-10"


def test_cierre_mensual_request_periodo_invalido() -> None:
    with pytest.raises(ValidationError):
        CierreMensualRequest(periodo="octubre")


def test_url_evidencia_segura_bloquea_esquemas_peligrosos() -> None:
    """Valida que UrlEvidenciaSegura bloquea javascript:, data:, file: y URLs sin esquema válido."""
    for url_maliciosa in [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "   ",
        "ftp://servidor.interno/archivo.png",
    ]:
        with pytest.raises(ValidationError):
            PagoReportar(
                recibo_id=1,
                monto=Decimal("50.00"),
                moneda="USD",
                metodo_pago="EFECTIVO",
                url_comprobante=url_maliciosa,
            )

    pago_https = PagoReportar(
        recibo_id=1,
        monto=Decimal("50.00"),
        moneda="USD",
        metodo_pago="EFECTIVO",
        url_comprobante="https://cdn.condominio.local/recibos/1.avif",
    )
    assert pago_https.url_comprobante == "https://cdn.condominio.local/recibos/1.avif"

    pago_relativo = PagoReportar(
        recibo_id=1,
        monto=Decimal("50.00"),
        moneda="USD",
        metodo_pago="EFECTIVO",
        url_comprobante="/media/recibos/1.avif",
    )
    assert pago_relativo.url_comprobante == "/media/recibos/1.avif"


def _descubrir_esquemas_publicos() -> dict[str, type[BaseModel]]:
    """Descubre dinámicamente todos los BaseModel públicos de src.schemas y LoginData."""
    encontrados: dict[str, type[BaseModel]] = {
        nombre: cls
        for nombre, cls in inspect.getmembers(schemas_module, inspect.isclass)
        if issubclass(cls, BaseModel)
        and cls is not BaseModel
        and cls.__module__ == schemas_module.__name__
        and not nombre.startswith("_")
    }
    encontrados["LoginData"] = LoginData
    return encontrados


_USUARIO_BASE_VALIDO: dict[str, Any] = {
    "nombre": "Ana Morales",
    "cedula": "V-20000000",
    "correo": "ana@example.com",
    "telefono": "+584140000000",
}

_CONSULTA_RESUMEN_VALIDA: dict[str, Any] = {
    "id": 1,
    "titulo": "Impermeabilización Techo",
    "descripcion_legal": "Consulta escrita Art. 23 LPH para techo.",
    "tipo_consulta": "CARTA_CONSULTA_1RA",
    "regla_quorum": "DOS_TERCIOS",
    "quorum_minimo_alicuota": "66.6667",
    "participacion_alicuota": "60.0000",
    "alicuota_aprobatoria": "60.0000",
    "total_votos": 1,
    "fecha_apertura": "2026-10-10T00:00:00Z",
    "fecha_cierre": "2026-10-20T00:00:00Z",
    "estado": "ABIERTA",
    "creada_por_id": 1,
}

CASOS_ESQUEMAS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "UsuarioBase": (
        dict(_USUARIO_BASE_VALIDO),
        {**_USUARIO_BASE_VALIDO, "correo": "correo-invalido"},
    ),
    "UsuarioCreate": (
        {
            **_USUARIO_BASE_VALIDO,
            "password": "SecurePassword123!",
            "unidad_solicitada_id": 1,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        },
        {
            **_USUARIO_BASE_VALIDO,
            "password": "123",
            "unidad_solicitada_id": 1,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        },
    ),
    "UsuarioResponse": (
        {**_USUARIO_BASE_VALIDO, "id": 10, "es_activo": True, "rol": "PROPIETARIO"},
        {},
    ),
    "TasaCambioCreate": ({"tasa_usd_ves": "45.5000"}, {"tasa_usd_ves": "0"}),
    "TasaCambioResponse": ({"fecha": "2026-10-12", "tasa_usd_ves": "45.5000"}, {}),
    "ReciboCreate": (
        {"unidad_id": 1, "periodo": "2026-10", "monto_usd": "100.00"},
        {"unidad_id": 1, "periodo": "2026-13", "monto_usd": "100.00"},
    ),
    "ReciboResponse": (
        {
            "id": 1,
            "unidad_id": 1,
            "periodo": "2026-10",
            "monto_usd": "100.00",
            "monto_pagado_usd": "0.00",
            "estado": "PENDIENTE",
            "bloqueado": False,
        },
        {},
    ),
    "PagoReportar": (
        {
            "recibo_id": 1,
            "monto": "50.00",
            "moneda": "USD",
            "metodo_pago": "ZELLE",
            "url_comprobante": "https://cdn.example.com/c.avif",
        },
        {"recibo_id": 1, "monto": "50.00", "moneda": "EUR", "metodo_pago": "ZELLE"},
    ),
    "PagoResponse": (
        {
            "id": 1,
            "recibo_id": 1,
            "usuario_id": 2,
            "monto": "50.00",
            "moneda": "USD",
            "monto_usd": "50.00",
            "tasa_cambio": "45.5000",
            "metodo_pago": "EFECTIVO",
            "numero_referencia": None,
            "estado": "EN_REVISION",
        },
        {},
    ),
    "PagoRechazo": ({"motivo": "Referencia duplicada"}, {"motivo": ""}),
    "EgresoCreate": (
        {
            "periodo": "2026-10",
            "categoria": "LIMPIEZA",
            "descripcion": "Cloro",
            "monto": "25.00",
            "moneda": "USD",
        },
        {
            "periodo": "2026-10",
            "categoria": "",
            "descripcion": "Cloro",
            "monto": "25.00",
            "moneda": "USD",
        },
    ),
    "CierreMensualRequest": ({"periodo": "2026-10"}, {"periodo": "2026-00"}),
    "EstructuraGenerarRequest": (
        {"nombre": "Torre A", "tipo": "TORRE", "identificadores": ["1-A", "1-B"]},
        {"nombre": "Torre A", "tipo": "TORRE", "identificadores": []},
    ),
    "UnidadPublicaResponse": ({"id": 1, "identificador": "1-A", "estructura_id": 1}, {}),
    "UnidadResponse": ({"id": 1, "identificador": "1-A", "estructura_id": 1}, {}),
    "AlicuotaUpdateRequest": (
        {"alicuota": "25.5000", "cuota_fija_usd": None},
        {"alicuota": "100.0001"},
    ),
    "EstructuraGenerarResponse": (
        {
            "estructura_id": 1,
            "nombre": "Torre A",
            "tipo": "TORRE",
            "unidades_creadas": 1,
            "unidades": [{"id": 1, "identificador": "1-A", "estructura_id": 1}],
        },
        {},
    ),
    "UsuarioAsignarRequest": (
        {"unidad_id": 1, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
        {"unidad_id": 1, "tipo_ocupante": "PROPIETARIO", "rol": "ROL_INVALIDO"},
    ),
    "JuntaCargoRequest": (
        {"usuario_id": 1, "cargo": "TESORERO"},
        {"usuario_id": 1, "cargo": "CONSERJE"},
    ),
    "IncidenciaCreate": (
        {"area": "Lobby", "descripcion": "Bombillo quemado"},
        {"area": "", "descripcion": "Bombillo quemado"},
    ),
    "IncidenciaResponse": (
        {
            "id": 1,
            "usuario_creador_id": 2,
            "area": "Lobby",
            "descripcion": "Falla",
            "url_foto": None,
            "estado": "ABIERTO",
            "adhesiones_count": 1,
        },
        {},
    ),
    "PlantillaTareaCreate": (
        {"titulo": "Barrer", "area": "Pasillo", "frecuencia": "DIARIA"},
        {"titulo": "Barrer", "area": "Pasillo", "frecuencia": "ANUAL"},
    ),
    "PlantillaTareaResponse": (
        {"id": 1, "titulo": "Barrer", "area": "Pasillo", "frecuencia": "DIARIA", "activa": True},
        {},
    ),
    "TareaDiariaCreate": (
        {"titulo": "Revisar bomba", "area": "Sótano"},
        {"titulo": "", "area": "Sótano"},
    ),
    "TareaCompletarRequest": (
        {"url_evidencia": "/media/tareas/1.avif"},
        {"url_evidencia": "javascript:alert(1)"},
    ),
    "TareaDiariaResponse": (
        {
            "id": 1,
            "plantilla_id": None,
            "incidencia_id": None,
            "titulo": "Limpiar",
            "area": "Lobby",
            "fecha": "2026-10-12",
            "completada": False,
            "url_evidencia": None,
        },
        {},
    ),
    "FotoVoceroCreate": (
        {
            "periodo": "2026-10",
            "area": "Jardín",
            "comentario": "Poda completa",
            "url_foto": "https://cdn.example.com/j.avif",
        },
        {
            "periodo": "2026-10",
            "area": "Jardín",
            "comentario": "Poda",
            "url_foto": "file:///etc/passwd",
        },
    ),
    "FotoVoceroResponse": (
        {
            "id": 1,
            "usuario_id": 4,
            "periodo": "2026-10",
            "area": "Jardín",
            "comentario": "Poda",
            "url_foto": "/media/1.avif",
        },
        {},
    ),
    "GaleriaVoceroResponse": (
        {"periodo": "2026-10", "fotos_usadas_mes": 0, "limite_mensual": 30, "fotos": []},
        {},
    ),
    "BitacoraActaCreate": (
        {"fecha": "2026-10-12", "hora": "19:00", "ubicacion": "Salón", "contenido": "Acuerdos"},
        {"fecha": "fecha-invalida", "hora": "19:00", "ubicacion": "Salón", "contenido": "Acta"},
    ),
    "BitacoraActaResponse": (
        {
            "id": 1,
            "fecha": "2026-10-12",
            "hora": "19:00",
            "ubicacion": "Salón",
            "contenido": "Acta",
            "autor_id": 3,
        },
        {},
    ),
    "ComunicadoCreate": (
        {
            "titulo": "Aviso",
            "contenido": "Fumigación programada",
            "enlace_externo": "https://example.com/aviso",
        },
        {
            "titulo": "Aviso",
            "contenido": "Fumigación",
            "enlace_externo": "javascript:alert(1)",
        },
    ),
    "ComunicadoResponse": (
        {"id": 1, "titulo": "Aviso", "contenido": "Texto", "enlace_externo": None, "activo": True},
        {},
    ),
    "FondoCondominioCreate": (
        {"nombre": "Fondo Reserva", "tipo": "RESERVA_LEGAL", "porcentaje_recargo": "10.00"},
        {"nombre": "AB", "porcentaje_recargo": "10.00"},
    ),
    "FondoCondominioResponse": (
        {
            "id": 1,
            "nombre": "Fondo Reserva",
            "tipo": "RESERVA_LEGAL",
            "porcentaje_recargo": "10.00",
            "saldo_actual_usd": "500.00",
            "es_activo": True,
        },
        {},
    ),
    "FacturarPeriodoRequest": (
        {"periodo": "2026-10", "modalidad": "ALICUOTA"},
        {"periodo": "2026-10", "modalidad": "ARBITRARIA"},
    ),
    "ReciboItemResponse": (
        {"id": 1, "recibo_id": 1, "tipo_item": "GASTO_COMUN", "descripcion": "Cuota", "monto_usd": "50.00"},
        {},
    ),
    "ReciboDesgloseResponse": (
        {
            "recibo_id": 1,
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "alicuota_aplicada": "60.0000",
            "periodo": "2026-10",
            "monto_usd": "100.00",
            "monto_pagado_usd": "0.00",
            "saldo_pendiente_usd": "100.00",
            "credito_descontado_usd": "0.00",
            "estado": "PENDIENTE",
            "bloqueado": False,
            "items": [],
        },
        {},
    ),
    "FacturarPeriodoResponse": (
        {
            "periodo": "2026-10",
            "modalidad": "ALICUOTA",
            "recibos_emitidos": 2,
            "total_egresos_comunes_usd": "100.00",
            "recargo_fondo_reserva_usd": "10.00",
            "cuota_extraordinaria_total_usd": "0.00",
            "total_facturado_bruto_usd": "110.00",
            "total_credito_descontado_usd": "0.00",
            "total_facturado_neto_usd": "110.00",
            "superavit_conciliado_fondo_usd": "0.00",
        },
        {},
    ),
    "CertificadoSolvenciaResponse": (
        {
            "id": 1,
            "jti": "jti-1",
            "folio": "SOLV-001",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "emitido_por_id": 2,
            "fecha_emision": "2026-10-12T10:00:00Z",
            "fecha_vencimiento": "2026-11-12",
            "deuda_verificada_usd": "0.00",
            "firma_hmac": "abc",
            "qr_token": "tok",
        },
        {},
    ),
    "VerificarSolvenciaResponse": (
        {
            "valido": True,
            "folio": "SOLV-001",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "fecha_vencimiento": "2026-11-12",
            "vigente": True,
            "deuda_verificada_usd": "0.00",
            "firma_hmac": "abc",
        },
        {},
    ),
    "OpcionConsultaCreate": (
        {"etiqueta": "Sí, aprobar", "es_opcion_aprobatoria": True},
        {"etiqueta": "X"},
    ),
    "ConsultaCreate": (
        {
            "titulo": "Impermeabilización Techo",
            "descripcion_legal": "Consulta escrita Art. 23 LPH para techo.",
            "fecha_cierre": "2026-11-01T23:59:00Z",
            "opciones": [
                {"etiqueta": "Sí", "es_opcion_aprobatoria": True},
                {"etiqueta": "No", "es_opcion_aprobatoria": False},
            ],
        },
        {
            "titulo": "Ab",
            "descripcion_legal": "Corto",
            "fecha_cierre": "2026-11-01T23:59:00Z",
            "opciones": [{"etiqueta": "Sí"}],
        },
    ),
    "OpcionConsultaResultadoResponse": (
        {"id": 1, "etiqueta": "Sí", "es_opcion_aprobatoria": True},
        {},
    ),
    "VotoReciboResumenResponse": (
        {
            "voto_id": 1,
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "opcion_id": 1,
            "opcion_etiqueta": "Sí",
            "alicuota_capturada": "60.0000",
            "fecha_voto": "2026-10-12T10:00:00Z",
            "firma_hmac": "abc",
        },
        {},
    ),
    "ConsultaResumenResponse": (dict(_CONSULTA_RESUMEN_VALIDA), {}),
    "ConsultaDetalleResponse": ({**_CONSULTA_RESUMEN_VALIDA, "opciones": []}, {}),
    "VotarConsultaRequest": ({"unidad_id": 1, "opcion_id": 2}, {"unidad_id": 0, "opcion_id": 2}),
    "ReciboVotoResponse": (
        {
            "voto_id": 1,
            "consulta_id": 1,
            "titulo_consulta": "T",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "usuario_id": 2,
            "opcion_id": 1,
            "opcion_etiqueta": "Sí",
            "alicuota_capturada": "60.0000",
            "participacion_total_alicuota": "60.0000",
            "quorum_minimo_alicuota": "66.6667",
            "fecha_voto": "2026-10-12T10:00:00Z",
            "ip_hash": "h1",
            "firma_hmac": "h2",
            "mensaje_verificacion": "OK",
        },
        {},
    ),
    "CerrarConsultaResponse": (
        {
            "consulta_id": 1,
            "titulo": "T",
            "estado": "CERRADA_APROBADA",
            "regla_quorum": "DOS_TERCIOS",
            "quorum_minimo_alicuota": "66.6667",
            "participacion_alicuota": "100.0000",
            "alicuota_aprobatoria": "100.0000",
            "total_votos": 2,
            "acta_bitacora_id": 1,
            "hash_global_escrutinio": "h3",
        },
        {},
    ),
    "PaseVisitaCreate": (
        {"unidad_id": 1, "nombre_visitante": "Juan Visita", "cedula_visitante": "V-1234567"},
        {"unidad_id": 1, "nombre_visitante": "Jo", "cedula_visitante": "V-1"},
    ),
    "PaseVisitaResponse": (
        {
            "id": 1,
            "jti": "j1",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "creado_por_id": 2,
            "nombre_visitante": "Juan",
            "cedula_visitante": "V-12345",
            "modalidad": "UNICO_USO",
            "valido_desde": "2026-10-12T08:00:00Z",
            "valido_hasta": "2026-10-13T08:00:00Z",
            "estado": "ACTIVO",
            "firma_hmac": "sig",
            "qr_token": "qr",
        },
        {},
    ),
    "VerificarPaseQRRequest": ({"qr_token": "qr_token_valido_123456"}, {"qr_token": "corto"}),
    "VerificarPaseQRResponse": (
        {
            "autorizado": True,
            "pase_id": 1,
            "jti": "j1",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "nombre_visitante": "Juan",
            "cedula_visitante": "V-12345",
            "modalidad": "UNICO_USO",
            "estado": "USADO",
            "usado_en": "2026-10-12T10:00:00Z",
            "verificado_por_id": 5,
            "mensaje": "Acceso autorizado",
        },
        {},
    ),
    "PaqueteCreate": (
        {"unidad_id": 1, "empresa_envio": "MRW", "descripcion": "Sobre sellado"},
        {"unidad_id": 1, "empresa_envio": "X", "descripcion": "Ok"},
    ),
    "PaqueteResponse": (
        {
            "id": 1,
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "recibido_por_id": 5,
            "empresa_envio": "MRW",
            "descripcion": "Sobre",
            "estado": "EN_GARITA",
            "fecha_recepcion": "2026-10-12T10:00:00Z",
        },
        {},
    ),
    "AreaSocialCreate": (
        {
            "nombre": "Parrillera",
            "aforo_maximo": 30,
            "costo_uso_usd": "20.00",
            "deposito_garantia_usd": "50.00",
            "requiere_solvencia_estricta": True,
        },
        {"nombre": "Parrillera", "aforo_maximo": 501},
    ),
    "AreaSocialResponse": (
        {
            "id": 1,
            "nombre": "Parrillera",
            "aforo_maximo": 30,
            "costo_uso_usd": "20.00",
            "deposito_garantia_usd": "50.00",
            "requiere_solvencia_estricta": True,
            "es_activa": True,
        },
        {},
    ),
    "ReservaAreaCreate": (
        {
            "area_id": 1,
            "unidad_id": 1,
            "fecha_evento": "2026-10-25",
            "motivo_evento": "Cumpleaños infantil",
        },
        {
            "area_id": 1,
            "unidad_id": 1,
            "fecha_evento": "2026-10-25",
            "motivo_evento": "ABC",
        },
    ),
    "ReservaInspeccionarRequest": (
        {"estado": "FINALIZADA_SIN_DANOS", "observaciones_inspeccion": "Área entregada limpia."},
        {"estado": "INVALIDO", "observaciones_inspeccion": "OK"},
    ),
    "ReservaAreaResponse": (
        {
            "id": 1,
            "area_id": 1,
            "nombre_area": "Parrillera",
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "solicitante_id": 2,
            "fecha_evento": "2026-10-25",
            "motivo_evento": "Reunión",
            "estado": "CONFIRMADA",
            "creado_en": "2026-10-12T10:00:00Z",
        },
        {},
    ),
    "HealthResponse": ({"status": "ok"}, {}),
    "AuthSessionResponse": ({"message": "Login exitoso", "rol": "PROPIETARIO", "csrf_token": "tok"}, {}),
    "LogoutResponse": ({"message": "Sesión cerrada"}, {}),
    "AuthMeResponse": (
        {
            "id": 1,
            "nombre": "Ana",
            "cedula": "V-1",
            "correo": "ana@example.com",
            "telefono": "0414",
            "es_activo": True,
            "rol": "PROPIETARIO",
        },
        {},
    ),
    "EgresoCreatedResponse": ({"id": 1, "monto_usd": "100.00"}, {}),
    "EstadoCobranzaItemResponse": (
        {
            "recibo_id": 1,
            "unidad_id": 1,
            "periodo": "2026-10",
            "monto_usd": "100.00",
            "estado": "PENDIENTE",
            "saldo_usd": "100.00",
        },
        {},
    ),
    "ResumenFinancieroResponse": (
        {
            "deuda_total_usd": "100.00",
            "total_egresos_usd": "50.00",
            "gastos_por_categoria": {"LIMPIEZA": "50.00"},
            "estado_cobranza": [],
        },
        {},
    ),
    "CierreMensualResponse": ({"periodo": "2026-10", "estado": "CERRADO"}, {}),
    "GenerarTareasDiariasResponse": ({"tareas_generadas": 3}, {}),
    "EvidenciaUploadResponse": (
        {
            "url": "/media/1.avif",
            "mime_origen": "image/png",
            "formato_destino": "image/avif",
            "bytes_recibidos": 1024,
            "estado": "PROCESADA",
        },
        {},
    ),
    "LoginData": (
        {"correo": "ana@example.com", "password": "Password123!"},
        {"correo": "ana@example.com", "password": "123"},
    ),
    "ForgotPasswordRequest": (
        {"correo": "ana@example.com"},
        {"correo": "no-es-correo"},
    ),
    "ResetPasswordRequest": (
        {"token": "dummy-reset-token-123456", "nueva_password": "ClaveSeguraNueva123!"},
        {"token": "corto", "nueva_password": "123"},
    ),
    "ChangePasswordRequest": (
        {"password_actual": "ClaveSeguraActual123!", "nueva_password": "ClaveSeguraNueva123!"},
        {"password_actual": "123", "nueva_password": "123"},
    ),
    "TemporalPasswordResetRequest": (
        {"password_temporal": "ClaveSeguraTemporal123!"},
        {"password_temporal": "123"},
    ),
    "UnidadActivaUpdateRequest": (
        {"unidad_id": 1},
        {"unidad_id": 0},
    ),
    "UnidadOcupadaResumen": (
        {"id": 1, "identificador": "1-A", "tipo": "PROPIETARIO", "alicuota": "5.0000"},
        {"id": 1, "identificador": "1-A", "tipo": "PROPIETARIO", "extra_campo": True},
    ),
    "MensajeResponse": ({"mensaje": "Operación completada."}, {}),
    "ChangePasswordResponse": ({"mensaje": "Contraseña actualizada.", "debe_cambiar_password": False}, {}),
    "TemporalPasswordResetResponse": (
        {"usuario_id": 2, "debe_cambiar_password": True, "mensaje": "Temporal asignada."},
        {},
    ),
    "PuestoEstacionamientoCreate": (
        {
            "codigo": "E-01",
            "ubicacion": "Sótano 1",
            "tipo": "TECHADO",
            "unidad_id": 1,
            "alicuota_adicional": "0.5000",
            "tarifa_fija_usd": "10.00",
            "activo": True,
        },
        {"codigo": "   ", "ubicacion": "Sótano 1"},
    ),
    "PuestoEstacionamientoUpdate": (
        {"codigo": "E-01B", "unidad_id": None, "tarifa_fija_usd": None},
        {"codigo": None, "ubicacion": "Sótano 1"},
    ),
    "PuestoEstacionamientoResponse": (
        {
            "id": 1,
            "condominio_id": 1,
            "unidad_id": 1,
            "identificador_unidad": "1-A",
            "codigo": "E-01",
            "ubicacion": "Sótano 1",
            "tipo": "TECHADO",
            "alicuota_adicional": "0.5000",
            "tarifa_fija_usd": "10.00",
            "activo": True,
        },
        {},
    ),
    "MaleteroCreate": (
        {
            "codigo": "M-01",
            "ubicacion": "Nivel PB",
            "unidad_id": 1,
            "alicuota_adicional": "0.2500",
            "tarifa_fija_usd": "5.00",
            "activo": True,
        },
        {"codigo": "", "ubicacion": "Nivel PB"},
    ),
    "MaleteroUpdate": (
        {"ubicacion": "Nivel Mezanina", "unidad_id": None, "tarifa_fija_usd": None},
        {"activo": None},
    ),
    "MaleteroResponse": (
        {
            "id": 1,
            "condominio_id": 1,
            "unidad_id": None,
            "identificador_unidad": None,
            "codigo": "M-01",
            "ubicacion": "Nivel PB",
            "alicuota_adicional": "0.0000",
            "tarifa_fija_usd": None,
            "activo": True,
        },
        {},
    ),
    "ComplementosEstructuraResponse": (
        {"puestos_estacionamiento": [], "maleteros": []},
        {},
    ),
    "ComplementoEliminadoResponse": (
        {"deleted": True, "id": 1, "mensaje": "Eliminado correctamente."},
        {},
    ),
    "ComplementoFinancieroResumen": (
        {
            "id": 1,
            "codigo": "E-01",
            "ubicacion": "Sótano 1",
            "tipo": "TECHADO",
            "alicuota_adicional": "0.5000",
            "tarifa_fija_usd": "10.00",
        },
        {},
    ),
    "ReenvioPdfResponse": (
        {"mensaje": "Recibo PDF encolado para envío por correo SMTP.", "estado": "ENCOLADO"},
        {"mensaje": "Recibo PDF encolado", "estado": "OTRO"},
    ),
    "UiEventoDiagnosticoRequest": (
        {
            "timestamp": "2026-11-28T12:00:00Z",
            "categoria": "HTTP_ERROR",
            "mensaje": "HTTP 500 en /api/finanzas/resumen",
            "ruta": "/dashboard",
            "status_code": 500,
            "url": "/api/finanzas/resumen",
            "latencia_ms": 12.5,
        },
        {"timestamp": "", "mensaje": ""},
    ),
    "UiEventoDiagnosticoResponse": (
        {"registrado": True, "total_en_buffer": 3},
        {"registrado": "invalido"},
    ),
    "ComponenteSaludResponse": (
        {
            "componente": "api",
            "nombre": "API FastAPI",
            "estado": "healthy",
            "detectado": True,
            "latencia_ms": 0.5,
            "detalle": "OK",
            "lineas_disponibles": 120,
        },
        {"componente": "api", "nombre": "API", "estado": "OTRO", "detectado": True, "detalle": "x"},
    ),
    "DiagnosticoResumenResponse": (
        {
            "estado_general": "HEALTHY",
            "version": "1.3.1",
            "entorno": "production",
            "condominio_id": 1,
            "generado_en": "2026-11-28T12:00:00Z",
            "limite_lineas": 500,
            "componentes": [],
            "conteo_lineas_api": 10,
            "conteo_lineas_worker": 5,
            "conteo_eventos_frontend": 2,
            "logs_api_recientes": [],
            "logs_worker_recientes": [],
            "eventos_frontend_recientes": [],
        },
        {"estado_general": "INVALIDO"},
    ),
    "DiagnosticoPaqueteRequest": (
        {
            "formato": "zip",
            "limite_lineas": 500,
            "notas_operador": "Prueba de diagnóstico",
            "eventos_frontend": [],
        },
        {"formato": "rar", "limite_lineas": 10},
    ),
    "DiagnosticoPaqueteResponse": (
        {
            "filename": "condominio-soporte-diagnostico-20261128-120000.zip",
            "formato": "zip",
            "content_type": "application/zip",
            "tamano_bytes": 1024,
            "secretos_redactados": 2,
            "archivos_incluidos": ["metadata.json"],
            "generado_en": "2026-11-28T12:00:00Z",
            "paquete_base64": "UEsDBAoAAAAA",
        },
        {"filename": "x.zip", "formato": "rar"},
    ),
    "EstructuraCoordenadasUpdateRequest": (
        {"latitud": "10.480600", "longitud": "-66.903600"},
        {"latitud": "10.480600", "longitud": None},
    ),
    "EstructuraResumenResponse": (
        {
            "id": 1,
            "nombre": "Torre A",
            "tipo": "TORRE",
            "latitud": "10.480600",
            "longitud": "-66.903600",
            "total_unidades": 12,
        },
        {"id": "no-int"},
    ),
    "FuncionesActivasSchema": (
        {"paqueteria_garita": True, "incidencias": False},
        {"paqueteria_garita": "si"},
    ),
    "ConfiguracionCondominioUpdateRequest": (
        {
            "funciones": {"paqueteria_garita": True, "areas_sociales": False},
            "timeout_inactividad_admin_min": 15,
            "timeout_inactividad_residente_min": 30,
            "exigir_2fa_privilegiados": False,
        },
        {
            "funciones": {},
            "timeout_inactividad_admin_min": 2,
            "timeout_inactividad_residente_min": 30,
            "exigir_2fa_privilegiados": False,
        },
    ),
    "ConfiguracionCondominioResponse": (
        {
            "condominio_id": 1,
            "funciones": {},
            "timeout_inactividad_admin_min": 15,
            "timeout_inactividad_residente_min": 30,
            "exigir_2fa_privilegiados": False,
            "actualizado_en": "2026-11-28T12:00:00Z",
        },
        {"condominio_id": "x"},
    ),
    "UsuarioDirectoCreateRequest": (
        {
            "nombre": "Ana Vecina",
            "cedula": "V-12345678",
            "correo": "ana.directa@example.com",
            "telefono": "+584141234567",
            "rol": "PROPIETARIO",
            "unidad_id": 1,
            "tipo_ocupante": "PROPIETARIO",
            "puede_votar_asamblea": True,
            "password_temporal": "ClaveSeguraTemp123!",
        },
        {
            "nombre": "A",
            "cedula": "V-1",
            "correo": "bad",
            "telefono": "1",
            "rol": "ADMINISTRADOR",
        },
    ),
    "UsuarioDirectoCreateResponse": (
        {
            "id": 10,
            "nombre": "Ana Vecina",
            "cedula": "V-12345678",
            "correo": "ana.directa@example.com",
            "telefono": "+584141234567",
            "es_activo": True,
            "rol": "PROPIETARIO",
            "debe_cambiar_password": True,
            "unidad_activa_id": 1,
            "password_temporal_generada": "ClaveTemp123!",
        },
        {"id": "bad"},
    ),
    "ResultadoFilaUsuarioCsv": (
        {
            "fila": 2,
            "identificador": "ana@example.com",
            "estado": "CREADO",
            "detalle": "OK",
            "usuario_id": 10,
            "password_temporal_generada": "ClaveTemp123!",
        },
        {"fila": 2, "identificador": "a", "estado": "OTRO", "detalle": "x"},
    ),
    "ImportacionUsuariosCsvResponse": (
        {"total_filas": 1, "creados": 1, "errores": 0, "resultados": []},
        {"total_filas": "bad"},
    ),
    "ResultadoFilaUnidadCsv": (
        {"fila": 2, "identificador": "A-101", "estado": "CREADO", "detalle": "OK"},
        {"fila": 2, "identificador": "A-101", "estado": "INVALIDO", "detalle": "x"},
    ),
    "ImportacionUnidadesCsvResponse": (
        {
            "total_filas": 1,
            "creados": 1,
            "actualizados": 0,
            "omitidos": 0,
            "errores": 0,
            "estacionamientos_creados": 2,
            "maleteros_creados": 1,
            "resultados": [],
        },
        {"total_filas": "bad"},
    ),
    "Login2faRequest": (
        {"challenge_id": "a" * 32, "codigo": "123456"},
        {"challenge_id": "short", "codigo": "12"},
    ),
    "PerfilUpdateRequest": (
        {"telefono": "+584121234567"},
        {"telefono": "123"},
    ),
    "PasswordVoluntarioRequest": (
        {"password_actual": "ClaveActual123!", "nueva_password": "ClaveNueva123!", "totp_code": "123456"},
        {"password_actual": "123", "nueva_password": "456"},
    ),
    "CambioCorreoRequest": (
        {
            "nuevo_correo": "nuevo@example.com",
            "password_actual": "ClaveActual123!",
            "totp_code": "123456",
        },
        {"nuevo_correo": "mal-correo", "password_actual": "123"},
    ),
    "CambioCorreoConfirmarRequest": (
        {"codigo": "123456"},
        {"codigo": "12"},
    ),
    "CambioCorreoResponse": (
        {"estado": "ACTUALIZADO", "correo": "nuevo@example.com", "mensaje": "OK"},
        {"estado": "OTRO", "correo": "x", "mensaje": "y"},
    ),
    "TotpIniciarRequest": (
        {"password_actual": "ClaveActual123!"},
        {"password_actual": "123"},
    ),
    "TotpSetupStartResponse": (
        {
            "secret_manual": "FAKEBASE32MOCK77",
            "otpauth_uri": "otpauth://totp/Condominio:u@e.com?secret=FAKEBASE32MOCK77",
            "expira_en_segundos": 600,
        },
        {"secret_manual": 123},
    ),
    "TotpConfirmarRequest": (
        {"codigo": "123456"},
        {"codigo": "12"},
    ),
    "TotpSetupConfirmResponse": (
        {"totp_enabled": True, "codigos_recuperacion": ["ABCD-1234"], "mensaje": "OK"},
        {"totp_enabled": "bad"},
    ),
    "TotpDesactivarRequest": (
        {"password_actual": "ClaveActual123!", "codigo": "123456"},
        {"password_actual": "123", "codigo": "1"},
    ),
    "AdminReset2faRequest": (
        {"password_actual": "ClaveActual123!", "totp_code": "123456"},
        {"password_actual": "123"},
    ),
    "KeepaliveResponse": (
        {"activo": True, "timeout_inactividad_min": 30, "expira_en_segundos": 1800},
        {"activo": "bad"},
    ),
}


def test_todos_los_esquemas_descubiertos_tienen_contrato() -> None:
    """Verifica por introspección que los >= 71 esquemas públicos tienen cobertura declarada."""
    descubiertos = _descubrir_esquemas_publicos()
    assert len(descubiertos) >= 71
    assert set(descubiertos.keys()) == set(CASOS_ESQUEMAS.keys())


@pytest.mark.parametrize("nombre_esquema", sorted(CASOS_ESQUEMAS.keys()))
def test_esquema_construccion_y_validacion_invalida(nombre_esquema: str) -> None:
    """Valida construcción válida y rechazo ValidationError para cada esquema Pydantic."""
    descubiertos = _descubrir_esquemas_publicos()
    cls = descubiertos[nombre_esquema]
    payload_valido, payload_invalido = CASOS_ESQUEMAS[nombre_esquema]

    instancia = cls.model_validate(payload_valido)
    assert isinstance(instancia, cls)

    with pytest.raises(ValidationError):
        cls.model_validate(payload_invalido)


def test_validadores_personalizados_enteros_urls_y_normalizacion() -> None:
    """Cubre validadores de EnteroEstricto, enlace externo, normalización ORM y zona horaria."""
    recibo = ReciboCreate.model_validate({"unidad_id": 5.0, "periodo": "2026-10", "monto_usd": "10.00"})
    assert recibo.unidad_id == 5

    for valor_invalido in (5.5, True, "5"):
        with pytest.raises(ValidationError):
            ReciboCreate.model_validate({"unidad_id": valor_invalido, "periodo": "2026-10", "monto_usd": "10.00"})

    comunicado_vacio = ComunicadoCreate.model_validate(
        {"titulo": "Aviso", "contenido": "Contenido", "enlace_externo": "   "}
    )
    assert comunicado_vacio.enlace_externo is None

    for enlace_malo in ("javascript:alert(1)", "//evil.com/x", "/relativo", "https://a.com\n"):
        with pytest.raises(ValidationError):
            ComunicadoCreate.model_validate(
                {"titulo": "Aviso", "contenido": "Contenido", "enlace_externo": enlace_malo}
            )

    unidad_orm = UnidadResponse.model_validate(
        SimpleNamespace(
            id=1,
            identificador="1-A",
            estructura_id=1,
            alicuota=None,
            cuota_fija_usd=None,
            credito_disponible_usd=None,
        )
    )
    assert unidad_orm.alicuota == Decimal("0.0000")
    assert unidad_orm.credito_disponible_usd == Decimal("0.00")

    pase = PaseVisitaCreate.model_validate(
        {
            "unidad_id": 1,
            "nombre_visitante": "Visitante Prueba",
            "cedula_visitante": "V-1234567",
            "valido_desde": datetime(2026, 10, 12, 8, 0),
        }
    )
    assert pase.valido_desde is not None
    assert pase.valido_desde.tzinfo == UTC


def test_esquemas_estacionamiento_y_maletero_validaciones_estrictas() -> None:
    """Valida stripping, rechazo NaN/Inf/negativos/>100, extra=forbid y nulos explícitos en Update."""
    puesto = PuestoEstacionamientoCreate.model_validate(
        {
            "codigo": "  E-12  ",
            "ubicacion": "  Sótano 2  ",
            "tipo": "  DOBLE  ",
            "alicuota_adicional": "1.2500",
            "tarifa_fija_usd": "15.50",
        }
    )
    assert puesto.codigo == "E-12"
    assert puesto.ubicacion == "Sótano 2"
    assert puesto.tipo == "DOBLE"

    for payload_invalido in (
        {"codigo": "   ", "ubicacion": "Sótano 1"},
        {"codigo": "E-1", "ubicacion": "   "},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "tipo": "   "},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "alicuota_adicional": "100.0001"},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "alicuota_adicional": "-0.0001"},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "alicuota_adicional": "NaN"},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "tarifa_fija_usd": "-1.00"},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "tarifa_fija_usd": "Infinity"},
        {"codigo": "E-1", "ubicacion": "Sótano 1", "extra": 123},
    ):
        with pytest.raises(ValidationError):
            PuestoEstacionamientoCreate.model_validate(payload_invalido)

    for campo_no_nulo in ("codigo", "ubicacion", "tipo", "alicuota_adicional", "activo"):
        with pytest.raises(ValidationError):
            PuestoEstacionamientoUpdate.model_validate({campo_no_nulo: None})

    update_unlink = PuestoEstacionamientoUpdate.model_validate({"unidad_id": None, "tarifa_fija_usd": None})
    assert "unidad_id" in update_unlink.model_fields_set
    assert update_unlink.unidad_id is None
    assert "tarifa_fija_usd" in update_unlink.model_fields_set
    assert update_unlink.tarifa_fija_usd is None

    for campo_no_nulo in ("codigo", "ubicacion", "alicuota_adicional", "activo"):
        with pytest.raises(ValidationError):
            MaleteroUpdate.model_validate({campo_no_nulo: None})

    with pytest.raises(ValidationError):
        MaleteroCreate.model_validate({"codigo": "M-1", "ubicacion": "PB", "tipo": "TECHADO"})

    maletero_orm = SimpleNamespace(
        id=7,
        condominio_id=1,
        unidad_id=2,
        codigo="M-07",
        ubicacion="PB",
        alicuota_adicional=Decimal("0.1000"),
        tarifa_fija_usd=Decimal("4.00"),
        activo=True,
        created_at=None,
    )
    mal_resp = MaleteroResponse.model_validate(maletero_orm)
    assert mal_resp.codigo == "M-07"
    resumen = ComplementoFinancieroResumen.model_validate(maletero_orm)
    assert resumen.tipo is None
    assert resumen.tarifa_fija_usd == Decimal("4.00")


def test_schemas_validators_exhaustivo_anti_mutacion() -> None:
    """Cubre todas las reglas Anti-XSS/LFI, coerciones, mensajes exactos e inmutabilidad de schemas_validators."""
    from dataclasses import FrozenInstanceError

    from src import schemas_validators as sv

    assert sv._ESQUEMAS_URL_PROHIBIDOS == ("javascript:", "data:", "vbscript:", "file:")
    assert sv._PREFIJOS_URL_RELATIVA_PROHIBIDOS == ("//", "/\\")
    with pytest.raises(FrozenInstanceError):
        sv._REGLAS_URL_EVIDENCIA.msg_control = "mutado"  # type: ignore[misc]

    assert sv._coercer_entero_json_exacto(7.0) == 7
    assert sv._coercer_entero_json_exacto(7.5) == 7.5
    assert sv._coercer_entero_json_exacto(float("inf")) == float("inf")
    assert sv._coercer_entero_json_exacto("7") == "7"
    assert sv._limpiar_texto_complemento("  E-1  ") == "E-1"
    assert sv._limpiar_texto_complemento(42) == 42

    assert sv._validar_correo("ok@example.com") == "ok@example.com"
    with pytest.raises(ValueError, match="correo electrónico inválido:"):
        sv._validar_correo("invalido")

    # _validar_url_opcional con None, vacío, válido y todos los rechazos de _REGLAS_ENLACE_EXTERNO
    assert sv._validar_url_opcional(None, sv._REGLAS_ENLACE_EXTERNO) is None
    assert sv._validar_url_opcional("   ", sv._REGLAS_ENLACE_EXTERNO) is None
    assert sv._validar_url_opcional("  https://condominio.test/a  ", sv._REGLAS_ENLACE_EXTERNO) == (
        "https://condominio.test/a"
    )
    assert sv._validar_url_opcional("http://condominio.test/b", sv._REGLAS_ENLACE_EXTERNO) == (
        "http://condominio.test/b"
    )
    with pytest.raises(ValueError, match=r"^El enlace externo contiene caracteres de control no permitidos\.$"):
        sv._validar_url_opcional("https://ok.test/\x00", sv._REGLAS_ENLACE_EXTERNO)
    for bad_rel in ("//evil.test", "/\\evil.test"):
        with pytest.raises(ValueError, match=r"^Enlace externo peligroso rechazado por seguridad \(Anti-XSS\)\.$"):
            sv._validar_url_opcional(bad_rel, sv._REGLAS_ENLACE_EXTERNO)
    for bad_scheme in ("JavaScript:alert(1)", "DATA:text/html,x", "vbscript:msgbox(1)", "FILE:///etc/passwd"):
        with pytest.raises(ValueError, match=r"^Enlace externo peligroso rechazado por seguridad \(Anti-XSS\)\.$"):
            sv._validar_url_opcional(bad_scheme, sv._REGLAS_ENLACE_EXTERNO)
    with pytest.raises(ValueError, match=r"^El enlace externo debe iniciar con https:// o http://\.$"):
        sv._validar_url_opcional("ftp://host/file", sv._REGLAS_ENLACE_EXTERNO)

    # _validar_url_evidencia_segura con todos los prefijos permitidos y mensajes exactos
    for valid_ev in ("https://cdn.test/a.avif", "http://cdn.test/b.avif", "s3://bucket/c.avif", "/media/d.avif"):
        assert sv._validar_url_evidencia_segura(f" {valid_ev} ") == valid_ev
    with pytest.raises(ValueError, match=r"^La URL contiene caracteres de control no permitidos\.$"):
        sv._validar_url_evidencia_segura("https://cdn.test/a\r\n")
    with pytest.raises(ValueError, match=r"^La URL de evidencia no puede estar vacía\.$"):
        sv._validar_url_evidencia_segura("   ")
    for bad_rel in ("//evil.test/x", "/\\evil.test/x"):
        with pytest.raises(ValueError, match=r"^URL relativa al protocolo \('//'\) no permitida por seguridad\.$"):
            sv._validar_url_evidencia_segura(bad_rel)
    for bad_scheme in ("javascript:alert(1)", "data:image/png;base64,a", "vbscript:x", "file:///etc/hosts"):
        with pytest.raises(ValueError, match=r"^Esquema de URL no permitido por seguridad \(Anti-XSS/LFI\)\.$"):
            sv._validar_url_evidencia_segura(bad_scheme)
    with pytest.raises(
        ValueError,
        match=r"^La URL de evidencia debe iniciar con https://, http://, s3:// o ruta relativa '/'\.$",
    ):
        sv._validar_url_evidencia_segura("ftp://cdn.test/a.avif")

    # _validar_nulos_update_complemento mensaje exacto
    m_none = PuestoEstacionamientoUpdate.model_construct(
        codigo=None,
        _fields_set={"codigo"},
    )
    with pytest.raises(ValueError, match=r"^El campo codigo no admite valor nulo\.$"):
        sv._validar_nulos_update_complemento(m_none, ("codigo",))

    # _normalizar_tipo_estructura, _normalizar_coordenada y _validar_pareja_coordenadas (Hito 28)
    assert sv._normalizar_tipo_estructura("  edificio ") == "TORRE"
    assert sv._normalizar_tipo_estructura(" bloque ") == "BLOQUE"
    assert sv._normalizar_tipo_estructura(123) == 123

    assert sv._normalizar_coordenada(None) is None
    assert sv._normalizar_coordenada("   ") is None
    assert sv._normalizar_coordenada(" 10.4806126 ") == Decimal("10.480613")
    assert sv._normalizar_coordenada(-66.9036) == Decimal("-66.903600")
    assert sv._normalizar_coordenada(10) == Decimal("10.000000")
    assert sv._normalizar_coordenada(Decimal("10.1234564")) == Decimal("10.123456")
    assert sv._normalizar_latitud("90") == Decimal("90.000000")
    assert sv._normalizar_latitud("-90") == Decimal("-90.000000")
    assert sv._normalizar_longitud("180") == Decimal("180.000000")
    assert sv._normalizar_longitud("-180") == Decimal("-180.000000")

    for bad_coord in (True, False, "abc", [1], {"a": 1}, "1e30", 1e30):
        with pytest.raises(ValueError, match=r"^Coordenada geográfica inválida\.$"):
            sv._normalizar_coordenada(bad_coord)
    for non_finite in (float("nan"), float("inf"), Decimal("NaN"), Decimal("-Infinity")):
        with pytest.raises(ValueError, match=r"^La coordenada geográfica debe ser un número finito\.$"):
            sv._normalizar_coordenada(non_finite)
    for bad_lat in ("90.0000004", "-90.0000004", "1e30"):
        with pytest.raises(ValueError, match=r"^La coordenada geográfica debe estar entre -90 y 90\.$"):
            sv._normalizar_latitud(bad_lat)
    for bad_lng in ("180.0000004", "-180.0000004", "1e30"):
        with pytest.raises(ValueError, match=r"^La coordenada geográfica debe estar entre -180 y 180\.$"):
            sv._normalizar_longitud(bad_lng)

    sv._validar_pareja_coordenadas(None, None)
    sv._validar_pareja_coordenadas(Decimal("10.000000"), Decimal("-66.000000"))
    with pytest.raises(ValueError, match=r"^Debe indicar tanto latitud como longitud, o dejar ambas vacías\.$"):
        sv._validar_pareja_coordenadas(Decimal("10.000000"), None)
    with pytest.raises(ValueError, match=r"^Debe indicar tanto latitud como longitud, o dejar ambas vacías\.$"):
        sv._validar_pareja_coordenadas(None, Decimal("-66.000000"))


def test_esquemas_diagnostico_rechazan_booleanos_y_cadenas_numericas() -> None:
    """Rechaza bool y str en campos numéricos estrictos de diagnóstico (cumplimiento Schemathesis ST201)."""
    from pydantic import ValidationError

    from src.schemas import DiagnosticoPaqueteRequest, UiEventoDiagnosticoRequest

    # Acepta int JSON en FlotanteEstricto (0 y 42 son JSON number válidos)
    ok_ev = UiEventoDiagnosticoRequest(
        timestamp="2026-11-28T12:00:00Z",
        mensaje="ok",
        status_code=200,
        latencia_ms=0,
    )
    assert ok_ev.latencia_ms == 0.0

    for bad_ev in (
        {"timestamp": "2026-11-28T12:00:00Z", "mensaje": "x", "latencia_ms": False},
        {"timestamp": "2026-11-28T12:00:00Z", "mensaje": "x", "latencia_ms": True},
        {"timestamp": "2026-11-28T12:00:00Z", "mensaje": "x", "latencia_ms": "12.5"},
        {"timestamp": "2026-11-28T12:00:00Z", "mensaje": "x", "status_code": False},
        {"timestamp": "2026-11-28T12:00:00Z", "mensaje": "x", "status_code": "500"},
    ):
        with pytest.raises(ValidationError):
            UiEventoDiagnosticoRequest.model_validate(bad_ev)

    for bad_pkg in (
        {"formato": "zip", "limite_lineas": False},
        {"formato": "zip", "limite_lineas": "500"},
    ):
        with pytest.raises(ValidationError):
            DiagnosticoPaqueteRequest.model_validate(bad_pkg)
