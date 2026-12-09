"""
Modul OMR Format Tabel Bergaris v3.0 (High-Precision Grid-Fit + Per-Column Baseline Subtraction)
Dirancang khusus untuk LJK konvensional berbentuk tabel grid (tanpa 4 Corner Marker) dengan akurasi tinggi:
1. Padding aman saat Perspective Warp agar garis luar tabel tidak pernah terpotong.
2. Grid-Fitting Matematis (Origin + Step Optimization) + Local Snap untuk garis baris & kolom:
   kebal terhadap garis putus-putus, fotokopi pudar, atau coretan yang menabrak garis.
3. Per-Column Baseline Subtraction (Kalibrasi Otomatis per Huruf A, B, C, D, E):
   menghapus kontribusi huruf cetak 'A'-'E' secara matematis sehingga yang tersisa MURNI coretan pena/pensil siswa
   — sangat peka terhadap coretan sangat tipis sekaligus tidak salah membaca huruf cetak tebal!
4. Deteksi Confidence / Keraguan (low_confidence) agar guru langsung tahu nomor mana yang perlu verifikasi manual.
"""

import cv2
import numpy as np


def order_points(pts):
    """Mengurutkan 4 titik koordinat menjadi [TL, TR, BR, BL]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]   # Top-Left
    rect[2] = pts[np.argmax(s)]   # Bottom-Right

    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # Top-Right
    rect[3] = pts[np.argmax(diff)]  # Bottom-Left
    return rect


def get_quad_from_contour(cnt):
    """
    Mengekstrak 4 sudut paling presisi (TL, TR, BR, BL) dari kontur blok tabel.
    Menggunakan approxPolyDP (4 sudut) jika poligon tegas, atau minAreaRect agar
    presisi 100% meskipun foto miring 4-15 derajat!
    """
    hull = cv2.convexHull(cnt)
    peri = cv2.arcLength(hull, True)
    approx = cv2.approxPolyDP(hull, 0.025 * peri, True)
    if len(approx) == 4:
        pts = approx.reshape(4, 2).astype("float32")
        return order_points(pts)
    rect = cv2.minAreaRect(hull)
    box = cv2.boxPoints(rect).astype("float32")
    return order_points(box)


def expand_quad(quad, margin_ratio=0.025):
    """Memperluas sedikit 4 sudut tabel ke luar agar garis tepi luar tabel utuh 100% saat di-warp."""
    center = np.mean(quad, axis=0)
    expanded = center + (quad - center) * (1.0 + margin_ratio)
    return expanded.astype("float32")


def find_table_blocks(image, expected_tables=2):
    """
    Mendeteksi blok-blok tabel pilihan ganda bergaris penuh pada foto LJK.
    Mengembalikan list dict blok tabel terurut dari kiri ke kanan.
    """
    img_h, img_w = image.shape[:2]
    total_area = float(img_h * img_w)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # CLAHE khusus untuk menajamkan garis tabel pada foto redup / fotokopi pudar
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    gray_eq = clahe.apply(gray)
    blur = cv2.GaussianBlur(gray_eq, (3, 3), 0)

    block_size = max(15, int(min(img_h, img_w) * 0.025) | 1)
    thresh = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 7
    )
    # Tebalkan sangat tipis (2x2) agar garis miring hingga +-6 derajat tetap terbaca tanpa menggabungkan antar tabel
    thresh_thick = cv2.dilate(thresh, np.ones((2, 2), np.uint8), iterations=1)

    h_len = max(16, int(img_w * 0.032))
    v_len = max(16, int(img_h * 0.022))

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

    h_lines = cv2.morphologyEx(thresh_thick, cv2.MORPH_OPEN, h_kernel, iterations=1)
    v_lines = cv2.morphologyEx(thresh_thick, cv2.MORPH_OPEN, v_kernel, iterations=1)

    intersections = cv2.bitwise_and(
        cv2.dilate(h_lines, np.ones((3, 3), np.uint8), iterations=1),
        cv2.dilate(v_lines, np.ones((3, 3), np.uint8), iterations=1)
    )

    grid = cv2.add(h_lines, v_lines)
    close_k = max(3, int(min(img_h, img_w) * 0.005))
    grid = cv2.dilate(grid, np.ones((close_k, close_k), np.uint8), iterations=1)
    grid = cv2.morphologyEx(grid, cv2.MORPH_CLOSE, np.ones((close_k * 2, close_k * 2), np.uint8))

    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area < total_area * 0.012 or area > total_area * 0.48:
            continue

        x, y, w, h = cv2.boundingRect(c)
        rect_area = float(w * h)
        fill_ratio = area / rect_area if rect_area > 0 else 0
        aspect = float(w) / float(h)

        if fill_ratio < 0.55 or not (0.35 <= aspect <= 2.5):
            continue

        inter_roi = intersections[y:y + h, x:x + w]
        num_labels, _ = cv2.connectedComponents(inter_roi)
        num_intersections = num_labels - 1

        if num_intersections >= 15:
            # Cari kontur garis asli yang paling ketat di dalam ROI agar sudut tidak mengembang terlalu jauh
            quad = get_quad_from_contour(c)
            candidates.append({
                "quad": quad,
                "bbox": (x, y, w, h),
                "area": area,
                "intersections": num_intersections,
                "cx": x + w / 2.0,
                "cy": y + h / 2.0
            })

    if len(candidates) < expected_tables:
        raise ValueError(
            f"Gagal mendeteksi {expected_tables} tabel pilihan ganda. "
            f"Hanya ditemukan {len(candidates)} blok tabel. Pastikan foto LJK jelas, tidak terpotong, dan bergaris tabel."
        )

    candidates.sort(key=lambda item: (item["intersections"], item["area"]), reverse=True)
    selected = candidates[:expected_tables]
    selected.sort(key=lambda item: item["cx"])
    return selected


def warp_table(image, quad, target_w=560, target_h=660):
    """Meluruskan satu blok tabel dengan sedikit padding luar agar seluruh garis batas luar utuh."""
    src = expand_quad(quad, margin_ratio=0.03)
    dst = np.array([
        [0, 0],
        [target_w - 1, 0],
        [target_w - 1, target_h - 1],
        [0, target_h - 1]
    ], dtype="float32")
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(image, M, (target_w, target_h), flags=cv2.INTER_CUBIC)
    return warped, M


def fit_grid_lines_1d(binary_lines, axis, expected_count, total_len):
    """
    Mencari posisi tepat (expected_count + 1) garis grid menggunakan Grid-Fitting Matematis:
    1. Proyeksi 1D + smoothing ringan untuk profil energi garis.
    2. Cari pasangan (start, end) yang memaksimalkan total energi pada titik-titik garis merata.
    3. Lakukan local peak snap (+- 12% ukuran sel) untuk tiap garis agar presisi mengikuti kelengkungan kertas!
    """
    proj = np.sum(binary_lines > 0, axis=axis).astype("float32")
    if proj.max() <= 0:
        return np.linspace(0, total_len - 1, expected_count + 1).astype(int).tolist()

    # Normalisasi & haluskan sedikit (radius 2 piksel) untuk puncak yang stabil
    kernel = np.array([0.15, 0.25, 0.4, 0.25, 0.15], dtype="float32")
    smooth = np.convolve(proj, kernel, mode="same")
    smooth /= max(float(smooth.max()), 1.0)

    # Cari batas awal dan akhir yang memiliki energi garis nyata (> 0.22)
    strong_idx = np.where(smooth >= 0.22)[0]
    if len(strong_idx) >= 2:
        min_edge = int(strong_idx[0])
        max_edge = int(strong_idx[-1])
    else:
        min_edge, max_edge = 0, total_len - 1

    # Grid search cepat di sekitar (min_edge, max_edge) untuk menemukan kecocokan grid terbaik
    best_score = -1.0
    best_start, best_end = float(min_edge), float(max_edge)

    search_margin = max(6, int(total_len * 0.04))
    start_candidates = np.linspace(max(0, min_edge - search_margin), min(total_len * 0.15, min_edge + search_margin), 13)
    end_candidates = np.linspace(max(total_len * 0.85, max_edge - search_margin), min(total_len - 1, max_edge + search_margin), 13)

    ks = np.linspace(0.0, 1.0, expected_count + 1)
    for s_val in start_candidates:
        for e_val in end_candidates:
            if (e_val - s_val) < total_len * 0.70:
                continue
            pts = np.clip(np.round(s_val + ks * (e_val - s_val)).astype(int), 0, total_len - 1)
            score = float(np.sum(smooth[pts]))
            if score > best_score:
                best_score = score
                best_start, best_end = float(s_val), float(e_val)

    # Local peak snap untuk setiap garis (menyesuaikan jika kertas sedikit melengkung)
    step = (best_end - best_start) / float(expected_count)
    snap_radius = max(2, int(step * 0.16))
    snapped = []
    for k in range(expected_count + 1):
        ideal = int(round(best_start + k * step))
        lo = max(0, ideal - snap_radius)
        hi = min(total_len - 1, ideal + snap_radius)
        window = smooth[lo:hi + 1]
        if window.max() >= 0.18:
            best_local = lo + int(np.argmax(window))
            snapped.append(best_local)
        else:
            snapped.append(ideal)

    # Pastikan urutan garis selalu naik secara monoton
    for i in range(1, len(snapped)):
        if snapped[i] <= snapped[i - 1] + 4:
            snapped[i] = min(total_len - 1, snapped[i - 1] + int(step))

    return snapped


def grade_table_exam(
    image,
    answer_key,
    total_questions=30,
    num_tables=2,
    num_options=5,
    has_header_row=True,
    has_no_col=True,
    threshold_cross=0.14,
    points_per_question=None,
    sensitivity="high"
):
    """
    Mengoreksi LJK Format Tabel Bergaris dengan:
    - Grid-Fitting Matematis (presisi tinggi meski garis pudar/terputus)
    - Per-Column Baseline Subtraction (menghapus huruf cetak A-E secara otomatis)
    - Multi-feature ink scoring (intensitas + cakupan piksel pena)
    """
    options = ["A", "B", "C", "D", "E"][:num_options]
    rows_per_table = int(np.ceil(total_questions / float(num_tables)))
    total_grid_rows = rows_per_table + (1 if has_header_row else 0)
    total_grid_cols = num_options + (1 if has_no_col else 0)

    # Perkecil foto beresolusi sangat besar (12MP+) agar hemat RAM & cepat di cloud
    max_dim = 1400
    ih, iw = image.shape[:2]
    if max(ih, iw) > max_dim:
        scale = max_dim / float(max(ih, iw))
        image = cv2.resize(image, (int(iw * scale), int(ih * scale)), interpolation=cv2.INTER_AREA)

    # 1. Deteksi blok-blok tabel PG
    table_blocks = find_table_blocks(image, expected_tables=num_tables)

    annotated = image.copy()
    student_answers = {}
    detailed_scores = {}
    low_confidence_qs = []
    cancelled_info = []

    num_correct = 0
    num_incorrect = 0
    num_blank = 0
    num_invalid = 0

    target_w = 560
    target_h = max(500, total_grid_rows * 42)

    # Parameter sensitivitas untuk Net Score (setelah baseline huruf cetak A-E dikurangi!)
    # v5.0: lebih peka terhadap coretan 1 garis tipis ('/', 'v') & deteksi 2 kotak terisi agar ralat '=' & ganda tidak terlewat
    if sensitivity == "high":
        min_net_score = 0.026
        min_margin_ratio = 1.25
        second_mark_thresh = 0.048
    elif sensitivity == "strict":
        min_net_score = 0.058
        min_margin_ratio = 1.48
        second_mark_thresh = 0.085
    else:  # normal
        min_net_score = 0.038
        min_margin_ratio = 1.35
        second_mark_thresh = 0.065

    q_num = 1
    for t_idx, block in enumerate(table_blocks):
        quad = block["quad"]
        warped_table, M = warp_table(image, quad, target_w=target_w, target_h=target_h)
        M_inv = np.linalg.inv(M)

        gray_t = cv2.cvtColor(warped_table, cv2.COLOR_BGR2GRAY)
        clahe_t = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        blur_t = cv2.GaussianBlur(clahe_t.apply(gray_t), (3, 3), 0)

        # Threshold adaptif pada citra CLAHE untuk mengekstrak garis grid horizontal & vertikal
        thresh_t = cv2.adaptiveThreshold(
            blur_t, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 19, 7
        )

        h_k = cv2.getStructuringElement(cv2.MORPH_RECT, (target_w // 7, 1))
        v_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, target_h // 7))
        h_lines_t = cv2.morphologyEx(thresh_t, cv2.MORPH_OPEN, h_k)
        v_lines_t = cv2.morphologyEx(thresh_t, cv2.MORPH_OPEN, v_k)

        y_lines = fit_grid_lines_1d(h_lines_t, axis=1, expected_count=total_grid_rows, total_len=target_h)
        x_lines = fit_grid_lines_1d(v_lines_t, axis=0, expected_count=total_grid_cols, total_len=target_w)

        # Mask garis grid (sedikit dipertebal) agar garis tabel tidak pernah dihitung sebagai coretan pena
        grid_mask = cv2.dilate(cv2.add(h_lines_t, v_lines_t), np.ones((3, 3), np.uint8), iterations=1)

        # Estimasi kecerahan kertas lokal (100% kebal bayangan & lampu tidak merata)
        bg = cv2.medianBlur(gray_t, 31).astype("float32")
        # Rasio kegelapan relatif terhadap kecerahan kertas lokal
        rel_dark = np.clip((bg - gray_t.astype("float32")) / np.maximum(bg, 45.0), 0.0, 1.0)
        # Hapus piksel yang merupakan garis tabel
        rel_dark[grid_mask > 0] = 0.0

        # Normalisasi kontras khusus DI DALAM AREA TABEL (bebas dari gangguan warna meja hitam di luar kertas!)
        # Sehingga foto redup 50% / kontras rendah pun memiliki skala tinta 0.0..1.0 yang identik dengan foto terang
        inner_y1, inner_y2 = y_lines[0], y_lines[-1]
        inner_x1, inner_x2 = x_lines[0], x_lines[-1]
        table_inner = rel_dark[inner_y1:inner_y2, inner_x1:inner_x2]
        p99_ink = float(np.percentile(table_inner, 99.2)) if table_inner.size > 0 else 0.45
        rel_dark_norm = np.clip(rel_dark / max(p99_ink, 0.12), 0.0, 1.0)

        # Gabungkan 2 sinyal pelengkap pada skala ternormalisasi (0.0 .. 1.0):
        # 1) Energi tinta pekat (sangat kuat pada coretan pena/pulpen)
        ink_energy_map = np.maximum(rel_dark_norm - 0.28, 0.0) ** 1.4
        # 2) Cakupan piksel goresan (sangat peka pada coretan pensil/pulpen sangat tipis)
        ink_cov_map = (rel_dark_norm > 0.32).astype("float32")
        # 3) Detektor garis horizontal murni untuk mengenali coretan RALAT ('=' atau coretan memanjang)
        ink_bin = ((rel_dark_norm > 0.30) * 255).astype("uint8")
        horiz_strokes = cv2.morphologyEx(ink_bin, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (13, 1)))

        start_row = 1 if has_header_row else 0
        start_col = 1 if has_no_col else 0

        # FASE 1: Kumpulkan skor mentah seluruh sel di tabel ini untuk kalibrasi per-kolom huruf (A-E)
        num_table_q = min(rows_per_table, total_questions - q_num + 1)
        raw_energy_matrix = np.zeros((num_table_q, num_options), dtype="float32")
        raw_cov_matrix = np.zeros((num_table_q, num_options), dtype="float32")
        horiz_matrix = np.zeros((num_table_q, num_options), dtype="float32")
        width_matrix = np.zeros((num_table_q, num_options), dtype="float32")
        table_cell_boxes = []

        for r_off in range(num_table_q):
            r = start_row + r_off
            y1, y2 = y_lines[r], y_lines[r + 1]
            cell_h = y2 - y1
            pad_y = max(3, int(cell_h * 0.16))

            row_boxes = {}
            for opt_i, opt in enumerate(options):
                c_idx = start_col + opt_i
                x1, x2 = x_lines[c_idx], x_lines[c_idx + 1]
                cell_w = x2 - x1
                pad_x = max(4, int(cell_w * 0.18))
                pad_xh = max(2, int(cell_w * 0.10))

                roi_e = ink_energy_map[y1 + pad_y: y2 - pad_y, x1 + pad_x: x2 - pad_x]
                roi_c = ink_cov_map[y1 + pad_y: y2 - pad_y, x1 + pad_x: x2 - pad_x]
                roi_h = horiz_strokes[y1 + pad_y: y2 - pad_y, x1 + pad_xh: x2 - pad_xh]
                roi_b = ink_bin[y1 + pad_y: y2 - pad_y, x1 + pad_xh: x2 - pad_xh]

                if roi_e.size > 0:
                    raw_energy_matrix[r_off, opt_i] = float(np.mean(roi_e))
                    raw_cov_matrix[r_off, opt_i] = float(np.mean(roi_c))
                if roi_h.size > 0:
                    horiz_matrix[r_off, opt_i] = float(np.mean(roi_h > 0))
                if roi_b.size > 0:
                    cols_hit = int(np.sum(np.any(roi_b > 0, axis=0)))
                    width_matrix[r_off, opt_i] = cols_hit / float(max(roi_b.shape[1], 1))

                row_boxes[opt] = (x1, y1, x2, y2)
            table_cell_boxes.append(row_boxes)

        # FASE 2: Per-Column Baseline Subtraction (Persentil ke-35 tiap kolom huruf A..E)
        col_base_e = np.percentile(raw_energy_matrix, 35, axis=0) if num_table_q >= 4 else np.min(raw_energy_matrix, axis=0)
        col_base_c = np.percentile(raw_cov_matrix, 35, axis=0) if num_table_q >= 4 else np.min(raw_cov_matrix, axis=0)

        net_e = np.maximum(raw_energy_matrix - col_base_e[None, :], 0.0)
        net_c = np.maximum(raw_cov_matrix - col_base_c[None, :], 0.0)
        net_score_matrix = (net_e * 2.8) + (net_c * 0.7)

        # FASE 3: Keputusan per baris soal + Detektor Ralat Otomatis ('=') + Confidence
        for r_off in range(num_table_q):
            row_scores = {options[i]: float(net_score_matrix[r_off, i]) for i in range(num_options)}
            row_horiz = {options[i]: float(horiz_matrix[r_off, i]) for i in range(num_options)}
            row_width = {options[i]: float(width_matrix[r_off, i]) for i in range(num_options)}
            cell_boxes = table_cell_boxes[r_off]

            sorted_opts = sorted(row_scores.items(), key=lambda item: item[1], reverse=True)
            top_opt, top_sc = sorted_opts[0]
            second_opt, second_sc = sorted_opts[1]
            row_med = float(np.median(list(row_scores.values())))

            delta_top = top_sc - row_med
            margin_vs_second = top_sc / max(second_sc, 0.008)

            is_marked = (top_sc >= min_net_score and delta_top >= min_net_score * 0.75)

            is_low_conf = False
            cancelled_opt = None

            if is_marked:
                # Cek apakah terdapat 2 kotak yang KEDUANYA jelas terisi coretan pena siswa (RALAT '=' atau GANDA)
                # Menggunakan ambang sensitif (second_mark_thresh = 0.048) agar 1 garis tipis '/' pun tertangkap!
                if second_sc >= second_mark_thresh and (second_sc - row_med) >= (second_mark_thresh * 0.65):
                    # Hitung kekuatan ciri RALAT ('=' garis mendatar panjang + pelebaran horizontal + tumpukan tinta tebal)
                    def cancel_strength(opt_k):
                        return (
                            row_horiz[opt_k] * 2.8
                            + row_width[opt_k] * 0.45
                            + max(0.0, row_scores[opt_k] - 0.18) * 0.85
                        )

                    cs_top = cancel_strength(top_opt)
                    cs_sec = cancel_strength(second_opt)

                    # Syarat TEGAS suatu kotak dianggap RALAT ('=' atau dicoret tebal berulang):
                    # Salah satu kotak harus nyata-nyata lebih "horizontal/menumpuk" daripada kotak satunya
                    # (horiz >= 0.055 atau selisih cancel_strength tegas >= 0.085)
                    def is_clear_cancel(cand_opt, other_opt, cs_cand, cs_other):
                        horiz_dom = (row_horiz[cand_opt] >= 0.055 and row_horiz[cand_opt] >= row_horiz[other_opt] * 1.35)
                        heavy_dom = (row_scores[cand_opt] >= 0.24 and row_scores[cand_opt] >= row_scores[other_opt] * 1.45 and row_width[cand_opt] >= row_width[other_opt] + 0.05)
                        strong_cs = (cs_cand >= cs_other + 0.085 and (row_horiz[cand_opt] > row_horiz[other_opt] + 0.015 or row_width[cand_opt] > row_width[other_opt] + 0.08))
                        return horiz_dom or heavy_dom or strong_cs

                    if is_clear_cancel(top_opt, second_opt, cs_top, cs_sec):
                        cancelled_opt = top_opt
                        detected_ans = second_opt
                        cancelled_info.append(f"No.{q_num}({cancelled_opt}->{detected_ans})")
                    elif is_clear_cancel(second_opt, top_opt, cs_sec, cs_top):
                        cancelled_opt = second_opt
                        detected_ans = top_opt
                        cancelled_info.append(f"No.{q_num}({cancelled_opt}->{detected_ans})")
                    else:
                        # Ada 2 kotak yang dicoret siswa (misal dua-duanya '/' atau 'X') tanpa tanda ralat '=' yang jelas:
                        # JANGAN menebak lalu menyalahkan siswa — tandai GANDA agar guru memverifikasi 1-klik!
                        detected_ans = "DOUBLE"
                        is_low_conf = True
                else:
                    detected_ans = top_opt
                    if top_sc < min_net_score * 1.45 or margin_vs_second < min_margin_ratio:
                        is_low_conf = True
            else:
                detected_ans = "KOSONG"
                if top_sc >= min_net_score * 0.60:
                    is_low_conf = True

            if is_low_conf:
                low_confidence_qs.append(q_num)

            student_answers[q_num] = detected_ans

            correct_ans = answer_key.get(q_num)
            is_correct = False

            def draw_cell_on_original(opt_label, color_bgr, thickness=2):
                if opt_label not in cell_boxes:
                    return
                cx1, cy1, cx2, cy2 = cell_boxes[opt_label]
                pts_src = np.array([[[cx1, cy1], [cx2, cy1], [cx2, cy2], [cx1, cy2]]], dtype="float32")
                pts_orig = cv2.perspectiveTransform(pts_src, M_inv)[0].astype(np.int32)
                cv2.polylines(annotated, [pts_orig], isClosed=True, color=color_bgr, thickness=thickness)

            # Jika ada kotak ralat yang diabaikan otomatis, beri tanda kotak abu-abu tipis agar transparan bagi guru
            if cancelled_opt:
                draw_cell_on_original(cancelled_opt, (150, 150, 150), 1)

            if correct_ans:
                if detected_ans == correct_ans:
                    is_correct = True
                    num_correct += 1
                    draw_cell_on_original(detected_ans, (0, 200, 0), 2)
                elif detected_ans == "KOSONG":
                    num_blank += 1
                    draw_cell_on_original(correct_ans, (0, 165, 255), 2)
                elif detected_ans == "DOUBLE":
                    num_invalid += 1
                    draw_cell_on_original(top_opt, (200, 0, 200), 2)
                    draw_cell_on_original(second_opt, (200, 0, 200), 2)
                    draw_cell_on_original(correct_ans, (0, 200, 0), 2)
                else:
                    num_incorrect += 1
                    draw_cell_on_original(detected_ans, (0, 0, 230), 2)
                    draw_cell_on_original(correct_ans, (0, 200, 0), 2)
            else:
                if detected_ans in options:
                    draw_cell_on_original(detected_ans, (255, 160, 0), 2)

            detailed_scores[q_num] = {
                "jawaban_siswa": detected_ans,
                "kunci": correct_ans,
                "status": is_correct,
                "low_confidence": is_low_conf,
                "ratios": {k: round(v, 4) for k, v in row_scores.items()}
            }
            q_num += 1

    # 2. Crop Otomatis Area Biodata Siswa
    img_h, img_w = image.shape[:2]
    min_x = min(b["bbox"][0] for b in table_blocks)
    max_x = max(b["bbox"][0] + b["bbox"][2] for b in table_blocks)
    min_y = min(b["bbox"][1] for b in table_blocks)
    max_y = max(b["bbox"][1] + b["bbox"][3] for b in table_blocks)

    table_h_avg = np.mean([b["bbox"][3] for b in table_blocks])
    bio_y1 = max(0, int(min_y - table_h_avg * 0.42))
    bio_y2 = max(bio_y1 + 10, int(min_y - 4))
    bio_x1 = max(0, int(min_x - 15))
    bio_x2 = min(img_w, int(max_x + 15))
    identity_crop = image[bio_y1:bio_y2, bio_x1:bio_x2].copy()

    # 3. Crop Otomatis Area Uraian/Essay & Crop Area Tabel PG (untuk zoom verifikasi cepat guru)
    essay_y1 = min(img_h - 10, int(max_y + 8))
    essay_y2 = min(img_h, int(max_y + table_h_avg * 2.2))
    essay_crop = image[essay_y1:essay_y2, bio_x1:bio_x2].copy()

    tbl_y1 = max(0, int(min_y - 12))
    tbl_y2 = min(img_h, int(max_y + 12))
    table_annotated_crop = annotated[tbl_y1:tbl_y2, bio_x1:bio_x2].copy()

    # 4. Hitung Skor Akhir Pilihan Ganda
    if points_per_question is not None and points_per_question > 0:
        score = num_correct * float(points_per_question)
        max_score = total_questions * float(points_per_question)
        score_label = f"{score:.1f}/{max_score:g}"
    else:
        score = (num_correct / float(total_questions)) * 100.0 if total_questions > 0 else 0.0
        score_label = f"{score:.1f}"

    banner_h = max(36, int(img_h * 0.045))
    font_scale = max(0.50, img_w / 1020.0)
    cv2.rectangle(annotated, (10, 10), (min(img_w - 10, int(img_w * 0.96)), 10 + banner_h), (255, 255, 255), -1)
    cv2.rectangle(annotated, (10, 10), (min(img_w - 10, int(img_w * 0.96)), 10 + banner_h), (0, 0, 180), 2)
    score_banner = f"PG SKOR: {score_label} | B:{num_correct} S:{num_incorrect} K:{num_blank} G:{num_invalid}"
    cv2.putText(annotated, score_banner, (16, 10 + int(banner_h * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 0, 180), 2)

    return {
        "score": round(score, 2),
        "total_soal": total_questions,
        "benar": num_correct,
        "salah": num_incorrect,
        "kosong": num_blank,
        "ganda": num_invalid,
        "low_confidence_qs": low_confidence_qs,
        "cancelled_info": cancelled_info,
        "jawaban_siswa": student_answers,
        "detail": detailed_scores,
        "identity_crop": identity_crop,
        "essay_crop": essay_crop,
        "table_crop": table_annotated_crop,
        "annotated_image": annotated
    }
