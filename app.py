import io
import re
import time
import zipfile
import requests
import streamlit as st

st.set_page_config(page_title="PDB Downloader", page_icon="🧬", layout="centered")
st.title("🧬 PDB Downloader & Ligand Report")
st.write("Descarga estructuras del Protein Data Bank y genera un reporte de ligandos cocristalizados.")

# Entrada: archivo .txt o texto directo
uploaded_file = st.file_uploader("Sube un archivo .txt con IDs PDB (separados por coma)", type=["txt"])
text_input = st.text_area("O pega los IDs aquí:", placeholder="1CJB, 1G1G, 1LF2\n2I7C, 2WWF")

def parse_pdb_ids(raw_text: str) -> list[str]:
    # Extrae IDs separados por comas, espacios o saltos de línea
    tokens = re.split(r"[,\s]+", raw_text.strip())
    return list(dict.fromkeys(t.upper() for t in tokens if t))

def download_pdb(pdb_id: str, retries: int = 2) -> tuple[str | None, str | None]:
    if not re.fullmatch(r"[A-Z0-9]{4}", pdb_id):
        return None, f"ID inválido: '{pdb_id}' (debe tener 4 caracteres alfanuméricos)."
    
    url = f"https://files.rcsb.org/download/{pdb_id}.pdb"
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code == 200:
                return resp.text, None
            elif resp.status_code == 404:
                return None, f"ID no encontrado en RCSB PDB: '{pdb_id}'."
            else:
                error_msg = f"HTTP {resp.status_code} para '{pdb_id}'."
        except requests.RequestException as e:
            error_msg = f"Error de red para '{pdb_id}': {e}"
        
        if attempt < retries:
            time.sleep(1)
    return None, f"Falló tras {retries} reintentos ({error_msg})"

def extract_ligands(pdb_text: str) -> list[str]:
    # Extrae códigos de residuos HETATM excluyendo agua (HOH)
    ligands = set()
    for line in pdb_text.splitlines():
        if line.startswith("HETATM"):
            res_name = line[17:20].strip()
            if res_name and res_name != "HOH":
                ligands.add(res_name)
    return sorted(ligands)

if st.button("Descargar y generar reporte", type="primary"):
    raw_data = ""
    if uploaded_file is not None:
        raw_data = uploaded_file.read().decode("utf-8", errors="ignore")
    elif text_input.strip():
        raw_data = text_input

    pdb_ids = parse_pdb_ids(raw_data)

    if not pdb_ids:
        st.error("No se encontraron IDs PDB. Sube un archivo .txt o escribe al menos un ID.")
        st.stop()

    progress = st.progress(0)
    downloaded_files = {}
    report_rows = []
    warnings = []

    for i, pdb_id in enumerate(pdb_ids):
        content, err = download_pdb(pdb_id, retries=2)
        if err:
            warnings.append(err)
        else:
            downloaded_files[f"{pdb_id}.pdb"] = content
            ligs = extract_ligands(content)
            lig_str = ", ".join(ligs) if ligs else "Ninguno"
            report_rows.append((pdb_id, len(ligs), lig_str))
        progress.progress((i + 1) / len(pdb_ids))

    for w in warnings:
        st.warning(w)

    if report_rows:
        # Generar reporte en Markdown
        md_lines = [
            "# Ligand Report\n",
            "| PDB ID | N° Ligandos | Ligandos (HETATM sin HOH) |",
            "| :--- | :---: | :--- |",
        ]
        for pdb_id, count, lig_str in report_rows:
            md_lines.append(f"| {pdb_id} | {count} | {lig_str} |")
        md_report = "\n".join(md_lines)

        st.success(f"Se descargaron {len(downloaded_files)} de {len(pdb_ids)} estructuras.")
        st.markdown(md_report)

        # Empaquetar todo en un ZIP en memoria
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname, fcontent in downloaded_files.items():
                zf.writestr(f"pdb_files/{fname}", fcontent)
            zf.writestr("pdb_files/ligand_report.md", md_report)

        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                "📄 Descargar ligand_report.md",
                data=md_report,
                file_name="ligand_report.md",
                mime="text/markdown",
            )
        with col2:
            st.download_button(
                "📦 Descargar todo (.zip)",
                data=zip_buffer.getvalue(),
                file_name="pdb_files.zip",
                mime="application/zip",
            )
