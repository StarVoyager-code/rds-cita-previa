# D2 · Verificación de seguros — David

github: @davidpill47
slug: D2
rol: decidir si la póliza permite pedir cita en esa especialidad y, si no, por qué

## Qué hice

- `app/services/insurance/demo.py`: reglas 2.0.0 (carencia y autorización con caducidad)
- Tablas propias `d2_settings`, `d2_waiting_period` y `d2_authorization`
- `demo_data.py`: ALFA-1003 en carencia; BETA-2001 autorizada para Dermatología
- `tests/insurance/test_d2_rules.py`: 23 pruebas (carencia, autorización, orden, fechas)
- Entregado por PR #1 (rama `d2-seguros`); D1 lo revisó e integró el 2026-12-02

## Decisiones que tomé

- Carencia → `POLICY_NOT_ACTIVE`, que ya estaba en el contrato → contrato y D1 sin cambios
- Orden fijo, del problema más grave al más leve → se corrige primero lo que bloquea
- Fecha de evaluación guardada (`as_of`), no el reloj → pruebas y demo dan lo mismo
- Sin fecha guardada, se deniega → mejor rechazar que dar cita sin cobertura
- Autorización por especialidad y con caducidad → la de Dermatología no vale para otra

## Evidencia

- commits: `325dbb2`, `7f42a0f`, `b715709`, `93d6c5f` (PR #1, merge `6aac19c`)
- pruebas: `tests/insurance/test_d2_rules.py` · 23
- comando: `python -m unittest tests.insurance.test_d2_rules -v`
- contratos: `python -m contracts.check` → 32/32, sin cambios en `contracts/`
- documentación: `insurance/README.md`; actualicé `HANDOVER-D2.md` y `PRIVACY.md`

## Qué defendería si me preguntan

- "¿Y si la póliza tiene dos problemas?" → se informa el más grave (`EvaluationOrderTest`)
- "¿Por qué la carencia no tiene código propio?" → contrato congelado: `POLICY_NOT_ACTIVE`
- "¿Cómo pruebas caducidades sin depender del día?" → fecha guardada (`DeterminismTest`)
- "¿D2 guarda el número de póliza?" → no, sólo su HMAC; al borrarla se borran sus `d2_*`
- "¿De dónde saca D2 los datos?" → D1 pasa HMAC y especialidad; leo `policy` y `d2_*`

## Qué no hice

- El HMAC (`security.py`) y crear y rellenar `policy` (`schema.sql`, `seed.py`): D1
- Aseguradoras reales: D2 es un proveedor de demostración con datos ficticios
- Copago y red de centros concertados: trabajo futuro
- El contrato `insurance_v1`: es común y está congelado; no lo cambié
