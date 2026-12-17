"""Protocolos funcionales del motor juridico 1.6.5."""
from copy import deepcopy

PROTOCOLS = {
    "PROFESIONAL": {
        "dimensions": [
            "HECHOS_Y_PRETENSIONES",
            "PROBLEMAS_JURIDICOS",
            "COMPETENCIA_Y_PROCEDIMIENTO",
            "FUNDAMENTOS_NORMATIVOS",
            "FUNDAMENTOS_JURISPRUDENCIALES",
            "ESTRATEGIA_PROCESAL",
            "RIESGOS_Y_PRUEBAS"
        ],
        "deliverables": [
            "ANALISIS_JURIDICO",
            "ALTERNATIVAS_PROCESALES",
            "ASPECTOS_PENDIENTES_DE_VERIFICACION"
        ]
    },
    "DOCENTE": {
        "dimensions": [
            "COMPETENCIA_ESPECIFICA",
            "RESULTADOS_CONCEPTUALES",
            "RESULTADOS_PROCEDIMENTALES",
            "RESULTADOS_ACTITUDINALES",
            "SITUACION_DE_APRENDIZAJE",
            "FUNDAMENTACION_JURIDICA",
            "EVALUACION"
        ],
        "deliverables": [
            "ACTIVIDAD_DIDACTICA",
            "INSTRUCCIONES_AL_ESTUDIANTE",
            "CRITERIOS_DE_EVALUACION",
            "RUBRICA"
        ],
        "evaluation_policy": {
            "rubric_default_points": 100,
            "withhold_solutions_for_assessment": True,
            "distinguish_hypothetical_facts": True
        }
    },
    "INVESTIGACION": {
        "dimensions": [
            "DELIMITACION_DEL_PROBLEMA",
            "ESTRATEGIA_DE_BUSQUEDA",
            "FUENTES_PRIMARIAS",
            "FUENTES_DOCTRINALES",
            "RECUPERACION_DOCUMENTAL",
            "VERIFICACION_DE_IDENTIDAD",
            "ANALISIS_DE_FUNDAMENTOS",
            "LIMITACIONES"
        ],
        "deliverables": [
            "MATRIZ_DE_FUENTES",
            "TRAZABILIDAD_DOCUMENTAL",
            "RESULTADOS_Y_LIMITACIONES"
        ]
    },
    "REVISION": {
        "dimensions": [
            "COHERENCIA_ARGUMENTATIVA",
            "FUNDAMENTO_NORMATIVO",
            "IDENTIDAD_DOCUMENTAL",
            "EXACTITUD_DE_CITAS",
            "SUFICIENCIA_PROBATORIA",
            "AFIRMACIONES_SIN_RESPALDO",
            "CORRECCIONES"
        ],
        "deliverables": [
            "MATRIZ_DE_HALLAZGOS",
            "AUDITORIA_DE_AFIRMACIONES",
            "CORRECCIONES_JUSTIFICADAS"
        ]
    },
    "ADVERSARIAL": {
        "dimensions": [
            "CONTRAPARTE",
            "TRIBUNAL",
            "DEFENSA_DEL_ESCRITO",
            "CONTRADICCIONES",
            "VULNERABILIDADES",
            "RIESGO_RESIDUAL"
        ],
        "deliverables": [
            "HALLAZGOS_ESTRUCTURADOS",
            "OBJECIONES_Y_CONTRAARGUMENTOS",
            "CORRECCIONES_RECOMENDADAS"
        ]
    }
}


def prepare_mode_protocol(mode):
    protocol = deepcopy(PROTOCOLS[mode])
    return {
        **protocol,
        "mode": mode,
        "status": "PROTOCOL_PREPARED",
        "analysis_executed": False,
        "semantic_verification_executed": False,
        "automatic_legal_certification": False,
        "external_generation_allowed_by_mode":
            mode != "ADVERSARIAL",
        "review_required": True
    }
