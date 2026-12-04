import io
import re
import time
import zipfile
import requests
import streamlit as st

st.set_page_config(page_title="Buscador de proteinas en PDB", page_icon="🧬", layout="centered")
st.title("🧬 Buscador de proteinas en PDB")
st.write("Busca proteínas por nombre en el Protein Data Bank, descarga sus estructuras y genera un reporte de ligandos.")
st.write("Autor: Dr. Jesus Alvarado")

# Inicializar estado de sesión para conservar los resultados de búsqueda
if "found_ids" not in st.session_state:
    st.session_state.found_ids = []
if "total_count" not in st.session_state:
    st.session_state.total_count = 0
if "last_query" not in st.session_state:
    st.session_state.last_query = ""

def search_pdb_by_name(protein_name: str, max_results: int = 10) -> tuple[list[str], int, str | None]:
    url = "https://search.rcsb.org/rcsbsearch/v2/query"
    payload = {
        "query": {
            "type": "terminal",
            "service": "full_text",
            "parameters": {
                "value": protein_name.strip()
            }
        },
        "return_type": "entry",
        "request_options": {
            "paginate": {
                "start": 0,
                "rows": max_results
            },
            "scoring_strategy": "combined"
        }
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.status_code == 204:
            return [], 0, None  # Sin resultados
        if resp.status_code == 200:
            data = resp.json()
            ids = [item["identifier"] for item in data.get("result_set", [])]
            total = data.get("total_count", len(ids))
            return ids, total, None
        return [], 0, f"Error HTTP {resp.status_code} al consultar RCSB PDB."
    except requests.RequestException as e:
        return [], 0, f"Error de conexión con RCSB PDB: {e}"

def download_pdb(pdb_id: str, retries: int = 2) -> tuple[str | None, str | None]:
    if not re.fullmatch(r"[A-Z0-9]{4}", pdb_id):
        return None, f"ID inválido: '{pdb_id}'."
    
    url = f"https://files.rcsb.org/download/{pdb_id}.pdb"
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code == 200:
                return resp.text, None
            elif resp.status_code == 404:
                return None, f"Archivo .pdb no disponible para '{pdb_id}' (puede que solo exista en formato mmCIF)."
            else:
                error_msg = f"HTTP {resp.status_code} para '{pdb_id}'."
        except requests.RequestException as e:
            error_msg = f"Error de red para '{pdb_id}': {e}"
        
        if attempt < retries:
            time.sleep(1)
    return None, f"Falló tras {retries} reintentos ({error_msg})"

def extract_ligands(pdb_text: str) -> list[str]:
    ligands = set()
    for line in pdb_text.splitlines():
        if line.startswith("HETATM"):
            res_name = line[17:20].strip()
            if res_name and res_name != "HOH":
                ligands.add(res_name)
    return sorted(ligands)

# --- PASO 1: Búsqueda en RCSB PDB ---
col_input, col_limit = st.columns([3, 1])
with col_input:
    protein_query = st.text_input(
        "Nombre de la proteína:",
        placeholder="Ej: plasmepsin, acetylcholinesterase, insulin"
    )
with col_limit:
    max_results = st.number_input("Máx. resultados", min_value=1, max_value=50, value=10, step=1)

if st.button("🔍 Buscar en RCSB PDB", type="primary"):
    if not protein_query.strip():
        st.error("Escribe el nombre de una proteína para buscar.")
    else:
        with st.spinner(f"Buscando '{protein_query}' en el Protein Data Bank..."):
            ids, total, err = search_pdb_by_name(protein_query, int(max_results))
        if err:
            st.error(err)
        elif not ids:
            st.warning(f"No se encontraron estructuras para '{protein_query}'.")
            st.session_state.found_ids = []
            st.session_state.total_count = 0
        else:
            st.session_state.found_ids = ids
            st.session_state.total_count = total
            st.session_state.last_query = protein_query

# --- PASO 2: Selección y descarga ---
if st.session_state.found_ids:
    st.divider()
    st.info(
        f"Se encontraron **{st.session_state.total_count}** estructuras para "
        f"**'{st.session_state.last_query}'**. Mostrando las primeras **{len(st.session_state.found_ids)}**:"
    )

    selected_ids = st.multiselect(
        "Códigos PDB a descargar (puedes quitar los que no necesites):",
        options=st.session_state.found_ids,
        default=st.session_state.found_ids,
    )

    if st.button("⬇️ Descargar seleccionados y generar reporte"):
        if not selected_ids:
            st.error("Selecciona al menos un código PDB.")
            st.stop()

        progress = st.progress(0)
        downloaded_files = {}
        report_rows = []
        warnings = []

        for i, pdb_id in enumerate(selected_ids):
            content, err = download_pdb(pdb_id, retries=2)
            if err:
                warnings.append(err)
            else:
                downloaded_files[f"{pdb_id}.pdb"] = content
                ligs = extract_ligands(content)
                lig_str = ", ".join(ligs) if ligs else "Ninguno"
                report_rows.append((pdb_id, len(ligs), lig_str))
            progress.progress((i + 1) / len(selected_ids))

        for w in warnings:
            st.warning(w)

        if report_rows:
            md_lines = [
                f"# Ligand Report: {st.session_state.last_query}\n",
                "| PDB ID | N° Ligandos | Ligandos (HETATM sin HOH) |",
                "| :--- | :---: | :--- |",
            ]
            for pdb_id, count, lig_str in report_rows:
                md_lines.append(f"| {pdb_id} | {count} | {lig_str} |")
            md_report = "\n".join(md_lines)

            st.success(f"Se descargaron {len(downloaded_files)} de {len(selected_ids)} estructuras.")
            st.markdown(md_report)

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
