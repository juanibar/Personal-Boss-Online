
import os
import uuid
import datetime as dt
from typing import List, Dict, Set, Optional

import streamlit as st

try:
    from supabase import create_client, Client
except Exception as e:
    st.error("Falta la librería 'supabase'. Agregá 'supabase' a requirements.txt")
    raise

# ---------------------------- CONFIG ---------------------------- #

st.set_page_config(page_title="Personal Boss (Web)", layout="wide")

SUPABASE_URL = st.secrets.get("SUPABASE_URL") or os.environ.get("SUPABASE_URL")
SUPABASE_KEY = st.secrets.get("SUPABASE_ANON_KEY") or os.environ.get("SUPABASE_ANON_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    st.error("Faltan credenciales de Supabase. Configurá SUPABASE_URL y SUPABASE_ANON_KEY en Secrets o variables de entorno.")
    st.stop()

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# ---------------------------- HELPERS ---------------------------- #

def iso_now() -> str:
    return dt.datetime.utcnow().isoformat() + "Z"

def fetch_projects(search: str = "") -> List[dict]:
    q = supabase.table("projects").select("*").eq("deleted", False).order("created_at", desc=False)
    data = q.execute().data or []
    if search:
        s = search.strip().lower()
        data = [p for p in data if s in (p.get("name") or "").lower()]
    return data

def create_project(name: str) -> Optional[dict]:
    payload = {"name": name.strip()}
    res = supabase.table("projects").insert(payload).execute()
    return (res.data or [None])[0]

def rename_project(uuid_: str, new_name: str):
    supabase.table("projects").update({"name": new_name.strip()}).eq("uuid", uuid_).execute()

def soft_delete_project(uuid_: str):
    # marcar proyecto borrado y acciones asociadas borradas
    supabase.table("projects").update({"deleted": True}).eq("uuid", uuid_).execute()
    supabase.table("actions").update({"deleted": True}).eq("project_uuid", uuid_).execute()

def fetch_tags(search: str = "") -> List[dict]:
    data = supabase.table("tags").select("*").eq("deleted", False).order("name", desc=False).execute().data or []
    if search:
        s = search.strip().lower()
        data = [t for t in data if s in (t.get("name") or "").lower()]
    return data

def create_tag(name: str) -> Optional[dict]:
    payload = {"name": name.strip()}
    res = supabase.table("tags").insert(payload).execute()
    return (res.data or [None])[0]

def rename_tag(uuid_: str, new_name: str):
    supabase.table("tags").update({"name": new_name.strip()}).eq("uuid", uuid_).execute()

def soft_delete_tag(uuid_: str):
    supabase.table("tags").update({"deleted": True}).eq("uuid", uuid_).execute()
    # opcional: limpiar relaciones
    supabase.table("action_tags").delete().eq("tag_uuid", uuid_).execute()

def fetch_actions(project_uuid: str) -> List[dict]:
    data = supabase.table("actions").select("*").eq("deleted", False).eq("project_uuid", project_uuid)\
        .order("is_complete", desc=False).order("created_at", desc=False).execute().data or []
    return data

def create_action(project_uuid: str, description: str) -> Optional[dict]:
    payload = {
        "project_uuid": project_uuid,
        "description": description.strip(),
        "is_complete": False,
        "created_at": iso_now(),
    }
    res = supabase.table("actions").insert(payload).execute()
    return (res.data or [None])[0]

def update_action(uuid_: str, description: Optional[str] = None, is_complete: Optional[bool] = None):
    patch = {}
    if description is not None:
        patch["description"] = description.strip()
    if is_complete is not None:
        patch["is_complete"] = bool(is_complete)
    if not patch:
        return
    supabase.table("actions").update(patch).eq("uuid", uuid_).execute()

def soft_delete_action(uuid_: str):
    supabase.table("actions").update({"deleted": True}).eq("uuid", uuid_).execute()
    supabase.table("action_tags").delete().eq("action_uuid", uuid_).execute()

def get_action_tags(action_uuid: str) -> Set[str]:
    rows = supabase.table("action_tags").select("*").eq("action_uuid", action_uuid).execute().data or []
    return {r["tag_uuid"] for r in rows}

def set_action_tags(action_uuid: str, new_tag_uuid_set: Set[str]):
    current = get_action_tags(action_uuid)
    to_add = new_tag_uuid_set - current
    to_del = current - new_tag_uuid_set
    if to_add:
        supabase.table("action_tags").insert([{"action_uuid": action_uuid, "tag_uuid": t} for t in to_add]).execute()
    for t in to_del:
        supabase.table("action_tags").delete().eq("action_uuid", action_uuid).eq("tag_uuid", t).execute()

def fetch_pending_actions() -> List[dict]:
    return supabase.table("actions").select("*")\
        .eq("deleted", False).eq("is_complete", False)\
        .order("created_at", desc=False).execute().data or []

def fetch_action_tags_map_for_actions(action_uuids: List[str]) -> Dict[str, Set[str]]:
    if not action_uuids:
        return {}
    rows = supabase.table("action_tags").select("action_uuid,tag_uuid").in_("action_uuid", action_uuids).execute().data or []
    out: Dict[str, Set[str]] = {}
    for r in rows:
        out.setdefault(r["action_uuid"], set()).add(r["tag_uuid"])
    for a in action_uuids:
        out.setdefault(a, set())
    return out

def actions_matching_all_tags(selected_tag_uuids: Set[str]) -> List[dict]:
    """Devuelve acciones pendientes que contienen *todas* las etiquetas seleccionadas."""
    if not selected_tag_uuids:
        return fetch_pending_actions()
    actions = fetch_pending_actions()
    a_uuids = [a["uuid"] for a in actions]
    amap = fetch_action_tags_map_for_actions(a_uuids)
    need = set(selected_tag_uuids)
    matches = [a for a in actions if need.issubset(amap.get(a["uuid"], set()))]
    return matches

# ---------------------------- UI ---------------------------- #

st.title("👔 Personal Boss (Web)")

col_left, col_mid, col_right = st.columns([1.2, 1.8, 1.2])

# ------------- LEFT: Projects ------------- #
with col_left:
    st.subheader("Proyectos")

    proj_search = st.text_input("Buscar proyecto", key="proj_search")
    projects = fetch_projects(proj_search)

    # Selección de proyecto
    proj_options = {p["uuid"]: p["name"] for p in projects}
    sel_proj_uuid = st.selectbox(
        "Seleccioná un proyecto",
        options=list(proj_options.keys()) if proj_options else [None],
        format_func=lambda u: proj_options.get(u, "—") if u else "—",
        key="sel_proj"
    )

    with st.expander("Nuevo proyecto"):
        new_name = st.text_input("Nombre del proyecto", key="new_proj_name")
        if st.button("Crear proyecto", key="btn_create_proj"):
            if new_name.strip():
                try:
                    create_project(new_name.strip())
                    st.success("Proyecto creado.")
                    st.experimental_rerun()
                except Exception as e:
                    st.error(f"Error creando proyecto: {e}")

    if sel_proj_uuid:
        st.write("---")
        rn = st.text_input("Renombrar", value=proj_options[sel_proj_uuid], key="rn_proj_name")
        c1, c2 = st.columns(2)
        if c1.button("Guardar nombre", key="btn_rename_proj"):
            try:
                rename_project(sel_proj_uuid, rn)
                st.success("Proyecto renombrado.")
                st.experimental_rerun()
            except Exception as e:
                st.error(f"Error renombrando: {e}")
        if c2.button("Eliminar proyecto", help="Borrado lógico", key="btn_delete_proj"):
            try:
                soft_delete_project(sel_proj_uuid)
                st.success("Proyecto eliminado (lógico).")
                st.experimental_rerun()
            except Exception as e:
                st.error(f"Error eliminando: {e}")

# ------------- MID: Actions of selected project ------------- #
with col_mid:
    st.subheader("Acciones del proyecto")
    if not sel_proj_uuid:
        st.info("Seleccioná un proyecto para ver sus acciones.")
    else:
        actions = fetch_actions(sel_proj_uuid)
        tags_all = fetch_tags()
        tag_name_by_uuid = {t["uuid"]: t["name"] for t in tags_all}

        # Crear acción
        with st.expander("Nueva acción", expanded=False):
            na_desc = st.text_input("Descripción", key="na_desc")
            na_tags = st.multiselect("Etiquetas", options=[t["uuid"] for t in tags_all],
                                     format_func=lambda u: tag_name_by_uuid.get(u, u),
                                     key="na_tags")
            if st.button("Agregar acción", key="btn_add_action"):
                if na_desc.strip():
                    try:
                        new_act = create_action(sel_proj_uuid, na_desc.strip())
                        # Asignar etiquetas
                        if new_act and na_tags:
                            set_action_tags(new_act["uuid"], set(na_tags))
                        st.success("Acción creada.")
                        st.experimental_rerun()
                    except Exception as e:
                        st.error(f"Error creando acción: {e}")

        # Listado/edición rápida de acciones
        if not actions:
            st.write("No hay acciones.")
        else:
            for a in actions:
                with st.container(border=True):
                    cols = st.columns([0.8, 4, 2.2, 1.4])
                    with cols[0]:
                        new_state = st.checkbox("Completada", value=a["is_complete"], key=f"chk_{a['uuid']}")
                        if new_state != a["is_complete"]:
                            try:
                                update_action(a["uuid"], is_complete=new_state)
                                st.success("Estado actualizado.")
                                st.experimental_rerun()
                            except Exception as e:
                                st.error(f"Error actualizando: {e}")
                    with cols[1]:
                        new_desc = st.text_input("Descripción", value=a["description"], key=f"desc_{a['uuid']}")
                    with cols[2]:
                        # etiquetas de la acción
                        act_tags = list(get_action_tags(a["uuid"]))
                        new_sel = st.multiselect(
                            "Etiquetas",
                            options=[t["uuid"] for t in tags_all],
                            default=act_tags,
                            format_func=lambda u: tag_name_by_uuid.get(u, u),
                            key=f"tags_{a['uuid']}"
                        )
                    with cols[3]:
                        if st.button("Guardar", key=f"save_{a['uuid']}"):
                            try:
                                update_action(a["uuid"], description=new_desc)
                                set_action_tags(a["uuid"], set(new_sel))
                                st.success("Acción actualizada.")
                                st.experimental_rerun()
                            except Exception as e:
                                st.error(f"Error: {e}")
                        del_btn = st.button("Borrar", key=f"del_{a['uuid']}")
                        if del_btn:
                            try:
                                soft_delete_action(a["uuid"])
                                st.success("Acción eliminada (lógico).")
                                st.experimental_rerun()
                            except Exception as e:
                                st.error(f"Error: {e}")

# ------------- RIGHT: Tags & Global filter ------------- #
with col_right:
    st.subheader("Etiquetas")

    tag_search = st.text_input("Buscar etiqueta", key="tag_search")
    tags = fetch_tags(tag_search)
    tag_opts = {t["uuid"]: t["name"] for t in tags}

    with st.expander("Nueva etiqueta"):
        tname = st.text_input("Nombre", key="new_tag_name")
        if st.button("Crear etiqueta", key="btn_create_tag"):
            if tname.strip():
                try:
                    create_tag(tname.strip())
                    st.success("Etiqueta creada.")
                    st.experimental_rerun()
                except Exception as e:
                    st.error(f"Error creando etiqueta: {e}")

    if tags:
        sel_tag_for_edit = st.selectbox("Editar etiqueta", options=[None] + list(tag_opts.keys()),
                                        format_func=lambda u: tag_opts.get(u, "—") if u else "—",
                                        key="sel_tag_edit")
        if sel_tag_for_edit:
            rn = st.text_input("Renombrar", value=tag_opts[sel_tag_for_edit], key="rn_tag_name")
            c1, c2 = st.columns(2)
            if c1.button("Guardar nombre", key="btn_rename_tag"):
                try:
                    rename_tag(sel_tag_for_edit, rn)
                    st.success("Etiqueta renombrada.")
                    st.experimental_rerun()
                except Exception as e:
                    st.error(f"Error renombrando etiqueta: {e}")
            if c2.button("Eliminar etiqueta", key="btn_delete_tag"):
                try:
                    soft_delete_tag(sel_tag_for_edit)
                    st.success("Etiqueta eliminada (lógico).")
                    st.experimental_rerun()
                except Exception as e:
                    st.error(f"Error eliminando etiqueta: {e}")

    st.write("---")
    st.subheader("Filtro global por etiquetas")

    # Usamos el set de todas las etiquetas (no sólo las filtradas)
    all_tags = fetch_tags("")
    all_tag_map = {t["uuid"]: t["name"] for t in all_tags}

    selected_global_tags = st.multiselect(
        "Etiquetas para filtrar",
        options=list(all_tag_map.keys()),
        format_func=lambda u: all_tag_map.get(u, u),
        key="global_tags"
    )

    c1, c2 = st.columns(2)
    if c1.button("Siguiente acción"):
        try:
            matches = actions_matching_all_tags(set(selected_global_tags))
            if not matches:
                st.info("Sin resultados.")
            else:
                # la siguiente acción = la más antigua por created_at
                next_action = sorted(matches, key=lambda a: a.get("created_at") or "")[0]
                # mostrar con info básica
                st.success(f"Proyecto: {next_action.get('project_uuid')} | Acción: {next_action.get('description')}")
        except Exception as e:
            st.error(f"Error: {e}")

    if c2.button("Ver acciones coincidentes"):
        try:
            matches = actions_matching_all_tags(set(selected_global_tags))
            if not matches:
                st.info("Sin resultados.")
            else:
                # enriquecer con nombres de proyecto y etiquetas
                # map project uuid -> name
                projs_all = fetch_projects("")
                proj_name = {p["uuid"]: p["name"] for p in projs_all}
                # tags por acción
                a_uuids = [a["uuid"] for a in matches]
                amap = fetch_action_tags_map_for_actions(a_uuids)

                rows = []
                for a in matches:
                    tnames = [all_tag_map.get(tu, tu) for tu in sorted(list(amap.get(a["uuid"], set())))]
                    rows.append({
                        "Proyecto": proj_name.get(a["project_uuid"], a["project_uuid"]),
                        "Acción": a["description"],
                        "Completada": "Sí" if a["is_complete"] else "No",
                        "Creada": a.get("created_at", ""),
                        "Etiquetas": ", ".join(tnames)
                    })
                st.dataframe(rows, use_container_width=True)
        except Exception as e:
            st.error(f"Error: {e}")
