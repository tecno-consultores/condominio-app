"""Contratos Pydantic de entrada, salida y validación de dominio para la API."""

from datetime import UTC, datetime
from datetime import date as date_type
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from src.schemas_validators import (
    _REGLAS_ENLACE_EXTERNO,
    _coercer_entero_json_exacto,
    _limpiar_texto_complemento,
    _normalizar_latitud,
    _normalizar_longitud,
    _normalizar_tipo_estructura,
    _validar_nulos_update_complemento,
    _validar_pareja_coordenadas,
    _validar_url_evidencia_segura,
    _validar_url_opcional,
)
from src.schemas_validators import _validar_correo as _validar_correo

CorreoValido = Annotated[str, Field(json_schema_extra={"format": "email"}), AfterValidator(_validar_correo)]
UrlEvidenciaSegura = Annotated[str, Field(min_length=1), AfterValidator(_validar_url_evidencia_segura)]
EnteroEstricto = Annotated[int, BeforeValidator(_coercer_entero_json_exacto), Field(strict=True)]
FlotanteEstricto = Annotated[float, Field(strict=True, allow_inf_nan=False)]
_PeriodoFiscal = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
_TextoNoVacio = Annotated[str, Field(min_length=1)]
_MontoUsdPositivo = Annotated[Decimal, Field(gt=0, allow_inf_nan=False, le=Decimal("9999999999.99"))]
_IdPositivo = Annotated[EnteroEstricto, Field(gt=0)]
_MontoAreaSocial = Annotated[Decimal, Field(ge=Decimal("0.00"), le=Decimal("99999999.99"), allow_inf_nan=False)]


class _SchemaEstricto(BaseModel):
    """Base Pydantic de entrada que rechaza propiedades adicionales no declaradas."""

    model_config = ConfigDict(extra="forbid")


class _SchemaORM(BaseModel):
    """Base Pydantic de salida habilitada para hidratación directa desde modelos ORM."""

    model_config = ConfigDict(from_attributes=True)


# ==============================================================================
# ESQUEMAS DE IDENTIDAD, USUARIOS Y AUTENTICACIÓN
# ==============================================================================


class UsuarioBase(_SchemaEstricto):
    nombre: str = Field(min_length=1, max_length=120)
    cedula: str = Field(min_length=1, max_length=30)
    correo: CorreoValido
    telefono: str = Field(min_length=1, max_length=30)


class UsuarioCreate(UsuarioBase):
    password: str = Field(min_length=8, max_length=128)
    unidad_solicitada_id: EnteroEstricto = Field(ge=1, le=2_000_000_000)
    tipo_ocupante_solicitado: str = Field(min_length=1, max_length=30)


class UsuarioResponse(UsuarioBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    es_activo: bool
    rol: str
    totp_enabled: bool = False


class ForgotPasswordRequest(_SchemaEstricto):
    correo: CorreoValido


class ResetPasswordRequest(_SchemaEstricto):
    token: str = Field(..., min_length=16, max_length=256)
    nueva_password: str = Field(..., min_length=8, max_length=128)


class ChangePasswordRequest(_SchemaEstricto):
    password_actual: str = Field(..., min_length=8, max_length=128)
    nueva_password: str = Field(..., min_length=8, max_length=128)


class TemporalPasswordResetRequest(_SchemaEstricto):
    password_temporal: str = Field(..., min_length=8, max_length=128)


class UnidadActivaUpdateRequest(_SchemaEstricto):
    unidad_id: _IdPositivo


class UnidadOcupadaResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    identificador: str
    tipo: str
    alicuota: Decimal = Decimal("0.0000")


# ==============================================================================
# ESQUEMAS DE FINANZAS, RECIBOS, PAGOS Y EGRESOS
# ==============================================================================

Moneda = Literal["USD", "VES"]


class TasaCambioCreate(_SchemaEstricto):
    fecha: date_type | None = None
    tasa_usd_ves: Decimal = Field(gt=0, allow_inf_nan=False, le=Decimal("9999999999.9999"))


class TasaCambioResponse(_SchemaORM):
    fecha: date_type
    tasa_usd_ves: Decimal


class ReciboCreate(_SchemaEstricto):
    unidad_id: EnteroEstricto
    periodo: _PeriodoFiscal
    monto_usd: _MontoUsdPositivo


class ReciboResponse(_SchemaORM):
    id: int
    unidad_id: int
    periodo: str
    monto_usd: Decimal
    monto_pagado_usd: Decimal
    estado: str
    bloqueado: bool


class PagoReportar(_SchemaEstricto):
    recibo_id: EnteroEstricto
    monto: _MontoUsdPositivo
    moneda: Moneda
    metodo_pago: str
    numero_referencia: str | None = None
    url_comprobante: UrlEvidenciaSegura | None = None


class PagoResponse(_SchemaORM):
    id: int
    recibo_id: int
    usuario_id: int
    monto: Decimal
    moneda: str
    monto_usd: Decimal
    tasa_cambio: Decimal
    metodo_pago: str
    numero_referencia: str | None
    url_comprobante: str | None = None
    estado: str


class PagoRechazo(_SchemaEstricto):
    motivo: _TextoNoVacio


class EgresoCreate(_SchemaEstricto):
    periodo: _PeriodoFiscal
    categoria: _TextoNoVacio
    descripcion: _TextoNoVacio
    monto: _MontoUsdPositivo
    moneda: Moneda
    url_factura: UrlEvidenciaSegura | None = None
    incidencia_id: EnteroEstricto | None = None
    es_gasto_comun: bool = True


class CierreMensualRequest(_SchemaEstricto):
    periodo: _PeriodoFiscal


# ==============================================================================
# ESQUEMAS DE ADMINISTRACIÓN, ESTRUCTURAS Y ALÍCUOTAS
# ==============================================================================

TipoEstructura = Annotated[
    Literal["TORRE", "BLOQUE", "MANZANA", "CALLE"],
    BeforeValidator(_normalizar_tipo_estructura),
]
_LatitudDecimal = Annotated[
    Decimal,
    Field(ge=Decimal("-90.000000"), le=Decimal("90.000000"), allow_inf_nan=False),
]
_LongitudDecimal = Annotated[
    Decimal,
    Field(ge=Decimal("-180.000000"), le=Decimal("180.000000"), allow_inf_nan=False),
]
LatitudOpcional = Annotated[_LatitudDecimal | None, BeforeValidator(_normalizar_latitud)]
LongitudOpcional = Annotated[_LongitudDecimal | None, BeforeValidator(_normalizar_longitud)]
TipoOcupante = Literal["PROPIETARIO", "INQUILINO"]
RolResidente = Literal[
    "PROPIETARIO",
    "INQUILINO",
    "CONSERJE",
    "VOCERO",
    "TESORERO",
    "SECRETARIO",
    "VICEPRESIDENTE",
    "PRESIDENTE",
]
CargoJunta = Literal["PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"]
FrecuenciaTarea = Literal["UNICA", "DIARIA", "SEMANAL", "MENSUAL"]


class EstructuraGenerarRequest(_SchemaEstricto):
    nombre: _TextoNoVacio
    tipo: TipoEstructura
    identificadores: list[str] = Field(min_length=1)
    latitud: LatitudOpcional = None
    longitud: LongitudOpcional = None

    @model_validator(mode="after")
    def _validar_coordenadas_en_pareja(self) -> "EstructuraGenerarRequest":
        _validar_pareja_coordenadas(self.latitud, self.longitud)
        return self


class EstructuraCoordenadasUpdateRequest(_SchemaEstricto):
    latitud: LatitudOpcional = None
    longitud: LongitudOpcional = None

    @model_validator(mode="after")
    def _validar_coordenadas_en_pareja(self) -> "EstructuraCoordenadasUpdateRequest":
        _validar_pareja_coordenadas(self.latitud, self.longitud)
        return self


class EstructuraResumenResponse(_SchemaORM):
    id: int
    nombre: str
    tipo: str
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    total_unidades: int = 0


class UnidadPublicaResponse(_SchemaORM):
    """DTO público mínimo para registro de vecinos sin exponer saldos ni alícuotas."""

    id: int
    identificador: str
    estructura_id: int


def _normalizar_unidad_objeto(data: Any) -> dict[str, Any]:
    """Serializa un objeto Unidad en memoria rellenando decimales nulos con valores seguros."""
    alicuota_raw = getattr(data, "alicuota", None)
    credito_raw = getattr(data, "credito_disponible_usd", None)
    return {
        "id": getattr(data, "id", 0),
        "identificador": getattr(data, "identificador", ""),
        "estructura_id": getattr(data, "estructura_id", 1),
        "alicuota": Decimal("0.0000") if alicuota_raw is None else alicuota_raw,
        "cuota_fija_usd": getattr(data, "cuota_fija_usd", None),
        "credito_disponible_usd": Decimal("0.00") if credito_raw is None else credito_raw,
    }


class UnidadResponse(_SchemaORM):
    id: int
    identificador: str
    estructura_id: int
    alicuota: Decimal = Decimal("0.0000")
    cuota_fija_usd: Decimal | None = None
    credito_disponible_usd: Decimal = Decimal("0.00")

    @model_validator(mode="before")
    @classmethod
    def _normalizar_nulos_en_memoria(cls, data: Any) -> Any:
        if hasattr(data, "identificador") and not isinstance(data, dict):
            return _normalizar_unidad_objeto(data)
        return data


class AlicuotaUpdateRequest(_SchemaEstricto):
    alicuota: Decimal = Field(..., ge=Decimal("0.0000"), le=Decimal("100.0000"), allow_inf_nan=False)
    cuota_fija_usd: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        le=Decimal("9999999999.99"),
        allow_inf_nan=False,
    )


class EstructuraGenerarResponse(BaseModel):
    estructura_id: int
    nombre: str
    tipo: str
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    unidades_creadas: int
    unidades: list[UnidadResponse]


class UsuarioAsignarRequest(_SchemaEstricto):
    unidad_id: EnteroEstricto
    tipo_ocupante: TipoOcupante
    rol: RolResidente = "PROPIETARIO"
    puede_votar_asamblea: bool | None = None
    reemplazar_contratos: bool = Field(default=False, strict=True)


class JuntaCargoRequest(_SchemaEstricto):
    usuario_id: EnteroEstricto
    cargo: CargoJunta


_TextoComplementoCodigo = Annotated[
    str, BeforeValidator(_limpiar_texto_complemento), Field(min_length=1, max_length=40)
]
_TextoComplementoUbicacion = Annotated[
    str, BeforeValidator(_limpiar_texto_complemento), Field(min_length=1, max_length=120)
]
_TextoComplementoTipo = Annotated[str, BeforeValidator(_limpiar_texto_complemento), Field(min_length=1, max_length=30)]
_AlicuotaComplemento = Annotated[
    Decimal,
    Field(ge=Decimal("0.0000"), le=Decimal("100.0000"), allow_inf_nan=False),
]
_TarifaComplemento = Annotated[
    Decimal,
    Field(ge=Decimal("0.00"), le=Decimal("9999999999.99"), allow_inf_nan=False),
]


class _BaseComplementoCreate(_SchemaEstricto):
    codigo: _TextoComplementoCodigo
    ubicacion: _TextoComplementoUbicacion
    unidad_id: _IdPositivo | None = None
    alicuota_adicional: _AlicuotaComplemento = Decimal("0.0000")
    tarifa_fija_usd: _TarifaComplemento | None = None
    activo: bool = Field(default=True, strict=True)


class _BaseComplementoUpdate(_SchemaEstricto):
    codigo: _TextoComplementoCodigo | None = None
    ubicacion: _TextoComplementoUbicacion | None = None
    unidad_id: _IdPositivo | None = None
    alicuota_adicional: _AlicuotaComplemento | None = None
    tarifa_fija_usd: _TarifaComplemento | None = None
    activo: bool | None = Field(default=None, strict=True)


class _BaseComplementoResponse(_SchemaORM):
    id: int
    condominio_id: int
    unidad_id: int | None = None
    identificador_unidad: str | None = None
    codigo: str
    ubicacion: str
    alicuota_adicional: Decimal
    tarifa_fija_usd: Decimal | None = None
    activo: bool
    created_at: datetime | None = None


class PuestoEstacionamientoCreate(_BaseComplementoCreate):
    """Esquema de entrada para registrar un puesto de estacionamiento."""

    tipo: _TextoComplementoTipo = "TECHADO"


class PuestoEstacionamientoUpdate(_BaseComplementoUpdate):
    """Esquema de actualización parcial o total de un puesto de estacionamiento."""

    tipo: _TextoComplementoTipo | None = None

    @model_validator(mode="after")
    def _rechazar_nulos_no_anulables(self) -> "PuestoEstacionamientoUpdate":
        _validar_nulos_update_complemento(self, ("codigo", "ubicacion", "tipo", "alicuota_adicional", "activo"))
        return self


class PuestoEstacionamientoResponse(_BaseComplementoResponse):
    """DTO de salida para un puesto de estacionamiento."""

    tipo: str


class MaleteroCreate(_BaseComplementoCreate):
    """Esquema de entrada para registrar un maletero o depósito."""


class MaleteroUpdate(_BaseComplementoUpdate):
    """Esquema de actualización parcial o total de un maletero o depósito."""

    @model_validator(mode="after")
    def _rechazar_nulos_no_anulables(self) -> "MaleteroUpdate":
        _validar_nulos_update_complemento(self, ("codigo", "ubicacion", "alicuota_adicional", "activo"))
        return self


class MaleteroResponse(_BaseComplementoResponse):
    """DTO de salida para un maletero o depósito."""


class ComplementosEstructuraResponse(BaseModel):
    """DTO consolidado de puestos de estacionamiento y maleteros del condominio."""

    puestos_estacionamiento: list[PuestoEstacionamientoResponse]
    maleteros: list[MaleteroResponse]


class ComplementoEliminadoResponse(BaseModel):
    """DTO de confirmación de eliminación de un complemento inmobiliario."""

    deleted: bool = True
    id: int
    mensaje: str


# ==============================================================================
# ESQUEMAS DE OPERACIONES, INCIDENCIAS, BITÁCORA Y COMUNICADOS
# ==============================================================================


class IncidenciaCreate(_SchemaEstricto):
    area: _TextoNoVacio
    descripcion: _TextoNoVacio
    url_foto: UrlEvidenciaSegura | None = None


class IncidenciaResponse(_SchemaORM):
    id: int
    usuario_creador_id: int
    area: str
    descripcion: str
    url_foto: str | None
    estado: str
    adhesiones_count: int


class PlantillaTareaCreate(_SchemaEstricto):
    titulo: _TextoNoVacio
    area: _TextoNoVacio
    frecuencia: FrecuenciaTarea = "DIARIA"


class PlantillaTareaResponse(_SchemaORM):
    id: int
    titulo: str
    area: str
    frecuencia: str
    activa: bool


class TareaDiariaCreate(_SchemaEstricto):
    titulo: _TextoNoVacio
    area: _TextoNoVacio
    fecha: date_type | None = None
    incidencia_id: EnteroEstricto | None = None


class TareaCompletarRequest(_SchemaEstricto):
    url_evidencia: UrlEvidenciaSegura | None = None


class TareaDiariaResponse(_SchemaORM):
    id: int
    plantilla_id: int | None
    incidencia_id: int | None
    titulo: str
    area: str
    fecha: date_type
    completada: bool
    url_evidencia: str | None


class FotoVoceroCreate(_SchemaEstricto):
    periodo: _PeriodoFiscal
    area: _TextoNoVacio
    comentario: _TextoNoVacio
    url_foto: UrlEvidenciaSegura


class FotoVoceroResponse(_SchemaORM):
    id: int
    usuario_id: int
    periodo: str
    area: str
    comentario: str
    url_foto: str


class GaleriaVoceroResponse(BaseModel):
    periodo: str
    fotos_usadas_mes: int
    limite_mensual: int
    fotos: list[FotoVoceroResponse]


class BitacoraActaCreate(_SchemaEstricto):
    fecha: date_type
    hora: _TextoNoVacio
    ubicacion: _TextoNoVacio
    contenido: _TextoNoVacio


class BitacoraActaResponse(_SchemaORM):
    id: int
    fecha: date_type
    hora: str
    ubicacion: str
    contenido: str
    autor_id: int


class ComunicadoCreate(_SchemaEstricto):
    titulo: _TextoNoVacio
    contenido: _TextoNoVacio
    enlace_externo: str | None = None

    @field_validator("enlace_externo")
    @classmethod
    def _validar_enlace_externo(cls, v: str | None) -> str | None:
        return _validar_url_opcional(v, _REGLAS_ENLACE_EXTERNO)


class ComunicadoResponse(_SchemaORM):
    id: int
    titulo: str
    contenido: str
    enlace_externo: str | None
    activo: bool


# ==============================================================================
# ESQUEMAS DE FACTURACIÓN LPH, FONDOS Y SOLVENCIA (Hito 10)
# ==============================================================================

TipoFondoCondominio = Literal["RESERVA_LEGAL", "CAJA_CHICA", "ESPECIAL"]
ModalidadFacturacion = Literal["ALICUOTA", "CUOTA_FIJA", "PARTES_IGUALES"]
TipoReciboItem = Literal[
    "CUOTA_FIJA",
    "GASTO_COMUN",
    "FONDO_RESERVA",
    "CUOTA_EXTRAORDINARIA",
    "CARGO_INDIVIDUAL",
    "USO_AREA_SOCIAL",
    "DANOS_AREA_SOCIAL",
    "ESTACIONAMIENTO",
    "MALETERO",
    "ABONO_CREDITO_PREVIO",
]


class ComplementoFinancieroResumen(BaseModel):
    """Resumen de puesto de estacionamiento o maletero asociado a un recibo o solvencia."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    codigo: str
    ubicacion: str
    tipo: str | None = None
    alicuota_adicional: Decimal = Decimal("0.0000")
    tarifa_fija_usd: Decimal | None = None


class FondoCondominioCreate(_SchemaEstricto):
    nombre: str = Field(..., min_length=3, max_length=100)
    tipo: TipoFondoCondominio = "RESERVA_LEGAL"
    porcentaje_recargo: Decimal = Field(
        default=Decimal("10.00"),
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        allow_inf_nan=False,
    )


class FondoCondominioResponse(_SchemaORM):
    id: int
    nombre: str
    tipo: str
    porcentaje_recargo: Decimal
    saldo_actual_usd: Decimal
    es_activo: bool


class FacturarPeriodoRequest(_SchemaEstricto):
    periodo: _PeriodoFiscal
    modalidad: ModalidadFacturacion = "ALICUOTA"
    monto_cuota_fija_usd: Decimal | None = Field(
        default=None,
        gt=Decimal("0.00"),
        le=Decimal("9999999999.99"),
        allow_inf_nan=False,
    )
    incluir_fondo_reserva: bool = True
    cuota_extraordinaria_total_usd: Decimal = Field(
        default=Decimal("0.00"),
        ge=Decimal("0.00"),
        le=Decimal("9999999999.99"),
        allow_inf_nan=False,
    )
    descripcion_cuota_extraordinaria: str | None = Field(default=None, max_length=200)


class ReciboItemResponse(_SchemaORM):
    id: int
    recibo_id: int
    tipo_item: str
    descripcion: str
    monto_usd: Decimal


class ReciboDesgloseResponse(BaseModel):
    recibo_id: int
    unidad_id: int
    identificador_unidad: str
    alicuota_aplicada: Decimal
    periodo: str
    monto_usd: Decimal
    monto_pagado_usd: Decimal
    saldo_pendiente_usd: Decimal
    credito_descontado_usd: Decimal
    estado: str
    bloqueado: bool
    items: list[ReciboItemResponse]
    estacionamientos: list[ComplementoFinancieroResumen] = Field(default_factory=list)
    maleteros: list[ComplementoFinancieroResumen] = Field(default_factory=list)


class FacturarPeriodoResponse(BaseModel):
    periodo: str
    modalidad: str
    recibos_emitidos: int
    total_egresos_comunes_usd: Decimal
    recargo_fondo_reserva_usd: Decimal
    cuota_extraordinaria_total_usd: Decimal
    total_facturado_bruto_usd: Decimal
    total_credito_descontado_usd: Decimal
    total_facturado_neto_usd: Decimal
    superavit_conciliado_fondo_usd: Decimal


class CertificadoSolvenciaResponse(_SchemaORM):
    id: int
    jti: str = ""
    folio: str
    unidad_id: int
    identificador_unidad: str
    emitido_por_id: int
    fecha_emision: datetime
    fecha_vencimiento: date_type
    deuda_verificada_usd: Decimal
    firma_hmac: str
    qr_token: str
    estacionamientos: list[ComplementoFinancieroResumen] = Field(default_factory=list)
    maleteros: list[ComplementoFinancieroResumen] = Field(default_factory=list)


class VerificarSolvenciaResponse(BaseModel):
    valido: bool
    jti: str = ""
    folio: str
    unidad_id: int
    identificador_unidad: str
    fecha_vencimiento: date_type
    vigente: bool
    deuda_verificada_usd: Decimal
    firma_hmac: str
    estacionamientos: list[ComplementoFinancieroResumen] = Field(default_factory=list)
    maleteros: list[ComplementoFinancieroResumen] = Field(default_factory=list)


# ==============================================================================
# ESQUEMAS DE CARTAS CONSULTA Y ASAMBLEAS DIGITALES (Hito 11)
# ==============================================================================

TipoConsulta = Literal[
    "CARTA_CONSULTA_1RA",
    "CARTA_CONSULTA_2DA",
    "ASAMBLEA_ORDINARIA",
    "ASAMBLEA_EXTRAORDINARIA",
]
ReglaQuorum = Literal["DOS_TERCIOS", "MAYORIA_SIMPLE", "UNANIMIDAD"]
EstadoConsulta = Literal[
    "ABIERTA",
    "CERRADA_APROBADA",
    "CERRADA_RECHAZADA",
    "CERRADA_SIN_QUORUM",
]


class OpcionConsultaCreate(_SchemaEstricto):
    etiqueta: str = Field(..., min_length=2, max_length=120)
    es_opcion_aprobatoria: bool = False


class ConsultaCreate(_SchemaEstricto):
    titulo: str = Field(..., min_length=5, max_length=160)
    descripcion_legal: str = Field(..., min_length=10)
    tipo_consulta: TipoConsulta = "CARTA_CONSULTA_1RA"
    regla_quorum: ReglaQuorum = "DOS_TERCIOS"
    fecha_cierre: datetime
    opciones: list[OpcionConsultaCreate] = Field(..., min_length=2, max_length=10)


class OpcionConsultaResultadoResponse(BaseModel):
    id: int
    etiqueta: str
    es_opcion_aprobatoria: bool
    votos_cantidad: int = 0
    alicuota_acumulada: Decimal = Decimal("0.0000")


class VotoReciboResumenResponse(BaseModel):
    voto_id: int
    jti: str = ""
    unidad_id: int
    identificador_unidad: str
    opcion_id: int
    opcion_etiqueta: str
    alicuota_capturada: Decimal
    fecha_voto: datetime
    firma_hmac: str


class ConsultaResumenResponse(BaseModel):
    id: int
    titulo: str
    descripcion_legal: str
    tipo_consulta: str
    regla_quorum: str
    quorum_minimo_alicuota: Decimal
    participacion_alicuota: Decimal
    alicuota_aprobatoria: Decimal
    total_votos: int
    fecha_apertura: datetime
    fecha_cierre: datetime
    estado: str
    creada_por_id: int
    acta_bitacora_id: int | None = None
    ya_voto_usuario: bool = False


class ConsultaDetalleResponse(ConsultaResumenResponse):
    opciones: list[OpcionConsultaResultadoResponse]
    mi_voto: VotoReciboResumenResponse | None = None


class VotarConsultaRequest(_SchemaEstricto):
    unidad_id: _IdPositivo
    opcion_id: _IdPositivo


class ReciboVotoResponse(BaseModel):
    voto_id: int
    jti: str = ""
    consulta_id: int
    titulo_consulta: str
    unidad_id: int
    identificador_unidad: str
    usuario_id: int
    opcion_id: int
    opcion_etiqueta: str
    alicuota_capturada: Decimal
    participacion_total_alicuota: Decimal
    quorum_minimo_alicuota: Decimal
    fecha_voto: datetime
    ip_hash: str
    firma_hmac: str
    mensaje_verificacion: str


class CerrarConsultaResponse(BaseModel):
    consulta_id: int
    titulo: str
    estado: str
    regla_quorum: str
    quorum_minimo_alicuota: Decimal
    participacion_alicuota: Decimal
    alicuota_aprobatoria: Decimal
    total_votos: int
    acta_bitacora_id: int
    hash_global_escrutinio: str


# ==============================================================================
# ESQUEMAS DE ACCESOS QR Y PAQUETERÍA EN GARITA (Hito 12)
# ==============================================================================

ModalidadPaseQR = Literal["UNICO_USO", "VENTANA_TEMPORAL"]
EstadoPaseQR = Literal["ACTIVO", "USADO", "REVOCADO", "EXPIRADO"]
EstadoPaquete = Literal["EN_GARITA", "ENTREGADO"]


class PaseVisitaCreate(_SchemaEstricto):
    unidad_id: _IdPositivo
    nombre_visitante: str = Field(..., min_length=3, max_length=120)
    cedula_visitante: str = Field(..., min_length=5, max_length=25)
    placa_vehiculo: str | None = Field(default=None, max_length=20)
    modalidad: ModalidadPaseQR = "UNICO_USO"
    horas_validez: EnteroEstricto = Field(default=24, ge=1, le=72)
    valido_desde: datetime | None = None
    valido_hasta: datetime | None = None

    @field_validator("valido_desde", "valido_hasta")
    @classmethod
    def normalizar_tz(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        if v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v


class PaseVisitaResponse(BaseModel):
    id: int
    jti: str
    unidad_id: int
    identificador_unidad: str
    creado_por_id: int
    nombre_visitante: str
    cedula_visitante: str
    placa_vehiculo: str | None = None
    modalidad: str
    valido_desde: datetime
    valido_hasta: datetime
    estado: str
    usado_en: datetime | None = None
    verificado_por_id: int | None = None
    firma_hmac: str
    qr_token: str


class VerificarPaseQRRequest(_SchemaEstricto):
    qr_token: str = Field(..., min_length=16, max_length=512)


class VerificarPaseQRResponse(BaseModel):
    autorizado: bool
    pase_id: int
    jti: str
    unidad_id: int
    identificador_unidad: str
    nombre_visitante: str
    cedula_visitante: str
    placa_vehiculo: str | None = None
    modalidad: str
    estado: str
    usado_en: datetime
    verificado_por_id: int
    mensaje: str


class PaqueteCreate(_SchemaEstricto):
    unidad_id: _IdPositivo
    empresa_envio: str = Field(..., min_length=2, max_length=60)
    descripcion: str = Field(..., min_length=3, max_length=200)
    url_foto_evidencia: UrlEvidenciaSegura | None = None


class PaqueteResponse(BaseModel):
    id: int
    unidad_id: int
    identificador_unidad: str
    recibido_por_id: int
    empresa_envio: str
    descripcion: str
    url_foto_evidencia: str | None = None
    estado: str
    fecha_recepcion: datetime
    fecha_entrega: datetime | None = None
    retirado_por_id: int | None = None


# ==============================================================================
# ESQUEMAS DE RESERVA DE ÁREAS SOCIALES E INSPECCIÓN POST-EVENTO (Hito 13)
# ==============================================================================

ResultadoInspeccionReserva = Literal["FINALIZADA_SIN_DANOS", "FINALIZADA_CON_DANOS"]


class AreaSocialCreate(_SchemaEstricto):
    nombre: str = Field(..., min_length=3, max_length=100)
    aforo_maximo: EnteroEstricto = Field(ge=1, le=500)
    costo_uso_usd: _MontoAreaSocial = Decimal("0.00")
    deposito_garantia_usd: _MontoAreaSocial = Decimal("0.00")
    requiere_solvencia_estricta: bool = Field(default=True, strict=True)


class AreaSocialResponse(_SchemaORM):
    id: int
    nombre: str
    aforo_maximo: int
    costo_uso_usd: Decimal
    deposito_garantia_usd: Decimal
    requiere_solvencia_estricta: bool
    es_activa: bool


class ReservaAreaCreate(_SchemaEstricto):
    area_id: _IdPositivo
    unidad_id: _IdPositivo
    fecha_evento: date_type
    motivo_evento: str = Field(..., min_length=5, max_length=160)


class ReservaInspeccionarRequest(_SchemaEstricto):
    estado: ResultadoInspeccionReserva
    observaciones_inspeccion: str = Field(..., min_length=3, max_length=500)


class ReservaAreaResponse(BaseModel):
    id: int
    area_id: int
    nombre_area: str
    unidad_id: int
    identificador_unidad: str
    solicitante_id: int
    fecha_evento: date_type
    motivo_evento: str
    estado: str
    tarea_inspeccion_id: int | None = None
    observaciones_inspeccion: str | None = None
    creado_en: datetime


# ==============================================================================
# CONTRATOS DE RESPUESTA TIPADOS (Hito 21)
# ==============================================================================


class HealthResponse(BaseModel):
    status: str


class AuthSessionResponse(BaseModel):
    message: str
    rol: str
    csrf_token: str = Field(default_factory=str)
    debe_cambiar_password: bool = False
    unidad_activa_id: int | None = None
    unidades_ocupadas: list[UnidadOcupadaResumen] = Field(default_factory=list)
    requires_2fa: bool = False
    mfa_mode: Literal["verify", "enroll"] | None = None
    challenge_id: str | None = None
    totp_secret: str | None = None
    otpauth_uri: str | None = None
    codigos_recuperacion: list[str] | None = None
    idle_timeout_minutes: int | None = None


class LogoutResponse(BaseModel):
    message: str


class AuthMeResponse(BaseModel):
    id: int
    nombre: str
    cedula: str
    correo: str
    telefono: str
    es_activo: bool
    rol: str
    debe_cambiar_password: bool = False
    unidad_activa_id: int | None = None
    unidades_ocupadas: list[UnidadOcupadaResumen] = Field(default_factory=list)
    totp_enabled: bool = False
    codigos_recuperacion_restantes: int = 0


class MensajeResponse(BaseModel):
    mensaje: str


class ChangePasswordResponse(BaseModel):
    mensaje: str
    debe_cambiar_password: bool = False


class TemporalPasswordResetResponse(BaseModel):
    usuario_id: int
    debe_cambiar_password: bool
    mensaje: str


class EgresoCreatedResponse(BaseModel):
    id: int
    monto_usd: str


class EstadoCobranzaItemResponse(BaseModel):
    recibo_id: int
    unidad_id: int
    periodo: str
    monto_usd: str
    estado: str
    saldo_usd: str


class ResumenFinancieroResponse(BaseModel):
    deuda_total_usd: str
    total_egresos_usd: str
    gastos_por_categoria: dict[str, str]
    estado_cobranza: list[EstadoCobranzaItemResponse]


class CierreMensualResponse(BaseModel):
    periodo: str
    estado: str


class ReenvioPdfResponse(BaseModel):
    mensaje: str
    estado: Literal["ENCOLADO"] = "ENCOLADO"


class GenerarTareasDiariasResponse(BaseModel):
    tareas_generadas: int


class EvidenciaUploadResponse(BaseModel):
    url: str
    mime_origen: str
    formato_destino: str
    bytes_recibidos: int
    estado: str


# ==============================================================================
# ESQUEMAS DE DIAGNÓSTICO MULTI-COMPONENTE Y PAQUETE DE SOPORTE (HITO 27)
# ==============================================================================

FormatoPaqueteDiagnostico = Literal["zip", "tar.gz"]
CategoriaEventoUi = Literal[
    "HTTP_ERROR",
    "VUE_EXCEPTION",
    "UNHANDLED_REJECTION",
    "NAVIGATION",
    "INFO",
    "MANUAL_NOTE",
]
EstadoComponenteDiagnostico = Literal[
    "healthy",
    "degraded",
    "unhealthy",
    "not_configured",
    "not_detected",
]
EstadoGlobalDiagnostico = Literal["HEALTHY", "DEGRADED", "CRITICAL"]


class UiEventoDiagnosticoRequest(_SchemaEstricto):
    """Evento individual capturado en el Ring Buffer del navegador (hasta 500 líneas INFO+)."""

    timestamp: str = Field(..., min_length=1, max_length=64)
    categoria: CategoriaEventoUi = "HTTP_ERROR"
    mensaje: str = Field(..., min_length=1, max_length=1000)
    ruta: str = Field(default="/", max_length=255)
    status_code: Annotated[EnteroEstricto, Field(ge=0, le=599)] | None = None
    url: str | None = Field(default=None, max_length=500)
    latencia_ms: Annotated[FlotanteEstricto, Field(ge=0.0, le=600_000.0)] | None = None


class UiEventoDiagnosticoResponse(BaseModel):
    """Respuesta tras registrar un evento de telemetría de UI en KeyDB."""

    registrado: bool
    total_en_buffer: int


class ComponenteSaludResponse(BaseModel):
    """Resultado honesto de sonda en vivo de un componente del despliegue."""

    componente: str
    nombre: str
    estado: EstadoComponenteDiagnostico
    detectado: bool
    latencia_ms: float | None = None
    detalle: str
    lineas_disponibles: int | None = None


class DiagnosticoResumenResponse(BaseModel):
    """Resumen consolidado de salud multi-componente y vista previa sanitizada de logs."""

    estado_general: EstadoGlobalDiagnostico
    version: str
    entorno: str
    condominio_id: int
    generado_en: datetime
    limite_lineas: int
    componentes: list[ComponenteSaludResponse]
    conteo_lineas_api: int
    conteo_lineas_worker: int
    conteo_eventos_frontend: int
    logs_api_recientes: list[str]
    logs_worker_recientes: list[str]
    eventos_frontend_recientes: list[dict[str, Any]]


class DiagnosticoPaqueteRequest(_SchemaEstricto):
    """Solicitud de generación del paquete de diagnóstico sanitizado (.zip o .tar.gz)."""

    formato: FormatoPaqueteDiagnostico = "zip"
    limite_lineas: EnteroEstricto = Field(default=500, ge=50, le=2000)
    notas_operador: str | None = Field(default=None, max_length=2000)
    eventos_frontend: list[UiEventoDiagnosticoRequest] = Field(default_factory=list, max_length=500)


class DiagnosticoPaqueteResponse(BaseModel):
    """Respuesta con el archivo comprimido de soporte sanitizado listo para descarga."""

    filename: str
    formato: FormatoPaqueteDiagnostico
    content_type: str
    tamano_bytes: int
    secretos_redactados: int
    archivos_incluidos: list[str]
    generado_en: datetime
    paquete_base64: str


# ==============================================================================
# ESQUEMAS DE CONFIGURACIÓN DE MÓDULOS (FEATURE FLAGS), TIMEOUT Y POLÍTICA 2FA (HITO 28)
# ==============================================================================


class FuncionesActivasSchema(_SchemaEstricto):
    """Mapa estricto de los 9 módulos opcionales conmutables por el ADMINISTRADOR."""

    paqueteria_garita: bool = Field(default=True, strict=True)
    pases_visita_qr: bool = Field(default=True, strict=True)
    areas_sociales: bool = Field(default=True, strict=True)
    cartas_consulta: bool = Field(default=True, strict=True)
    galeria_voceros: bool = Field(default=True, strict=True)
    tareas_conserjeria: bool = Field(default=True, strict=True)
    bitacora_actas: bool = Field(default=True, strict=True)
    incidencias: bool = Field(default=True, strict=True)
    complementos_estacionamiento_maletero: bool = Field(default=True, strict=True)


class ConfiguracionCondominioUpdateRequest(_SchemaEstricto):
    """Payload de actualización de módulos activos, timeouts de inactividad y política 2FA."""

    funciones: FuncionesActivasSchema
    timeout_inactividad_admin_min: EnteroEstricto = Field(default=15, ge=5, le=120)
    timeout_inactividad_residente_min: EnteroEstricto = Field(default=30, ge=5, le=120)
    exigir_2fa_privilegiados: bool = Field(default=False, strict=True)


class ConfiguracionCondominioResponse(BaseModel):
    """Respuesta consolidada de configuración activa del condominio."""

    condominio_id: int
    funciones: FuncionesActivasSchema
    timeout_inactividad_admin_min: int
    timeout_inactividad_residente_min: int
    exigir_2fa_privilegiados: bool
    actualizado_en: datetime | None = None


# ==============================================================================
# ESQUEMAS DE ALTA DIRECTA DE USUARIOS E IMPORTACIÓN MASIVA CSV (HITO 29)
# ==============================================================================

EstadoFilaUsuarioCsv = Literal["CREADO", "ERROR"]
EstadoFilaUnidadCsv = Literal["CREADO", "ACTUALIZADO", "OMITIDO", "ERROR"]


class UsuarioDirectoCreateRequest(_SchemaEstricto):
    """Payload de alta directa de usuario activo por Directiva o ADMINISTRADOR."""

    nombre: str = Field(min_length=2, max_length=120)
    cedula: str = Field(min_length=3, max_length=30)
    correo: CorreoValido
    telefono: str = Field(min_length=5, max_length=30)
    rol: RolResidente
    unidad_id: EnteroEstricto | None = Field(default=None, ge=1, le=2_000_000_000)
    tipo_ocupante: TipoOcupante | None = None
    puede_votar_asamblea: bool | None = Field(default=None, strict=True)
    password_temporal: str | None = Field(default=None, min_length=8, max_length=128)


class UsuarioDirectoCreateResponse(UsuarioResponse):
    """Respuesta única de alta directa devolviendo la contraseña temporal emitida."""

    debe_cambiar_password: bool = True
    unidad_activa_id: int | None = None
    password_temporal_generada: str


class ResultadoFilaUsuarioCsv(_SchemaEstricto):
    """Resultado individual por fila del proceso SAVEPOINT de importación de usuarios."""

    fila: int
    identificador: str
    estado: EstadoFilaUsuarioCsv
    detalle: str
    usuario_id: int | None = None
    password_temporal_generada: str | None = None


class ImportacionUsuariosCsvResponse(BaseModel):
    """Resumen consolidado de importación masiva CSV de usuarios."""

    total_filas: int
    creados: int
    errores: int
    resultados: list[ResultadoFilaUsuarioCsv]


class ResultadoFilaUnidadCsv(_SchemaEstricto):
    """Resultado individual por fila del proceso SAVEPOINT de importación de unidades."""

    fila: int
    identificador: str
    estado: EstadoFilaUnidadCsv
    detalle: str


class ImportacionUnidadesCsvResponse(BaseModel):
    """Resumen consolidado de importación masiva CSV de unidades y complementos."""

    total_filas: int
    creados: int
    actualizados: int
    omitidos: int
    errores: int
    estacionamientos_creados: int
    maleteros_creados: int
    resultados: list[ResultadoFilaUnidadCsv]


# ==============================================================================
# ESQUEMAS DE MI CUENTA, SEGURIDAD 2FA TOTP (SEC-16) Y TIMEOUT (HITO 30)
# ==============================================================================

EstadoCambioCorreo = Literal["ACTUALIZADO", "PENDIENTE_VERIFICACION"]


class Login2faRequest(_SchemaEstricto):
    """Completa el reto pre-auth 2FA emitido por POST /api/auth/login (SEC-16)."""

    challenge_id: str = Field(..., min_length=16, max_length=256)
    codigo: str = Field(..., min_length=6, max_length=32)


class PerfilUpdateRequest(_SchemaEstricto):
    """Actualización de datos editables de Mi Cuenta (nombre y cédula son solo lectura por LPH)."""

    telefono: str = Field(..., min_length=5, max_length=30)


class PasswordVoluntarioRequest(_SchemaEstricto):
    """Cambio voluntario de contraseña desde Mi Cuenta con step-up TOTP opcional."""

    password_actual: str = Field(..., min_length=8, max_length=128)
    nueva_password: str = Field(..., min_length=8, max_length=128)
    totp_code: str | None = Field(default=None, min_length=6, max_length=32)


class CambioCorreoRequest(_SchemaEstricto):
    """Solicitud de cambio de correo electrónico con reautenticación y step-up TOTP."""

    nuevo_correo: CorreoValido
    password_actual: str = Field(..., min_length=8, max_length=128)
    totp_code: str | None = Field(default=None, min_length=6, max_length=32)


class CambioCorreoConfirmarRequest(_SchemaEstricto):
    """Confirmación del código de 6 dígitos enviado al nuevo correo cuando SMTP_ENABLED=true."""

    codigo: str = Field(..., min_length=6, max_length=12)


class CambioCorreoResponse(BaseModel):
    """Resultado de solicitud o confirmación de cambio de correo."""

    estado: EstadoCambioCorreo
    correo: str
    mensaje: str


class TotpIniciarRequest(_SchemaEstricto):
    """Inicio de enrolamiento 2FA TOTP exigiendo reautenticación con contraseña actual."""

    password_actual: str = Field(..., min_length=8, max_length=128)


class TotpSetupStartResponse(BaseModel):
    """Secreto temporal Base32 y URI otpauth:// para escanear en aplicación autenticadora."""

    secret_manual: str
    otpauth_uri: str
    expira_en_segundos: int


class TotpConfirmarRequest(_SchemaEstricto):
    """Confirmación de activación 2FA TOTP mediante código de 6 dígitos."""

    codigo: str = Field(..., min_length=6, max_length=12)


class TotpSetupConfirmResponse(BaseModel):
    """Confirmación de activación 2FA con emisión única de 8 códigos de recuperación."""

    totp_enabled: bool = True
    codigos_recuperacion: list[str]
    mensaje: str


class TotpDesactivarRequest(_SchemaEstricto):
    """Desactivación de 2FA TOTP exigiendo contraseña actual y código TOTP o de recuperación."""

    password_actual: str = Field(..., min_length=8, max_length=128)
    codigo: str = Field(..., min_length=6, max_length=32)


class AdminReset2faRequest(_SchemaEstricto):
    """Restablecimiento asistido de 2FA con reautenticación step-up del operador."""

    password_actual: str = Field(..., min_length=8, max_length=128)
    totp_code: str | None = Field(default=None, min_length=6, max_length=32)


class KeepaliveResponse(BaseModel):
    """Respuesta de extensión explícita de ventana de inactividad en servidor."""

    activo: bool = True
    timeout_inactividad_min: int
    expira_en_segundos: int
