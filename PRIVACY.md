# Política de privacidad — ELCOHE-JURIS RD

**Última actualización:** 29 de noviembre de 2026

ELCOHE-JURIS RD Jurisprudence Actions es un servicio técnico destinado a apoyar la búsqueda, localización y verificación de fuentes jurídicas públicas de la República Dominicana, en particular jurisprudencia de la Suprema Corte de Justicia (SCJ) y del Tribunal Constitucional (TC).

## 1. Datos que procesa el servicio

El servicio puede recibir los parámetros necesarios para ejecutar una consulta jurídica, tales como términos de búsqueda, año, materia, sala, número de sentencia, expediente o una URL de un documento jurídico que el usuario solicite verificar.

La aplicación no solicita deliberadamente cédulas, direcciones, contraseñas,
datos bancarios ni otra información personal sensible para prestar sus
funciones ordinarias. Para el control de acceso individual, el proveedor OIDC
envía una identidad seudónima (`sub`); ELCOHE-JURIS conserva ese identificador,
su estado de autorización, quién lo autorizó y las fechas de cambio. La
autenticación y los datos de cuenta se rigen también por la política del
proveedor de identidad.

## 2. Finalidad del tratamiento

Los datos enviados a la API se utilizan exclusivamente para:

- preparar búsquedas jurisprudenciales;
- localizar decisiones o documentos jurídicos públicos;
- verificar si una URL corresponde a una fuente oficial;
- devolver metadatos técnicos necesarios para la investigación jurídica;
- comprobar si la identidad autenticada está autorizada, suspendida o revocada
  y registrar los cambios administrativos de acceso.

## 3. Conservación y registros técnicos

La aplicación conserva la lista de autorizaciones y un registro de auditoría de
cambios de estado en PostgreSQL. No almacena los tokens OAuth, contraseñas ni
los historiales de consultas como parte del control de acceso. El administrador
puede consultar la lista y la auditoría; los registros deben conservarse y
respaldarse conforme a la configuración del proveedor PostgreSQL.

No obstante, el proveedor de alojamiento y otros proveedores de infraestructura pueden generar registros técnicos temporales, por ejemplo direcciones IP, fecha y hora de acceso, ruta consultada, códigos de respuesta y otros datos necesarios para seguridad, diagnóstico y funcionamiento del servicio. Dichos registros se rigen también por las políticas del proveedor correspondiente.

## 4. Fuentes externas

ELCOHE-JURIS RD consulta o facilita el acceso a fuentes jurídicas públicas, principalmente sitios oficiales de la República Dominicana. Cuando el usuario accede a esas fuentes, se aplican también las políticas y condiciones del sitio externo correspondiente.

## 5. Compartición de datos

ELCOHE-JURIS RD no vende datos personales ni utiliza la información recibida para publicidad personalizada.

Los datos técnicos indispensables pueden ser procesados por los proveedores de infraestructura necesarios para operar el servicio.

## 6. Seguridad

Se aplican medidas razonables para limitar el servicio a sus funciones jurídicas previstas y para evitar que fuentes no oficiales sean presentadas como autoridades verificadas. Sin embargo, ningún servicio conectado a Internet puede garantizar seguridad absoluta.

## 7. Limitaciones jurídicas

ELCOHE-JURIS RD es una herramienta de apoyo a la investigación jurídica. La verificación técnica de una fuente no sustituye la lectura de la decisión, el análisis profesional, la comprobación de vigencia normativa ni la evaluación jurídica del caso concreto.

## 8. Cambios a esta política

Esta política podrá actualizarse cuando cambien las funciones del servicio, su infraestructura o los requisitos aplicables. La versión vigente será la publicada en el repositorio oficial del proyecto.


## 9. Responsable y contacto

Responsable: Elvin C. Herrera Martínez,
abogado y profesor universitario.

Correo: elcohejurisrd@gmail.com

## 10. Derechos y confidencialidad

Los usuarios podrán solicitar acceso, rectificación,
actualización o supresión de sus datos, conforme a
la legislación aplicable, incluida la Ley núm. 172-13
de la República Dominicana.

Las solicitudes serán evaluadas considerando la
identidad del solicitante, las obligaciones legales
y las necesidades legítimas de conservación.

Se recomienda no introducir datos personales
innecesarios, información confidencial de clientes
ni documentos sujetos al secreto profesional.

Cuando el servicio se utilice mediante plataformas
externas, también serán aplicables las políticas
de privacidad de dichas plataformas.

Los proveedores de infraestructura pueden incluir
Render, Auth0 y servicios de PostgreSQL. Los plazos
específicos de conservación dependen de la
configuración y las obligaciones aplicables.

## 11. Orientación generativa piloto

Solo el administrador puede solicitar expresamente el envío de una consulta de un catálogo público y referencias normativas limitadas al proveedor generativo configurado (OpenAI o Anthropic). No se envían documentos del usuario, textos OCR ni conocimiento interno mediante este piloto. El proveedor procesa la solicitud conforme a sus propias condiciones. El contador diario global conserva únicamente la fecha UTC y el número de intentos en PostgreSQL. La orientación no certifica conclusiones jurídicas.

El borrador conceptual permite al administrador y a usuarios activos expresamente habilitados solicitar generación sobre el mismo catálogo público. Solo se incorporan textos normativos de acceso GENERAL con indicadores de artículo, fuente oficial y vigencia verificados; no se envían consultas libres, documentos personales ni conocimiento interno. Comparte el límite global de intentos del piloto. El borrador no constituye certificación jurídica.
