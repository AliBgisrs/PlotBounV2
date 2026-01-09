import streamlit as st
import numpy as np
import json
import math
import rasterio
from PIL import Image, ImageDraw, ImageFont
from streamlit_image_coordinates import streamlit_image_coordinates

# --- Page Configuration ---
st.set_page_config(layout="wide", page_title="Plot Boundary Delineation App")

def rotate_point(x, y, cx, cy, angle_deg):
    angle_rad = math.radians(angle_deg)
    nx = cx + (x - cx) * math.cos(angle_rad) - (y - cy) * math.sin(angle_rad)
    ny = cy + (x - cx) * math.sin(angle_rad) + (y - cy) * math.cos(angle_rad)
    return [nx, ny]

# --- Initialize Session State for Persistence ---
if 'img_pil' not in st.session_state:
    st.session_state.img_pil = None
if 'first_click' not in st.session_state:
    st.session_state.first_click = {"x": 100, "y": 100}
if 'saved_geojson' not in st.session_state:
    st.session_state.saved_geojson = None
if 'save_status' not in st.session_state:
    st.session_state.save_status = "🔴 No changes saved yet."

# --- Updated Title ---
st.title("🚜 Plot Boundary Delineation App")

# --- SIDEBAR: Configuration ---
with st.sidebar:
    # --- Developer Credit ---
    st.markdown("### **Developed by Ali Bazrafkan**")
    st.markdown("---")
    
    st.header("1. Field Setup")
    uploaded_file = st.file_uploader("Upload Image", type=["jpg", "jpeg", "png", "tif", "tiff"])
    
    h_dir = st.selectbox("Horizontal Growth", ["To the Right (East)", "To the Left (West)"])
    v_dir = st.selectbox("Vertical Growth", ["Downward (South)", "Upward (North)"])
    mx, my = (1 if "Right" in h_dir else -1), (1 if "Down" in v_dir else -1)

    st.header("2. Trials & Labels")
    num_trials = st.number_input("Number of Trials", 1, 50, 1, step=1)
    trial_start_ids = [st.number_input(f"Trial {i+1} Start ID", value=100+(i*100), step=1, key=f"ts_{i}") for i in range(num_trials)]
    order = st.radio("Labeling Order", ["Straight", "Serpentine"])
    
    st.header("3. Geometry")
    rows_per_trial = st.number_input("Rows per Trial", 1, 100, 5, step=1)
    cols = st.number_input("Total Columns", 1, 100, 5, step=1)
    pw, ph = st.number_input("Plot Width (px)", 1, 2000, 60), st.number_input("Plot Height (px)", 1, 2000, 40)
    de, dn = st.number_input("E-W Gap (px)", 0, 1000, 20), st.number_input("N-S Gap (px)", 0, 1000, 20)
    trial_gap = st.number_input("Distance Between Trials (px)", 0, 2000, 100, step=5)
    angle = st.number_input("Grid Rotation (°)", -360.0, 360.0, 0.0, step=0.1)

    st.markdown("---")
    st.header("🛠️ Column-Strip Editor")
    enable_col_edit = st.checkbox("Apply Shift to Entire Columns")
    col_shift_x, col_shift_y = 0, 0
    col_angle = angle # Default to main grid angle
    target_cols = set()

    if enable_col_edit:
        e_start_id = st.number_input("Start ID for Column", value=100, step=1)
        e_end_id = st.number_input("End ID for Column", value=105, step=1)
        col_shift_x = st.number_input("Shift X (px)", value=0, step=1)
        col_shift_y = st.number_input("Shift Y (px)", value=0, step=1)
        col_angle = st.number_input("Column Specific Rotation (°)", -360.0, 360.0, angle, step=0.1)

if uploaded_file:
    if st.session_state.img_pil is None or uploaded_file.name != st.session_state.get('last_file'):
        st.session_state.img_pil = Image.open(uploaded_file).convert("RGB")
        st.session_state.last_file = uploaded_file.name
        if uploaded_file.name.lower().endswith(('.tif', '.tiff')):
            with rasterio.open(uploaded_file) as src:
                st.session_state.transform = src.transform
                st.session_state.crs = src.crs.to_string() if src.crs else "EPSG:4326"

    # --- PROCESSING LOGIC ---
    sx, sy = st.session_state.first_click["x"], st.session_state.first_click["y"]
    
    # Identify target columns first
    if enable_col_edit:
        for t_idx in range(num_trials):
            cid = trial_start_ids[t_idx]
            for r in range(rows_per_trial):
                for c in range(cols):
                    if e_start_id <= cid <= e_end_id:
                        target_cols.add((cols - 1 - c) if (order == "Serpentine" and r % 2 != 0) else c)
                    cid += 1

    final_plots, geojson_features = [], []
    total_y_offset = 0
    for t_idx in range(num_trials):
        cid = trial_start_ids[t_idx]
        for r in range(rows_per_trial):
            is_rev = (order == "Serpentine" and r % 2 != 0)
            for c in range(cols):
                coord_c = (cols - 1 - c) if is_rev else c
                is_strip_edited = coord_c in target_cols
                
                # Determine which angle to use for this specific plot
                current_angle = col_angle if is_strip_edited else angle
                
                bx = sx + (coord_c * (pw + de) * mx) + (col_shift_x if is_strip_edited else 0)
                by = sy + (total_y_offset + (r * (ph + dn))) * my + (col_shift_y if is_strip_edited else 0)

                if mx == -1: bx -= pw
                if my == -1: by -= ph

                corners_px = [
                    rotate_point(bx, by, sx, sy, current_angle), 
                    rotate_point(bx+pw, by, sx, sy, current_angle),
                    rotate_point(bx+pw, by+ph, sx, sy, current_angle), 
                    rotate_point(bx, by+ph, sx, sy, current_angle)
                ]
                
                geo_poly = []
                for px_x, px_y in corners_px:
                    if 'transform' in st.session_state:
                        lon, lat = st.session_state.transform * (px_x, px_y)
                        geo_poly.append([lon, lat])
                    else:
                        geo_poly.append([px_x, px_y])
                geo_poly.append(geo_poly[0])

                final_plots.append({
                    "poly": corners_px, 
                    "id": cid, 
                    "center": rotate_point(bx+pw/2, by+ph/2, sx, sy, current_angle), 
                    "is_edit": is_strip_edited
                })
                geojson_features.append({
                    "type": "Feature", 
                    "properties": {"ID": cid, "Trial": t_idx + 1}, 
                    "geometry": {"type": "Polygon", "coordinates": [geo_poly]}
                })
                cid += 1
        total_y_offset += (rows_per_trial * (ph + dn)) + trial_gap

    # --- UI LAYOUT ---
    v1, v2 = st.columns(2)
    with v1:
        st.subheader("1. Interactive Map")
        val = streamlit_image_coordinates(st.session_state.img_pil, key="coords")
        if val: st.session_state.first_click = val

    with v2:
        st.subheader("2. Result & Persistence")
        
        # SAVE BUTTON
        if st.button("💾 Save Current Configuration", use_container_width=True):
            st.session_state.saved_geojson = {"type": "FeatureCollection", "features": geojson_features}
            st.session_state.save_status = "🟢 Configuration Saved and Ready for Export!"
            st.toast("Progress Saved!")

        st.info(st.session_state.save_status)

        res_img = st.session_state.img_pil.copy()
        draw = ImageDraw.Draw(res_img)
        try: font = ImageFont.truetype("arial.ttf", max(10, int(ph/3)))
        except: font = ImageFont.load_default()

        for item in final_plots:
            color = "#FFFF00" if item["is_edit"] else "#FF0000"
            draw.polygon([tuple(p) for p in item["poly"]], outline=color, width=3)
            draw.text(item["center"], str(item["id"]), fill="white", font=font, anchor="mm")

        # Display Result
        all_x = [p[0] for itm in final_plots for p in itm["poly"]]
        all_y = [p[1] for itm in final_plots for p in itm["poly"]]
        if all_x:
            crop_box = (max(0, min(all_x)-100), max(0, min(all_y)-100), min(res_img.width, max(all_x)+100), min(res_img.height, max(all_y)+100))
            st.image(res_img.crop(crop_box), use_container_width=True)
        
        # EXPORT BUTTON (Only works if saved)
        if st.session_state.saved_geojson:
            st.download_button("📤 Export SAVED GeoJSON", json.dumps(st.session_state.saved_geojson, indent=2), "plots_final.json", use_container_width=True)
        else:
            st.button("📤 Export SAVED GeoJSON (Save First)", disabled=True, use_container_width=True)