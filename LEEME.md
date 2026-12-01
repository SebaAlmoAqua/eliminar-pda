# Eliminar PDA — instalación en otro equipo

Automatiza la anulación de operaciones PDA (WA o WE) en SAP WebGUI: elegís el
workbook, el flujo prepara el cockpit, verifica cada operación y anula.

## Requisitos

- Windows 10 u 11.
- Python 3.10 o superior, del instalador de python.org, con `tcl/tk` incluido.
- Node.js LTS (npm).
- Acceso de red a SAP (`vhviosprai05.rise.agrosuper.cl:44300`).
- Permisos de WDAC/FortiEDR para el Chromium de agent-browser; eso lo habilita IT.

## Instalar

1. Descomprimí la carpeta donde vayas a usarla, por ejemplo `C:\Eliminar-PDA`.
2. Abrí PowerShell en esa carpeta y corré:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
   ```

   Si Windows bloqueó el archivo descargado: clic derecho → Propiedades → Desbloquear.

3. El instalador crea `.venv`, instala `openpyxl` y `playwright`, instala
   `agent-browser` si falta, descarga su Chromium y deja un acceso directo
   `Eliminar PDA` en el Escritorio.

## Usar

1. Doble clic en `Eliminar PDA` (Escritorio) o en
   `Automatizar-sap\eliminacion-sap\Eliminar-PDA.bat`.
2. `Seleccionar…` → elegí el `.xlsx` WA o WE. La línea de info muestra
   `Tipo · N operaciones · rango de fechas`.
3. `Solo verificar (--dry-run)` viene marcado: prepara el reporte y lee el árbol
   sin anular. Desmarcalo para anular de verdad.
4. `Ejecutar`. Si SAP pide login, iniciá sesión en la ventana que se abre; el
   flujo sigue solo (espera hasta 15 minutos).

Un archivo por corrida. Nunca mezclar WA y WE. El flujo no guarda credenciales.

Si el reporte no muestra algún código del workbook, el flujo anula los que sí
están. Los que ya figuraban como anulados se cuentan igual; el resto se omite con
una línea `ALERT:` en el log y la GUI termina con `Terminó bien con N alerta(s)`.
Revisá esos códigos a mano.

## Dónde queda el estado

`%TEMP%\sap_annul\<archivo>.state.json` y `.log`. La corrida se reanuda sola al
volver a ejecutar el mismo archivo. `Abrir log` muestra el log desde la GUI.
`Cancelar` corta la corrida; lo ya anulado queda guardado y el próximo preflight
relee el árbol.

## Problemas comunes

- **`No se pudo iniciar el runner`**: falta `.venv` o falló la instalación;
  volvé a correr `instalar.ps1`.
- **`Expected one SAP (sap-client=300) tab`**: dejá una sola pestaña de SAP
  abierta.
- **`SAP login was not completed in 900s`**: no se inició sesión a tiempo;
  volvé a ejecutar.
- **`Terminó bien con N alerta(s)`**: el reporte no mostró todos los códigos del
  workbook, o algún código se omitió antes de hacer clic. Los presentes se
  anularon y los faltantes quedaron listados en el log.
- **`ALERT: <código> skipped after pre-click guard ...; no click was issued`**: la
  guarda previa al clic falló (o el árbol virtual ya no mostraba esa fila) y no se
  anuló nada para ese código. La corrida sigue con el siguiente; cinco fallas
  seguidas antes de cualquier clic cortan la corrida. Volvé a ejecutar el mismo
  workbook y ese código se reintenta.
- **`ALERT: <código> skipped as not annullable ...`**: el detalle de ese código no
  ofrece `Anular`, así que SAP no permite anularlo. Queda registrado en `blocked`,
  la corrida sigue con el resto y en las próximas corridas ese código se omite sin
  abrir el detalle. Si querés reintentarlo, borrá el `.state.json` de ese workbook.
- **`agent-browser` no encontrado**: cerrá y abrí PowerShell de nuevo, o
  reinstalá Node.js.
