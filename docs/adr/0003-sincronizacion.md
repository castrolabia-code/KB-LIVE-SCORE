# ADR-0003 — Sincronización Windows ↔ Android por Wi-Fi local

Estado: propuesto (Fase 5)

- Windows publica `_kblivescore._tcp` por mDNS/DNS-SD; alternativa: IP manual.
- Emparejamiento: Windows muestra un QR con `{host, port, huella SHA-256 del certificado TLS,
  token de emparejamiento de un solo uso (expira en 5 min)}`. Android fija (pin) el certificado
  autofirmado y recibe un token de dispositivo propio; Windows guarda la lista de dispositivos
  autorizados (revocables).
- Transporte: HTTPS (TLS 1.3) con certificado autofirmado fijado. Nunca HTTP plano.
- Transferencia: paquetes `.kbls` por contenido (SHA-256) → sincronización incremental, reanudación
  por rangos HTTP, verificación de integridad. Cada proyecto lleva `sync.revision`.
- Windows es la fuente de los proyectos; las anotaciones de Android se guardan **aparte**
  (`annotations` por dispositivo) y se devuelven a Windows sin pisar el proyecto. Conflictos:
  se conservan ambas versiones (nunca pérdida silenciosa).
- Android no requiere conexión permanente: todo queda en su base local.
- KB ZONA: no hay acceso a ese repositorio en esta sesión; revisar si se autoriza.
